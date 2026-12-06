"""이력서 없이 시작 — 자기소개 텍스트를 이력서 대신 쓴다."""
import json

import pytest
from typer.testing import CliRunner

from lvtest import engine
from lvtest.cli import app
from lvtest.errors import LvtestError
from lvtest.session import load_session
from tests.conftest import NOW, PROFILE

INTRO = "5년차 백엔드 개발자입니다. 주문·결제 API를 만들었고 재고 차감에 비관적 락을 적용했습니다."


def test_start_from_text_creates_a_session():
    out = engine.start(text=INTRO, now=NOW, session_id="i1")
    assert out["resume_source"] == "text"
    assert out["resume_text"] == INTRO
    s = load_session("i1")
    assert s.resume.source == "text" and s.resume.text == INTRO and s.resume.chars == len(INTRO)


def test_start_from_file_reports_file_source(tmp_path):
    p = tmp_path / "r.md"
    p.write_text("# 김개발\n- 경력\n", encoding="utf-8")
    out = engine.start(str(p), now=NOW, session_id="i2")
    assert out["resume_source"] == "file"
    assert load_session("i2").resume.source == "file"


@pytest.mark.parametrize("kwargs", [{}, {"text": "   "}, {"resume_path": "/tmp/r.md", "text": INTRO}])
def test_start_needs_exactly_one_source(kwargs):
    with pytest.raises(LvtestError) as ei:
        engine.start(now=NOW, session_id="i3", **kwargs)
    assert ei.value.code == "invalid_input"


def test_text_session_runs_the_normal_interview():
    engine.start(text=INTRO, now=NOW, session_id="i4")
    engine.profile("i4", PROFILE)
    nxt = engine.next_question("i4")
    assert nxt["continue"] is True
    engine.ask("i4", "질문", now=NOW)
    out = engine.grade("i4", {"axis": nxt["axis"], "level_evidence": 3, "strength": 0.8, "quote": "답"})
    assert out["ok"] is True


def test_same_text_twice_warns_about_the_unfinished_session():
    engine.start(text=INTRO, now=NOW, session_id="first")
    out = engine.start(text=INTRO, now=NOW, session_id="second")
    assert any("first" in w for w in out["warnings"])


def test_cli_start_reads_text_from_stdin():
    r = CliRunner().invoke(app, ["start", "--text", "-", "--track", "be", "--lang", "en"], input=INTRO)
    assert r.exit_code == 0, r.stdout
    out = json.loads(r.stdout)
    assert out["resume_source"] == "text" and out["lang"] == "en" and out["resume_text"] == INTRO


def test_cli_start_without_any_source_is_a_json_error():
    r = CliRunner().invoke(app, ["start"])
    assert r.exit_code == 1
    assert json.loads(r.stdout)["error"]["code"] == "invalid_input"
