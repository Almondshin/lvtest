"""문항 수 상한과 꼬리 질문 포함 여부 — 세션을 시작할 때 정한다."""
import asyncio
import json

import pytest
from typer.testing import CliRunner

from lvtest import engine
from lvtest.cli import app
from lvtest.errors import LvtestError
from lvtest.mcp_server import build_server
from lvtest.report import report_path_for
from lvtest.rubric import BACKEND_AXIS_KEYS
from lvtest.session import load_session
from tests.conftest import NOW, PROFILE

INTRO = "5년차 백엔드 개발자입니다. 주문·결제 API를 만들었고 재고 차감에 비관적 락을 적용했습니다."


def _start(sid, **kw):
    out = engine.start(text=INTRO, now=NOW, session_id=sid, **kw)
    engine.profile(sid, PROFILE)
    return out


def _answer(sid, level=5, strength=0.1):
    nxt = engine.next_question(sid)
    engine.ask(sid, f"Q {nxt['axis']} S{nxt['stage']}", now=NOW)
    return nxt, engine.grade(sid, {"axis": nxt["axis"], "level_evidence": level, "strength": strength, "quote": "답"})


def _run_to_end(sid, **kw):
    asked = []
    while True:
        nxt, out = _answer(sid, **kw)
        asked.append((nxt["axis"], nxt["stage"]))
        if not out["continue"]:
            return asked, out


def test_defaults_are_25_questions_with_followups():
    out = _start("d")
    assert out["max_questions"] == 25 and out["followups"] is True
    s = load_session("d")
    assert s.max_questions == 25 and s.followups is True


def test_question_limit_ends_the_interview_and_shows_in_progress():
    _start("q10", max_questions=10)
    assert engine.next_question("q10")["progress"]["max_questions"] == 10
    asked, out = _run_to_end("q10")
    assert len(asked) == 10 and out["reason"] == "max"
    assert engine.status("q10")["progress"]["max_questions"] == 10


@pytest.mark.parametrize("limit", [7, 10, 15, 20])
def test_a_small_limit_still_covers_every_axis(limit):
    # 모든 답이 통과해 꼬리 질문이 계속 이어지는 최악의 경우에도 7개 축을 모두 묻는다.
    _start(f"c{limit}", max_questions=limit)
    asked, _ = _run_to_end(f"c{limit}")
    assert len(asked) == limit
    assert {axis for axis, _ in asked} == set(BACKEND_AXIS_KEYS)


def test_limit_of_seven_asks_one_question_per_axis():
    _start("q7", max_questions=7)
    asked, _ = _run_to_end("q7")
    assert sorted(a for a, _ in asked) == sorted(BACKEND_AXIS_KEYS)
    assert {stage for _, stage in asked} == {1}


def test_without_followups_every_question_opens_a_new_topic():
    out = _start("nf", followups=False)
    assert out["followups"] is False
    asked, out = _run_to_end("nf")
    assert {stage for _, stage in asked} == {1}
    assert len(asked) == 14 and out["reason"] == "done"  # 축당 주제 2개
    s = load_session("nf")
    assert all(len(t.turns) == 1 and not t.open for t in s.threads)
    assert engine.status("nf")["followups"] is False


def test_without_followups_a_passing_answer_closes_the_thread():
    _start("nf2", followups=False)
    _, out = _answer("nf2", level=5, strength=0.9)
    assert out["thread_status"] == "closed"


def test_both_options_together():
    _start("both", max_questions=10, followups=False)
    asked, out = _run_to_end("both")
    assert len(asked) == 10 and out["reason"] == "max"
    assert {a for a, _ in asked} == set(BACKEND_AXIS_KEYS)


@pytest.mark.parametrize("bad", [0, 6, 26, 100, -1, True, 10.5, "10"])
def test_out_of_range_limit_is_rejected(bad):
    with pytest.raises(LvtestError) as ei:
        engine.start(text=INTRO, now=NOW, session_id="bad", max_questions=bad)
    assert ei.value.code == "invalid_input"
    assert ei.value.to_dict()["error"]["min"] == 7 and ei.value.to_dict()["error"]["max"] == 25


def test_report_states_non_default_settings():
    _start("r", max_questions=10, followups=False)
    _run_to_end("r")
    engine.finish("r", now=NOW)
    text = report_path_for(load_session("r")).read_text(encoding="utf-8")
    assert "설정: 문항 상한 10 · 꼬리 질문 제외" in text


def test_report_omits_settings_line_for_defaults():
    _start("rd")
    _answer("rd")
    engine.finish("rd", reason="user_stop", now=NOW)
    assert "설정:" not in report_path_for(load_session("rd")).read_text(encoding="utf-8")


def test_sessions_saved_before_this_option_still_load():
    _start("old")
    from lvtest.paths import lvtest_home
    path = next(lvtest_home().rglob("old.json"))
    data = json.loads(path.read_text(encoding="utf-8"))
    del data["max_questions"], data["followups"]
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    s = load_session("old")
    assert s.max_questions == 25 and s.followups is True


def test_cli_options():
    r = CliRunner().invoke(app, ["start", "--text", "-", "--questions", "10", "--no-followups"], input=INTRO)
    assert r.exit_code == 0, r.stdout
    out = json.loads(r.stdout)
    assert out["max_questions"] == 10 and out["followups"] is False
    r = CliRunner().invoke(app, ["start", "--text", "-", "--questions", "3"], input=INTRO)
    assert r.exit_code == 1 and json.loads(r.stdout)["error"]["code"] == "invalid_input"


def test_mcp_start_takes_the_options():
    server = build_server()

    def call(name, **args):
        return json.loads(asyncio.run(server.call_tool(name, args)).content[0].text)

    out = call("lvtest_start", text=INTRO, max_questions=20, followups=False)
    assert out["max_questions"] == 20 and out["followups"] is False
    assert call("lvtest_start", text=INTRO, max_questions=3)["error"]["code"] == "invalid_input"
