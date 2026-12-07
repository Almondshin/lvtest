from __future__ import annotations

import hashlib
from datetime import datetime
from pathlib import Path

from pydantic import ValidationError

from lvtest.errors import LvtestError
from lvtest.models import AvoidQuestion, ProfileAxis, ResumeInfo, Session
from lvtest.resume import extract_text
from lvtest.rubric import Rubric, available_tracks, load_rubric, pack_rubric_dir, resolve_lang, track_aliases
from lvtest.session import list_sessions, load_session, new_session_id, save_session
from lvtest.grading import ungradable_grade, validate_grade
from lvtest.models import Grade, Thread, Turn
from lvtest.report import (
    build_comparison, index_entry, load_index, previous_entry, render_report, report_path_for, upsert_index,
)
from lvtest.scoring import MAX_QUESTIONS, MIN_QUESTIONS, AxisStats, compute_all, compute_overall, termination_reason
from lvtest.selector import choose_next

RESUME_WARN_CHARS = 8000
INTRO_PATH = "(self-introduction)"  # 이력서 파일 없이 텍스트로 시작한 세션의 resume.path


def _now(now: datetime | None) -> datetime:
    return now if now is not None else datetime.now().astimezone()


def _stamp(now: datetime | None) -> str:
    return _now(now).isoformat(timespec="seconds")


def _require_state(session: Session, *allowed: str) -> None:
    if session.state not in allowed:
        raise LvtestError(
            "invalid_state",
            f"command not allowed in state '{session.state}'",
            state=session.state,
            expected=list(allowed),
        )


def _rubric(session: Session) -> Rubric:
    return load_rubric(session.track, session.lang)


def _axes_payload(rubric: Rubric) -> list[dict]:
    return [{"key": a.key, "name": a.name, "description": a.description} for a in rubric.axes]


def start(
    resume_path: str | None = None,
    track: str | None = None,
    now: datetime | None = None,
    session_id: str | None = None,
    lang: str | None = None,
    text: str | None = None,
    max_questions: int | None = None,
    followups: bool = True,
) -> dict:
    lang = resolve_lang(lang)
    if max_questions is None:
        max_questions = MAX_QUESTIONS
    if isinstance(max_questions, bool) or not isinstance(max_questions, int) or not MIN_QUESTIONS <= max_questions <= MAX_QUESTIONS:
        raise LvtestError(
            "invalid_input",
            f"the question limit must be a whole number from {MIN_QUESTIONS} to {MAX_QUESTIONS}",
            min=MIN_QUESTIONS,
            max=MAX_QUESTIONS,
        )
    rubric = load_rubric(track, lang)
    track = rubric.track  # 별칭('be', 'infra', ...)을 세션에는 정규화된 이름으로 남긴다
    has_text = text is not None and bool(text.strip())
    if bool(resume_path) == has_text:
        raise LvtestError(
            "invalid_input",
            "pass exactly one of: a resume file path, or --text with a self-introduction (--text - for stdin)",
        )
    if has_text:
        source, path_str, text = "text", INTRO_PATH, text.strip()
    else:
        path = Path(resume_path).expanduser()
        source, path_str, text = "file", str(path), extract_text(path)
    sha = hashlib.sha256(text.encode("utf-8")).hexdigest()

    warnings: list[str] = []
    if len(text) > RESUME_WARN_CHARS:
        warnings.append(f"resume text is {len(text)} chars (> {RESUME_WARN_CHARS}); summarize key claims during profiling")

    past = list_sessions()
    for s in past:
        if s.finished is None and s.resume.sha256 == sha and s.id != session_id:
            warnings.append(
                f"unfinished {s.track} session '{s.id}' exists for this resume; `lvtest status {s.id}` to continue it"
            )
    avoid = [q for s in past if s.finished and s.track == track for q in s.all_questions()]

    ts = _now(now)
    session = Session(
        id=session_id or new_session_id(ts),
        created_at=ts.isoformat(timespec="seconds"),
        track=track,
        lang=lang,
        rubric_version=rubric.version,
        resume=ResumeInfo(path=path_str, sha256=sha, text=text, chars=len(text), source=source),
        avoid_questions=avoid,
        max_questions=max_questions,
        followups=bool(followups),
    )
    save_session(session)
    return {
        "session_id": session.id,
        "track": track,
        "lang": lang,
        "rubric_version": rubric.version,
        "resume_source": source,
        "resume_text": text,
        "resume_chars": len(text),
        "max_questions": session.max_questions,
        "followups": session.followups,
        "warnings": warnings,
        "axes": _axes_payload(rubric),
        "avoid_questions": [a.model_dump() for a in avoid],
    }


