"""MCP 서버 — CLI와 같은 엔진을 도구로 노출한다."""
import asyncio
import json
import re

import pytest

from lvtest import __version__
from lvtest.mcp_server import INSTRUCTIONS, build_server, guide_text
from tests.conftest import PROFILE

TOOLS = {
    "lvtest_guide", "lvtest_tracks", "lvtest_start", "lvtest_profile", "lvtest_next", "lvtest_ask",
    "lvtest_grade", "lvtest_status", "lvtest_finish", "lvtest_report", "lvtest_transcript",
    "lvtest_audit", "lvtest_history", "lvtest_sessions",
}

INTRO = "5년차 백엔드 개발자입니다. 주문·결제 API를 만들었고 재고 차감에 비관적 락을 적용했습니다."


@pytest.fixture
def server():
    return build_server()


def call(server, name, **args):
    result = asyncio.run(server.call_tool(name, args))
    return json.loads(result.content[0].text)


def test_server_identity(server):
    assert server.name == "lvtest" and server.version == __version__
    assert server.instructions == INSTRUCTIONS and "lvtest_guide" in INSTRUCTIONS


def test_lists_every_tool_with_a_description(server):
    tools = asyncio.run(server.list_tools())
    assert {t.name for t in tools} == TOOLS
    assert all(t.description for t in tools)


def test_guide_only_mentions_tools_that_exist(server):
    result = asyncio.run(server.call_tool("lvtest_guide", {}))
    text = result.content[0].text
    assert text == guide_text()
    mentioned = set(re.findall(r"lvtest_[a-z]+", text))
    assert mentioned <= TOOLS
    assert TOOLS - mentioned == {"lvtest_guide"}


def test_tracks_tool_matches_the_engine(server):
    out = call(server, "lvtest_tracks")
    assert [t["track"] for t in out["tracks"]] == ["backend", "data", "devops", "frontend"]


def test_full_interview_turn_through_tools(server):
    started = call(server, "lvtest_start", text=INTRO, track="be", lang="ko")
    sid = started["session_id"]
    assert started["track"] == "backend" and started["resume_source"] == "text"
    assert call(server, "lvtest_profile", session_id=sid, profile=PROFILE)["ok"] is True
    nxt = call(server, "lvtest_next", session_id=sid)
    assert nxt["continue"] is True and nxt["anchors"]["3"]
    assert call(server, "lvtest_ask", session_id=sid, question="재고 차감에 왜 비관적 락을 쓰셨나요?")["ok"] is True
    assert call(server, "lvtest_status", session_id=sid)["state"] == "awaiting_answer"
    graded = call(server, "lvtest_grade", session_id=sid, grade={
        "axis": nxt["axis"], "level_evidence": 3, "strength": 0.8, "quote": "동시 주문이 몰려서", "answer": "동시 주문이 몰려서 썼습니다.",
    })
    assert graded["ok"] is True
    assert [s["id"] for s in call(server, "lvtest_sessions")["sessions"]] == [sid]

    finished = call(server, "lvtest_finish", session_id=sid, reason="user_stop")
    assert finished["overall"]["level"] is not None
    report = call(server, "lvtest_report", session_id=sid)
    assert report["report_path"] == finished["report_path"]
    assert report["markdown"].startswith("# 백엔드 레벨테스트 결과")
    assert call(server, "lvtest_history")["sessions"][0]["id"] == sid

    turns = call(server, "lvtest_transcript", session_id=sid)["turns"]
    assert turns[0]["answer"] == "동시 주문이 몰려서 썼습니다." and "level_evidence" not in turns[0]
    audit = call(server, "lvtest_audit", session_id=sid, grades=[{"question_no": 1, "level_evidence": 3, "strength": 0.8}])
    assert audit["agreement"]["exact_level_rate"] == 1.0


@pytest.mark.parametrize("track", ["backend", "frontend", "devops", "data", "fe", "sre", "de"])
@pytest.mark.parametrize("lang", ["ko", "en"])
def test_every_track_runs_over_mcp_in_both_languages(server, track, lang):
    started = call(server, "lvtest_start", text=INTRO, track=track, lang=lang)
    sid, keys = started["session_id"], [a["key"] for a in started["axes"]]
    assert len(keys) == 7 and started["lang"] == lang
    profile = {k: {"relevance": 0.5, "hooks": ["hook"]} for k in keys}
    assert call(server, "lvtest_profile", session_id=sid, profile=profile)["ok"] is True
    nxt = call(server, "lvtest_next", session_id=sid)
    assert nxt["axis"] in keys and all(nxt["anchors"][str(level)] for level in range(1, 6))
    call(server, "lvtest_ask", session_id=sid, question="question")
    graded = call(server, "lvtest_grade", session_id=sid, grade={
        "axis": nxt["axis"], "level_evidence": 3, "strength": 0.8, "quote": "q", "answer": "a",
    })
    assert graded["ok"] is True


def test_ungradable_answer(server):
    sid = call(server, "lvtest_start", text=INTRO)["session_id"]
    call(server, "lvtest_profile", session_id=sid, profile=PROFILE)
    call(server, "lvtest_next", session_id=sid)
    call(server, "lvtest_ask", session_id=sid, question="질문")
    assert call(server, "lvtest_grade", session_id=sid, ungradable=True)["ok"] is True


@pytest.mark.parametrize(
    "tool,args,code",
    [
        ("lvtest_start", {}, "invalid_input"),
        ("lvtest_start", {"text": INTRO, "track": "nope"}, "unknown_track"),
        ("lvtest_start", {"text": INTRO, "lang": "jp"}, "unknown_lang"),
        ("lvtest_next", {"session_id": "missing"}, "session_not_found"),
        ("lvtest_grade", {"session_id": "missing"}, "invalid_grade"),
        ("lvtest_report", {"session_id": "missing"}, "session_not_found"),
    ],
)
def test_failures_come_back_as_error_objects(server, tool, args, code):
    assert call(server, tool, **args)["error"]["code"] == code


def test_report_before_finish_is_an_error(server):
    sid = call(server, "lvtest_start", text=INTRO)["session_id"]
    assert call(server, "lvtest_report", session_id=sid)["error"]["code"] == "invalid_state"


def test_prompt_carries_the_arguments_and_the_guide(server):
    prompts = asyncio.run(server.list_prompts())
    assert [p.name for p in prompts] == ["lvtest"]
    result = asyncio.run(server.get_prompt("lvtest", {"track": "be", "lang": "en", "resume_path": "/tmp/r.pdf"}))
    text = result.messages[0].content.text
    assert "Track: be" in text and "Language: en" in text and "Resume: /tmp/r.pdf" in text
    assert guide_text() in text
