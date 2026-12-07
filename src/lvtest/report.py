from __future__ import annotations

import json
import os
from pathlib import Path

from lvtest.errors import LvtestError
from lvtest.models import Session, Thread, Turn
from lvtest.paths import reports_dir
from lvtest.rubric import Rubric
from lvtest.scoring import CONFIDENCE_THRESHOLD, MAX_QUESTIONS, AxisStats, Overall, level_from_overall

# 리포트 문구. 키는 두 언어가 정확히 같아야 한다(tests/test_lang.py 가 확인).
STRINGS: dict[str, dict[str, str]] = {
    "ko": {
        "title": "# {label} 레벨테스트 결과 — {date}",
        "overall_none": "## 종합: 판정 불가 (채점된 답변 없음)",
        "overall": "## 종합: L{level} {name}",
        "neighbor": " (L{level} 경계)",
        "bottleneck": " · 병목: {axis} {score}",
        "average": "평균 {score}",
        "end_line": "종료 사유: {reason} ({n}문항) · 루브릭 v{version}",
        "end_done": "확신도 충족",
        "end_exhausted": "질문 소진 (축당 주제 상한 도달)",
        "end_max": "문항 상한 도달",
        "end_user_stop": "사용자 중단",
        "settings": "설정: 문항 상한 {max} · 꼬리 질문 {followups}",
        "followups_on": "포함",
        "followups_off": "제외 (주제마다 한 문항만 물어 깊이 판정이 덜 정밀함)",
        "undetermined": "> 미확정 축 (채점된 답변 없음): ",
        "low_confidence": "> 확신 부족 축 ({threshold} 미만): ",
        "axes_heading": "## 축별 결과",
        "axes_header": "| 축 | 점수 | 확신 | 근거 (답변 인용) | 부족했던 것 |",
        "strengths": "## 강점",
        "weaknesses": "## 약점",
        "none": "- (없음)",
        "next_level": "## 다음 레벨로 가려면",
        "compare_heading": "## 지난 결과와 비교",
        "compare_prev": "이전 세션: {id} ({date})",
        "compare_na": "루브릭 변경으로 비교 불가 — {reason}",
        "compare_header": "| 축 | 이전 | 이번 | 변화 |",
        "compare_overall": "종합",
        "incomparable": "루브릭 버전이 다름 (이전 v{prev}, 현재 v{now})",
        "summary": "## 총평",
        "appendix": "## 부록: 전체 문답",
        "hook": " — 훅: {hook}",
        "unanswered": "> (미응답)",
        "kind_dont_know": "(모르겠다)",
        "kind_pass": "(넘어감)",
        "kind_ungradable": "(채점 불가)",
        "quote": "> 답변 인용: {quote}",
        "evidence": "근거 L{level} · strength {strength:.1f}",
    },
    "en": {
        "title": "# {label} Level Test Result — {date}",
        "overall_none": "## Overall: undetermined (no graded answers)",
        "overall": "## Overall: L{level} {name}",
        "neighbor": " (borderline L{level})",
        "bottleneck": " · bottleneck: {axis} {score}",
        "average": "Average {score}",
        "end_line": "Ended: {reason} ({n} questions) · rubric v{version}",
        "end_done": "confidence reached",
        "end_exhausted": "no questions left (topic limit per axis reached)",
        "end_max": "question limit reached",
        "end_user_stop": "stopped by user",
        "settings": "Settings: question limit {max} · follow-up questions {followups}",
        "followups_on": "on",
        "followups_off": "off (one question per topic, so depth is judged less precisely)",
        "undetermined": "> Undetermined axes (no graded answers): ",
        "low_confidence": "> Low-confidence axes (below {threshold}): ",
        "axes_heading": "## Results by Axis",
        "axes_header": "| Axis | Score | Confidence | Evidence (answer quote) | Gaps |",
        "strengths": "## Strengths",
        "weaknesses": "## Weaknesses",
        "none": "- (none)",
        "next_level": "## To Reach the Next Level",
        "compare_heading": "## Compared with the Previous Result",
        "compare_prev": "Previous session: {id} ({date})",
        "compare_na": "Not comparable because the rubric changed — {reason}",
        "compare_header": "| Axis | Previous | Now | Change |",
        "compare_overall": "Overall",
        "incomparable": "rubric version differs (previous v{prev}, current v{now})",
        "summary": "## Summary",
        "appendix": "## Appendix: Full Q&A",
        "hook": " — hook: {hook}",
        "unanswered": "> (no answer)",
        "kind_dont_know": "(don't know)",
        "kind_pass": "(passed)",
        "kind_ungradable": "(ungradable)",
        "quote": "> Answer quote: {quote}",
        "evidence": "evidence L{level} · strength {strength:.1f}",
    },
}