def profile(session_id: str, data: dict) -> dict:
    session = load_session(session_id)
    _require_state(session, "need_profile")
    rubric = _rubric(session)
    if not isinstance(data, dict):
        raise LvtestError("invalid_profile", "profile must be a JSON object", fields={"_": "not an object"})
    fields: dict[str, str] = {k: "missing" for k in rubric.axis_keys if k not in data}
    parsed: dict[str, ProfileAxis] = {}
    for k in rubric.axis_keys:
        if k in fields:
            continue
        try:
            parsed[k] = ProfileAxis.model_validate(data[k])
        except ValidationError as e:
            fields[k] = "; ".join(err["msg"] for err in e.errors())
    if fields:
        raise LvtestError("invalid_profile", "profile validation failed; fix the listed axes and retry", fields=fields)
    session.profile = parsed
    session.state = "need_question"
    save_session(session)
    return {
        "ok": True,
        "axes_covered": [k for k in rubric.axis_keys if parsed[k].hooks],
        "axes_without_hooks": [k for k in rubric.axis_keys if not parsed[k].hooks],
    }


def _progress(session: Session, stats: dict[str, AxisStats]) -> dict:
    return {
        "question_no": session.question_no,
        "max_questions": session.max_questions,
        "axes_confirmed": sum(1 for s in stats.values() if s.confirmed),
        "axes_total": len(stats),
    }


def _ended(session: Session, stats: dict[str, AxisStats], rubric: Rubric) -> str | None:
    reason = termination_reason(session, stats)
    if reason is None and choose_next(session, rubric, stats) is None:
        reason = "done"
    return reason


def next_question(session_id: str) -> dict:
    session = load_session(session_id)
    _require_state(session, "need_question", "need_finish")
    rubric = _rubric(session)
    stats = compute_all(session, rubric)
    reason = session.end_reason if session.state == "need_finish" else _ended(session, stats, rubric)
    if reason:
        return {"continue": False, "reason": reason, "progress": _progress(session, stats)}
    choice = choose_next(session, rubric, stats)
    assert choice is not None  # _ended() guarantees a candidate exists
    axis = rubric.axis(choice.axis)
    stage = rubric.stages[choice.stage]
    thread_turns = session.threads[choice.thread_idx].turns if choice.thread_idx is not None else []
    hooks = session.profile[axis.key].hooks if session.profile and axis.key in session.profile else []
    own = [
        turn.question
        for i, t in enumerate(session.threads)
        if t.axis == axis.key and i != choice.thread_idx
        for turn in t.turns
    ]
    return {
        "continue": True,
        "axis": axis.key,
        "axis_name": axis.name,
        "stage": choice.stage,
        "stage_goal": stage.goal,
        "pass_level": stage.pass_level,
        "anchors": {str(level): anchors for level, anchors in sorted(axis.levels.items())},
        "probe_guide": axis.probes[choice.stage],
        "hook": choice.hook,
        "hooks": hooks,
        "thread": [
            {
                "question": t.question,
                "stage": t.stage,
                "level_evidence": t.grade.level_evidence if t.grade else None,
                "quote": t.grade.quote if t.grade else None,
            }
            for t in thread_turns
        ],
        "avoid": [a.text for a in session.avoid_questions if a.axis == axis.key] + own,
        "progress": _progress(session, stats),
    }


def ask(session_id: str, question: str, now: datetime | None = None) -> dict:
    session = load_session(session_id)
    _require_state(session, "need_question")
    if not question or not question.strip():
        raise LvtestError("invalid_question", "question text is empty")
    rubric = _rubric(session)
    stats = compute_all(session, rubric)
    if _ended(session, stats, rubric):
        raise LvtestError("no_question", "interview should finish; run `lvtest finish`")
    choice = choose_next(session, rubric, stats)
    assert choice is not None
    if choice.thread_idx is None:
        session.threads.append(Thread(axis=choice.axis, hook=choice.hook))
        idx = len(session.threads) - 1
    else:
        idx = choice.thread_idx
    thread = session.threads[idx]
    turn = Turn(question_no=session.question_no + 1, stage=thread.stage, question=question.strip(), asked_at=_stamp(now))
    thread.turns.append(turn)
    session.state = "awaiting_answer"
    save_session(session)
    return {"ok": True, "question_no": turn.question_no, "axis": thread.axis, "stage": thread.stage}


