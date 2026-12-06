"""채점 일관성 감사 — 같은 답변을 다시 채점한 결과를 원래 채점과 비교한다."""
import json

import pytest
from typer.testing import CliRunner

from lvtest import engine
from lvtest.cli import app
from lvtest.errors import LvtestError
from lvtest.models import Grade, Thread, Turn
from lvtest.session import load_session, save_session
from tests.conftest import make_session


def _turn(n, axis, stage, level, strength=0.8, kind="answered", answer="전체 답변", quote="인용"):
    return Turn(
        question_no=n, stage=stage, question=f"질문 {n}", asked_at="t", answer=answer,
        grade=Grade(axis=axis, level_evidence=level, strength=strength, answer_kind=kind, quote=quote),
    )


@pytest.fixture
def sid():
    s = make_session(
        id="audit-1", state="finished", end_reason="user_stop", finished="t",
        threads=[
            Thread(axis="data_db", hook="락", open=False, stage=3,
                   turns=[_turn(1, "data_db", 1, 3), _turn(2, "data_db", 2, 3), _turn(3, "data_db", 3, 3)]),
            Thread(axis="security", hook="", open=False,
                   turns=[_turn(4, "security", 1, 1, 0.5, kind="dont_know", answer="", quote="")]),
            Thread(axis="api_design", hook="REST", open=False,
                   turns=[_turn(5, "api_design", 1, 2, 0.6, answer="", quote="인용만 남은 답")]),
        ],
    )
    save_session(s)
    return s.id


# ---------- grade 가 답변 전문을 저장 ----------

def test_grade_stores_the_full_answer():
    from tests.conftest import NOW, PROFILE

    engine.start(text="5년차 백엔드 개발자입니다. 재고 차감에 비관적 락을 적용했습니다.", now=NOW, session_id="g1")
    engine.profile("g1", PROFILE)
    axis = engine.next_question("g1")["axis"]
    engine.ask("g1", "질문", now=NOW)
    engine.grade("g1", {"axis": axis, "level_evidence": 3, "strength": 0.8, "quote": "인용", "answer": "  답변 전문  "})
    assert load_session("g1").last_turn().answer == "답변 전문"


# ---------- transcript ----------

def test_transcript_lists_answered_turns_without_grades(sid):
    out = engine.transcript(sid)
    assert out["track"] == "backend" and out["lang"] == "ko"
    assert [t["question_no"] for t in out["turns"]] == [1, 2, 3, 5]
    first = out["turns"][0]
    assert first["axis"] == "data_db" and first["stage"] == 1 and first["pass_level"] == 2
    assert first["question"] == "질문 1" and first["answer"] == "전체 답변" and first["answer_source"] == "full"
    assert set(first["anchors"]) == {"1", "2", "3", "4", "5"}
    assert "level_evidence" not in first and "strength" not in first
    assert out["skipped"] == [{"question_no": 4, "answer_kind": "dont_know"}]


def test_transcript_falls_back_to_the_quote(sid):
    last = engine.transcript(sid)["turns"][-1]
    assert last["answer"] == "인용만 남은 답" and last["answer_source"] == "quote"


# ---------- audit ----------

def _regrades(**levels):
    base = {1: 3, 2: 3, 3: 3, 5: 2}
    base.update({int(k[1:]): v for k, v in levels.items()})
    strength = {1: 0.8, 2: 0.8, 3: 0.8, 5: 0.6}
    return {"grades": [{"question_no": n, "level_evidence": lv, "strength": strength[n]} for n, lv in base.items()]}


def test_identical_regrade_is_fully_consistent(sid):
    out = engine.audit(sid, _regrades())
    a = out["agreement"]
    assert a["compared"] == 4 and a["exact_level_rate"] == 1.0 and a["within_one_rate"] == 1.0
    assert a["mean_abs_level_diff"] == 0.0 and a["mean_abs_strength_diff"] == 0.0 and a["stage_pass_flips"] == 0
    assert out["overall"]["score_delta"] == 0.0 and out["overall"]["level_stable"] is True
    assert out["missing"] == []


def test_audit_measures_disagreement(sid):
    out = engine.audit(sid, _regrades(q1=1, q3=4))
    a = out["agreement"]
    assert a["exact_level_rate"] == 0.5
    assert a["within_one_rate"] == 0.75
    assert a["mean_abs_level_diff"] == 0.75
    # Q1(S1, 기준 L2): 3 → 1 로 통과가 실패로, Q3(S3, 기준 L4): 3 → 4 로 실패가 통과로 뒤집힌다
    assert a["stage_pass_flips"] == 2
    item = next(i for i in out["items"] if i["question_no"] == 1)
    assert item["original"]["level_evidence"] == 3 and item["regraded"]["level_evidence"] == 1
    assert item["level_diff"] == -2 and item["pass_flipped"] is True


def test_audit_recomputes_axis_and_overall_scores(sid):
    out = engine.audit(sid, _regrades(q1=5, q2=5, q3=5, q5=5))
    assert out["axes"]["data_db"] == {"original": 3.0, "regraded": 5.0, "delta": 2.0}
    assert out["axes"]["api_design"]["regraded"] == 5.0
    o = out["overall"]
    assert o["regraded"]["score"] > o["original"]["score"] and o["score_delta"] > 0
    assert o["level_stable"] is (o["original"]["level"] == o["regraded"]["level"])


def test_audit_reports_turns_that_were_not_regraded(sid):
    out = engine.audit(sid, {"grades": [{"question_no": 1, "level_evidence": 3, "strength": 0.8}]})
    assert out["agreement"]["compared"] == 1 and out["missing"] == [2, 3, 5]


def test_audit_does_not_change_the_session(sid):
    before = load_session(sid).model_dump_json()
    engine.audit(sid, _regrades(q1=1))
    assert load_session(sid).model_dump_json() == before


@pytest.mark.parametrize(
    "data,field",
    [
        ({}, "grades"),
        ({"grades": []}, "grades"),
        ({"grades": [{"question_no": 4, "level_evidence": 3, "strength": 0.5}]}, "grades[0].question_no"),
        ({"grades": [{"question_no": 99, "level_evidence": 3, "strength": 0.5}]}, "grades[0].question_no"),
        ({"grades": [{"question_no": 1, "level_evidence": 6, "strength": 0.5}]}, "grades[0].level_evidence"),
        ({"grades": [{"question_no": 1, "level_evidence": 3, "strength": 1.5}]}, "grades[0].strength"),
        ({"grades": [{"question_no": 1, "level_evidence": 3, "strength": 0.5},
                     {"question_no": 1, "level_evidence": 3, "strength": 0.5}]}, "grades[1].question_no"),
    ],
)
def test_audit_validates_input(sid, data, field):
    with pytest.raises(LvtestError) as ei:
        engine.audit(sid, data)
    assert ei.value.code == "invalid_audit"
    assert field in ei.value.extra["fields"]


def test_cli_transcript_and_audit(sid):
    runner = CliRunner()
    t = runner.invoke(app, ["transcript", sid])
    assert t.exit_code == 0 and len(json.loads(t.stdout)["turns"]) == 4
    a = runner.invoke(app, ["audit", sid, "--json", "-"], input=json.dumps(_regrades()))
    assert a.exit_code == 0, a.stdout
    assert json.loads(a.stdout)["agreement"]["exact_level_rate"] == 1.0
    missing = runner.invoke(app, ["audit", sid])
    assert missing.exit_code == 1 and json.loads(missing.stdout)["error"]["code"] == "invalid_json"
