"""언어 선택(ko / en) — 영문 루브릭, 세션 언어, 영문 리포트."""
import pytest

from lvtest import engine
from lvtest.errors import LvtestError
from lvtest.report import render_report
from lvtest.rubric import available_tracks, load_rubric, resolve_lang
from lvtest.scoring import compute_all, compute_overall
from lvtest.session import load_session
from tests.conftest import NOW, PROFILE, make_session

HANGUL = range(0xAC00, 0xD7A4)


def _has_hangul(text: str) -> bool:
    return any(ord(ch) in HANGUL for ch in text)


@pytest.mark.parametrize("given,expected", [(None, "ko"), ("", "ko"), ("ko", "ko"), ("EN", "en"), (" en ", "en")])
def test_resolve_lang(given, expected):
    assert resolve_lang(given) == expected


def test_resolve_lang_rejects_unknown():
    with pytest.raises(LvtestError) as ei:
        resolve_lang("jp")
    assert ei.value.code == "unknown_lang"
    assert ei.value.extra["available"] == ["en", "ko"]


@pytest.mark.parametrize("track", available_tracks())
def test_english_rubric_mirrors_the_korean_one(track):
    ko, en = load_rubric(track), load_rubric(track, "en")
    assert en.track == ko.track and en.version == ko.version
    assert en.axis_keys == ko.axis_keys
    assert en.levels == {1: "Entry", 2: "Junior", 3: "Mid", 4: "Senior", 5: "Staff"}
    assert {s: en.stages[s].pass_level for s in en.stages} == {s: ko.stages[s].pass_level for s in ko.stages}
    for a, b in zip(ko.axes, en.axes):
        assert {lv: len(v) for lv, v in a.levels.items()} == {lv: len(v) for lv, v in b.levels.items()}


@pytest.mark.parametrize("track", available_tracks())
def test_english_rubric_contains_no_korean(track):
    en = load_rubric(track, "en")
    texts = [en.label, *en.levels.values(), *(s.goal for s in en.stages.values())]
    for a in en.axes:
        texts += [a.name, a.description, *a.probes.values(), *(x for v in a.levels.values() for x in v)]
    assert [t for t in texts if _has_hangul(t)] == []


@pytest.fixture
def resume(tmp_path):
    p = tmp_path / "resume.md"
    p.write_text("# Jane Dev\n- Applied pessimistic locking to stock deduction\n", encoding="utf-8")
    return p


def test_start_defaults_to_korean(resume):
    out = engine.start(str(resume), now=NOW, session_id="l1")
    assert out["lang"] == "ko"
    assert load_session("l1").lang == "ko"


def test_start_stores_the_language_and_returns_english_axes(resume):
    out = engine.start(str(resume), now=NOW, session_id="l2", lang="en")
    assert out["lang"] == "en"
    assert load_session("l2").lang == "en"
    assert not _has_hangul(" ".join(a["name"] + a["description"] for a in out["axes"]))


def test_start_rejects_unknown_language(resume):
    with pytest.raises(LvtestError) as ei:
        engine.start(str(resume), now=NOW, session_id="l3", lang="jp")
    assert ei.value.code == "unknown_lang"


def test_next_question_serves_anchors_in_the_session_language(resume):
    engine.start(str(resume), now=NOW, session_id="l4", lang="en")
    engine.profile("l4", PROFILE)
    nxt = engine.next_question("l4")
    blob = nxt["axis_name"] + nxt["stage_goal"] + nxt["probe_guide"] + "".join(x for v in nxt["anchors"].values() for x in v)
    assert not _has_hangul(blob)


def test_status_reports_the_language(resume):
    engine.start(str(resume), now=NOW, session_id="l5", lang="en")
    assert engine.status("l5")["lang"] == "en"


def test_session_file_without_lang_loads_as_korean():
    data = make_session().model_dump()
    data.pop("lang")
    from lvtest.models import Session

    assert Session.model_validate(data).lang == "ko"


def test_english_report_has_no_korean_boilerplate():
    from lvtest.models import Grade, Thread, Turn

    def turn(n, axis, level, kind="answered"):
        return Turn(question_no=n, stage=1, question=f"Question {n}", asked_at="t",
                    grade=Grade(axis=axis, level_evidence=level, strength=0.8, answer_kind=kind,
                                signals=["explained the choice"], gaps=["no numbers"], quote="I did it myself"))

    s = make_session(
        lang="en", state="finished", end_reason="done", finished="t", summary="Solid mid-level engineer.",
        threads=[
            Thread(axis="data_db", hook="pessimistic locking", open=False, turns=[turn(1, "data_db", 3)]),
            Thread(axis="security", hook="", open=False, turns=[turn(2, "security", 1, "dont_know")]),
        ],
    )
    r = load_rubric("backend", "en")
    stats = compute_all(s, r)
    overall = compute_overall(stats)
    prev = {"id": "old", "date": "2026-08-01", "rubric_version": "1", "overall": 2.0, "axes": {"data_db": 2.0}}
    from lvtest.report import build_comparison

    text = render_report(s, r, stats, overall, build_comparison(prev, stats, overall, s))
    assert text.startswith("# Backend Level Test Result — 2026-08-24")
    assert "## Overall: L" in text and "## Appendix: Full Q&A" in text and "## Summary" in text
    assert not _has_hangul(text.replace("이력서 본문", ""))


def test_incomparable_reason_follows_the_language():
    from lvtest.report import build_comparison

    s = make_session(lang="en")
    stats = compute_all(s, load_rubric("backend", "en"))
    out = build_comparison({"id": "old", "rubric_version": "0"}, stats, compute_overall(stats), s)
    assert out["comparable"] is False and not _has_hangul(out["reason"])


def test_report_strings_have_the_same_keys_in_every_language():
    from lvtest.report import STRINGS
    from lvtest.rubric import LANGS

    assert set(STRINGS) == set(LANGS)
    assert set(STRINGS["ko"]) == set(STRINGS["en"])
    assert not _has_hangul("".join(STRINGS["en"].values()))