def _pending(session: Session) -> tuple[Thread, Turn]:
    idx = session.open_thread_index()
    if idx is None or not session.threads[idx].turns or session.threads[idx].turns[-1].grade is not None:
        raise LvtestError("invalid_state", "no pending question to grade", state=session.state, expected=["awaiting_answer"])
    thread = session.threads[idx]
    return thread, thread.turns[-1]


def _record_grade(session: Session, rubric: Rubric, thread: Thread, turn: Turn, g: Grade, answer: str = "") -> dict:
    turn.grade = g
    turn.answer = answer
    pass_level = rubric.stages[turn.stage].pass_level
    passed = g.answer_kind == "answered" and g.level_evidence >= pass_level
    # 아직 한 번도 묻지 않은 축마다 한 문항씩은 남겨 둔다 — 상한이 작아도 모든 축을 다루기 위해서다.
    untouched = len(set(rubric.axis_keys) - {t.axis for t in session.threads})
    room = session.max_questions - session.question_no > untouched
    if passed and thread.stage < 4 and session.followups and room:
        thread.stage += 1
        thread_status = "continue"
    else:
        thread.open = False
        thread_status = "closed"
    stats = compute_all(session, rubric)
    reason = _ended(session, stats, rubric)
    if reason:
        session.state = "need_finish"
        session.end_reason = reason
    else:
        session.state = "need_question"
    save_session(session)
    return {
        "ok": True,
        "continue": reason is None,
        "reason": reason,
        "thread_status": thread_status,
        "progress": _progress(session, stats),
    }


def grade(session_id: str, raw: dict) -> dict:
    session = load_session(session_id)
    _require_state(session, "awaiting_answer")
    rubric = _rubric(session)
    thread, turn = _pending(session)
    g = validate_grade(raw, thread.axis, rubric.stages[turn.stage].pass_level)
    answer = raw.get("answer")
    return _record_grade(session, rubric, thread, turn, g, answer.strip() if isinstance(answer, str) else "")


def grade_ungradable(session_id: str) -> dict:
    session = load_session(session_id)
    _require_state(session, "awaiting_answer")
    rubric = _rubric(session)
    thread, turn = _pending(session)
    g = ungradable_grade(thread.axis, rubric.stages[turn.stage].pass_level)
    return _record_grade(session, rubric, thread, turn, g)


_NEXT_ACTION = {
    "need_profile": "read resume_text, build the 7-axis profile JSON and store it with `lvtest profile <id> --json -`",
    "need_question": "run `lvtest next <id>`, write one question, show it in the chat, then record it with `lvtest ask <id> --question -`",
    "awaiting_answer": "wait for the user to answer last_question, then build the grade JSON and record it with `lvtest grade <id> --json -`",
    "need_finish": "run `lvtest finish <id>` to write the report, then write the summary and call `lvtest finish <id> --summary ...` again",
    "finished": "the interview is over; summarize the report at report_path for the user",
}


def status(session_id: str) -> dict:
    session = load_session(session_id)
    rubric = _rubric(session)
    stats = compute_all(session, rubric)
    last = session.last_turn()
    last_axis = None
    if last is not None:
        last_axis = next(t.axis for t in session.threads if last in t.turns)
    out = {
        "state": session.state,
        "track": session.track,
        "lang": session.lang,
        "next_action": _NEXT_ACTION[session.state],
        "last_question": last.question if last else None,
        "last_question_axis": last_axis,
        "end_reason": session.end_reason,
        "followups": session.followups,
        "progress": _progress(session, stats),
        "session_summary": {
            "question_no": session.question_no,
            "axes": {
                k: {
                    "score": None if s.score is None else round(s.score, 2),
                    "confidence": round(s.confidence, 2),
                    "threads": s.thread_count,
                }
                for k, s in stats.items()
            },
        },
    }
    if session.finished:
        out["report_path"] = str(report_path_for(session))
    return out