def strings(lang: str) -> dict[str, str]:
    return STRINGS.get(lang, STRINGS["ko"])


def report_filename(session: Session) -> str:
    return f"{session.created_at[:10]}-{session.id}.md"


def report_path_for(session: Session) -> Path:
    return reports_dir() / report_filename(session)


# ---------- history index ----------

def index_path() -> Path:
    return reports_dir() / "index.json"


def load_index() -> list[dict]:
    p = index_path()
    if not p.exists():
        return []
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise LvtestError("index_corrupt", f"{p} is not valid JSON: {e}", path=str(p)) from e
    return data if isinstance(data, list) else []


def upsert_index(index: list[dict], entry: dict) -> None:
    index[:] = [e for e in index if e.get("id") != entry["id"]] + [entry]
    index.sort(key=lambda e: e.get("created_at", ""))
    path = index_path()
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(index, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def previous_entry(index: list[dict], session: Session) -> dict | None:
    candidates = [
        e for e in index
        if e.get("track") == session.track and e.get("id") != session.id and e.get("created_at", "") < session.created_at
    ]
    return max(candidates, key=lambda e: e["created_at"]) if candidates else None


def index_entry(session: Session, stats: dict[str, AxisStats], overall: Overall, path) -> dict:
    return {
        "id": session.id,
        "date": session.created_at[:10],
        "created_at": session.created_at,
        "finished_at": session.finished,
        "track": session.track,
        "rubric_version": session.rubric_version,
        "end_reason": session.end_reason,
        "overall": overall.score,
        "level": overall.level,
        "axes": {k: (None if s.score is None else round(s.score, 2)) for k, s in stats.items()},
        "report_path": str(path),
    }


def build_comparison(prev: dict, stats: dict[str, AxisStats], overall: Overall, session: Session) -> dict:
    out = {"previous_id": prev["id"], "previous_date": prev.get("date"), "comparable": prev.get("rubric_version") == session.rubric_version}
    if not out["comparable"]:
        out["reason"] = strings(session.lang)["incomparable"].format(
            prev=prev.get("rubric_version"), now=session.rubric_version
        )
        return out

    def delta(a, b):
        return None if a is None or b is None else round(b - a, 2)

    out["axes"] = {}
    for k, s in stats.items():
        p = prev.get("axes", {}).get(k)
        n = None if s.score is None else round(s.score, 2)
        out["axes"][k] = {"prev": p, "now": n, "delta": delta(p, n)}
    out["overall"] = {"prev": prev.get("overall"), "now": overall.score, "delta": delta(prev.get("overall"), overall.score)}
    return out


# ---------- rendering ----------

def _cell(text: str, limit: int = 140) -> str:
    t = " ".join(text.split()).replace("|", "\\|")
    return t if len(t) <= limit else t[: limit - 1] + "…"


def _fmt_score(x: float | None) -> str:
    return "—" if x is None else f"{x:.1f}"


def _fmt_delta(x: float | None) -> str:
    return "—" if x is None else f"{x:+.1f}"


def _best_turn(session: Session, axis: str) -> Turn | None:
    turns = [t for t in session.turns_for_axis(axis) if t.grade and t.grade.answer_kind == "answered"]
    return max(turns, key=lambda t: t.grade.strength) if turns else None


def _gaps(session: Session, axis: str) -> list[str]:
    seen: list[str] = []
    for t in session.turns_for_axis(axis):
        if t.grade:
            for g in t.grade.gaps:
                if g not in seen:
                    seen.append(g)
    return seen


def _turn_line(turn: Turn, T: dict[str, str]) -> list[str]:
    lines = [f"**Q{turn.question_no} (S{turn.stage})** {turn.question}"]
    g = turn.grade
    if g is None:
        lines.append(T["unanswered"])
    elif g.answer_kind != "answered":
        evidence = T["evidence"].format(level=g.level_evidence, strength=g.strength)
        lines.append(f"> {T['kind_' + g.answer_kind]} · {evidence}")
    else:
        lines.append(T["quote"].format(quote=_cell(g.quote, 400)))
        lines.append("> " + T["evidence"].format(level=g.level_evidence, strength=g.strength))
    lines.append("")
    return lines


def render_report(
    session: Session, rubric: Rubric, stats: dict[str, AxisStats], overall: Overall, comparison: dict | None
) -> str:
    name = {a.key: a.name for a in rubric.axes}
    T = strings(session.lang)
    L: list[str] = []
    L.append(T["title"].format(label=rubric.label, date=session.created_at[:10]))
    L.append("")

    # 종합
    if overall.level is None:
        L.append(T["overall_none"])
    else:
        head = T["overall"].format(level=overall.level, name=rubric.levels[overall.level])
        if overall.neighbor is not None:
            head += T["neighbor"].format(level=overall.neighbor)
        L.append(head)
        L.append("")
        bottleneck = (
            T["bottleneck"].format(axis=name[overall.bottleneck], score=_fmt_score(stats[overall.bottleneck].score))
            if overall.bottleneck else ""
        )
        L.append(T["average"].format(score=f"{overall.score:.1f}") + bottleneck)
    L.append("")
    low = [k for k, s in stats.items() if s.score is not None and s.confidence < CONFIDENCE_THRESHOLD]
    # done 은 "더 물을 것이 없음"이다. 확신도가 모자란 축이 남았으면 확신도 충족이라고 쓰지 않는다.
    exhausted = session.end_reason == "done" and bool(low or overall.undetermined)
    reason = T["end_exhausted"] if exhausted else T.get(f"end_{session.end_reason}", session.end_reason or "—")
    L.append(T["end_line"].format(reason=reason, n=session.question_no, version=session.rubric_version))
    if session.max_questions != MAX_QUESTIONS or not session.followups:
        L.append("")
        L.append(T["settings"].format(
            max=session.max_questions, followups=T["followups_on" if session.followups else "followups_off"]
        ))
    if overall.undetermined:
        L.append("")
        L.append(T["undetermined"] + ", ".join(name[k] for k in overall.undetermined))
    if low:
        L.append("")
        L.append(T["low_confidence"].format(threshold=CONFIDENCE_THRESHOLD) + ", ".join(name[k] for k in low))
    L.append("")

    # 축별 결과
    L.append(T["axes_heading"])
    L.append("")
    L.append(T["axes_header"])
    L.append("|---|---|---|---|---|")
    for k, s in stats.items():
        best = _best_turn(session, k)
        quote = _cell(best.grade.quote) if best else "—"
        gaps = _cell(", ".join(_gaps(session, k))) or "—"
        L.append(f"| {name[k]} | {_fmt_score(s.score)} | {s.confidence:.2f} | {quote} | {gaps} |")
    L.append("")

    # 강점 / 약점
    scored = sorted(((k, round(s.score, 2)) for k, s in stats.items() if s.score is not None), key=lambda kv: -kv[1])
    L.append(T["strengths"])
    L.append("")
    for k, sc in scored[:2]:
        best = _best_turn(session, k)
        sig = f" — {', '.join(best.grade.signals[:2])}" if best and best.grade.signals else ""
        L.append(f"- {name[k]} ({sc:.1f}){sig}")
    if not scored:
        L.append(T["none"])
    L.append("")
    L.append(T["weaknesses"])
    L.append("")
    axis_order = {a.key: i for i, a in enumerate(rubric.axes)}
    weakest = sorted(scored, key=lambda kv: (kv[1], axis_order[kv[0]]))[:2]
    for k, sc in weakest:
        gaps = _gaps(session, k)
        gap = f" — {', '.join(gaps[:2])}" if gaps else ""
        L.append(f"- {name[k]} ({sc:.1f}){gap}")
    if not scored:
        L.append(T["none"])
    L.append("")

    # 다음 레벨
    L.append(T["next_level"])
    L.append("")
    for k, sc in weakest:
        cur, _ = level_from_overall(sc)
        nxt = min(5, cur + 1)
        if nxt == cur:
            continue
        L.append(f"### {name[k]}: L{cur} → L{nxt}")
        L.append("")
        for anchor in rubric.axis(k).levels[nxt]:
            L.append(f"- {anchor}")
        L.append("")
    if not weakest:
        L.append(T["none"])
        L.append("")

    # 비교
    if comparison is not None:
        L.append(T["compare_heading"])
        L.append("")
        L.append(T["compare_prev"].format(id=comparison["previous_id"], date=comparison.get("previous_date")))
        L.append("")
        if not comparison["comparable"]:
            L.append(T["compare_na"].format(reason=comparison["reason"]))
        else:
            L.append(T["compare_header"])
            L.append("|---|---|---|---|")
            for k, d in comparison["axes"].items():
                L.append(f"| {name[k]} | {_fmt_score(d['prev'])} | {_fmt_score(d['now'])} | {_fmt_delta(d['delta'])} |")
            o = comparison["overall"]
            L.append(f"| **{T['compare_overall']}** | {_fmt_score(o['prev'])} | {_fmt_score(o['now'])} | {_fmt_delta(o['delta'])} |")
        L.append("")

    # 총평
    if session.summary:
        L.append(T["summary"])
        L.append("")
        L.append(session.summary.strip())
        L.append("")

    # 부록
    L.append(T["appendix"])
    L.append("")
    for t in session.threads:
        hook = T["hook"].format(hook=t.hook) if t.hook else ""
        L.append(f"### {name[t.axis]}{hook}")
        L.append("")
        for turn in t.turns:
            L.extend(_turn_line(turn, T))
    return "\n".join(L).rstrip() + "\n"