_END_REASONS = ("done", "max", "user_stop")


def finish(session_id: str, reason: str | None = None, summary: str | None = None, now: datetime | None = None) -> dict:
    session = load_session(session_id)
    _require_state(session, "need_question", "awaiting_answer", "need_finish", "finished")
    if reason is not None and reason not in _END_REASONS:
        raise LvtestError("invalid_reason", f"reason must be one of {list(_END_REASONS)}", reason=reason)
    rubric = _rubric(session)
    if session.state != "finished":
        session.end_reason = reason or session.end_reason or "user_stop"
        session.finished = _stamp(now)
        session.state = "finished"
    if summary is not None:
        session.summary = summary.strip() or None

    stats = compute_all(session, rubric)
    overall = compute_overall(stats)
    index = load_index()
    prev = previous_entry(index, session)
    comparison = build_comparison(prev, stats, overall, session) if prev else None
    path = report_path_for(session)
    path.write_text(render_report(session, rubric, stats, overall, comparison), encoding="utf-8")
    upsert_index(index, index_entry(session, stats, overall, path))
    save_session(session)
    return {
        "report_path": str(path),
        "end_reason": session.end_reason,
        "has_summary": session.summary is not None,
        "overall": {
            "score": overall.score,
            "level": overall.level,
            "level_name": rubric.levels[overall.level] if overall.level else None,
            "neighbor": overall.neighbor,
            "bottleneck": overall.bottleneck,
            "undetermined": overall.undetermined,
        },
        "axes": {
            k: {"score": None if s.score is None else round(s.score, 2), "confidence": round(s.confidence, 2)}
            for k, s in stats.items()
        },
        "comparison": comparison,
    }


# ---------- 채점 일관성 감사 ----------

def _answered_turns(session: Session) -> list[tuple[Thread, Turn]]:
    pairs = [
        (t, turn) for t in session.threads for turn in t.turns
        if turn.grade is not None and turn.grade.answer_kind == "answered"
    ]
    return sorted(pairs, key=lambda p: p[1].question_no)


def transcript(session_id: str) -> dict:
    """다시 채점할 수 있도록 문답만 돌려준다. 원래 채점 값은 일부러 뺀다(블라인드)."""
    session = load_session(session_id)
    rubric = _rubric(session)
    turns = []
    for thread, turn in _answered_turns(session):
        axis = rubric.axis(thread.axis)
        full = turn.answer.strip()
        turns.append({
            "question_no": turn.question_no,
            "axis": axis.key,
            "axis_name": axis.name,
            "stage": turn.stage,
            "stage_goal": rubric.stages[turn.stage].goal,
            "pass_level": rubric.stages[turn.stage].pass_level,
            "anchors": {str(level): anchors for level, anchors in sorted(axis.levels.items())},
            "question": turn.question,
            "answer": full or turn.grade.quote,
            "answer_source": "full" if full else "quote",
        })
    skipped = sorted(
        (
            {"question_no": turn.question_no, "answer_kind": turn.grade.answer_kind}
            for t in session.threads for turn in t.turns
            if turn.grade is not None and turn.grade.answer_kind != "answered"
        ),
        key=lambda d: d["question_no"],
    )
    return {"session_id": session.id, "track": session.track, "lang": session.lang, "turns": turns, "skipped": skipped}


def _overall_payload(overall) -> dict:
    return {"score": overall.score, "level": overall.level}


def audit(session_id: str, data: dict) -> dict:
    """같은 답변을 다시 채점한 값(data.grades)을 원래 채점과 비교한다. 세션은 바꾸지 않는다."""
    session = load_session(session_id)
    rubric = _rubric(session)
    answered = {turn.question_no: turn for _, turn in _answered_turns(session)}
    grades = data.get("grades") if isinstance(data, dict) else None
    if not isinstance(grades, list) or not grades:
        raise LvtestError(
            "invalid_audit",
            'pass {"grades": [{"question_no", "level_evidence", "strength"}, ...]} with at least one item',
            fields={"grades": "non-empty list required"},
        )
    fields: dict[str, str] = {}
    regrades: dict[int, tuple[int, float]] = {}
    for i, item in enumerate(grades):
        if not isinstance(item, dict):
            fields[f"grades[{i}]"] = "must be an object"
            continue
        no, level, strength = item.get("question_no"), item.get("level_evidence"), item.get("strength")
        if not isinstance(no, int) or isinstance(no, bool) or no not in answered:
            fields[f"grades[{i}].question_no"] = f"must be one of the answered turns {sorted(answered)}"
        elif no in regrades:
            fields[f"grades[{i}].question_no"] = "duplicate"
        if not isinstance(level, int) or isinstance(level, bool) or not 1 <= level <= 5:
            fields[f"grades[{i}].level_evidence"] = "integer 1..5"
        if not isinstance(strength, (int, float)) or isinstance(strength, bool) or not 0 <= strength <= 1:
            fields[f"grades[{i}].strength"] = "number 0..1"
        if not any(k.startswith(f"grades[{i}]") for k in fields):
            regrades[no] = (level, float(strength))
    if fields:
        raise LvtestError("invalid_audit", "audit validation failed; fix the listed fields and retry", fields=fields)

    before = compute_all(session, rubric)
    shadow = session.model_copy(deep=True)
    items = []
    for thread in shadow.threads:
        for turn in thread.turns:
            if turn.question_no not in regrades:
                continue
            level, strength = regrades[turn.question_no]
            pass_level = rubric.stages[turn.stage].pass_level
            old = turn.grade
            items.append({
                "question_no": turn.question_no,
                "axis": thread.axis,
                "stage": turn.stage,
                "pass_level": pass_level,
                "original": {"level_evidence": old.level_evidence, "strength": old.strength},
                "regraded": {"level_evidence": level, "strength": strength},
                "level_diff": level - old.level_evidence,
                "strength_diff": round(strength - old.strength, 2),
                "pass_flipped": (old.level_evidence >= pass_level) != (level >= pass_level),
            })
            turn.grade = old.model_copy(update={"level_evidence": level, "strength": strength})
    items.sort(key=lambda d: d["question_no"])
    after = compute_all(shadow, rubric)
    o_before, o_after = compute_overall(before), compute_overall(after)

    n = len(items)
    axes = {}
    for k in rubric.axis_keys:
        a, b = before[k].score, after[k].score
        axes[k] = {
            "original": None if a is None else round(a, 2),
            "regraded": None if b is None else round(b, 2),
            "delta": None if a is None or b is None else round(b - a, 2),
        }
    delta = None if o_before.score is None or o_after.score is None else round(o_after.score - o_before.score, 2)
    return {
        "session_id": session.id,
        "agreement": {
            "compared": n,
            "exact_level_rate": round(sum(1 for i in items if i["level_diff"] == 0) / n, 2),
            "within_one_rate": round(sum(1 for i in items if abs(i["level_diff"]) <= 1) / n, 2),
            "mean_abs_level_diff": round(sum(abs(i["level_diff"]) for i in items) / n, 2),
            "mean_abs_strength_diff": round(sum(abs(i["strength_diff"]) for i in items) / n, 2),
            "stage_pass_flips": sum(1 for i in items if i["pass_flipped"]),
        },
        "overall": {
            "original": _overall_payload(o_before),
            "regraded": _overall_payload(o_after),
            "score_delta": delta,
            "level_stable": o_before.level == o_after.level,
        },
        "axes": axes,
        "items": items,
        "missing": sorted(set(answered) - set(regrades)),
    }


def tracks() -> dict:
    out = []
    aliases = track_aliases()
    for name in available_tracks():
        rubric = load_rubric(name)
        out.append({
            "track": name,
            "label": rubric.label,
            "aliases": sorted(a for a, canonical in aliases.items() if canonical == name),
            "rubric_version": rubric.version,
            "axes": _axes_payload(rubric),
        })
    return {"tracks": out, "pack_dir": str(pack_rubric_dir())}


def history() -> dict:
    entries = sorted(load_index(), key=lambda e: e.get("created_at", ""), reverse=True)
    return {"sessions": entries}


def sessions() -> dict:
    live = [s for s in list_sessions() if s.finished is None]
    return {
        "sessions": [
            {"id": s.id, "created_at": s.created_at, "state": s.state, "question_no": s.question_no, "resume_path": s.resume.path}
            for s in live
        ]
    }
