"""트랙 선택 — 별칭 해석, 추가 트랙(루브릭 팩), 트랙별 리포트와 격리."""
import json

import pytest
from typer.testing import CliRunner

from lvtest import engine
from lvtest.cli import app
from lvtest.errors import LvtestError
from lvtest.report import render_report
from lvtest.rubric import available_tracks, load_rubric, pack_rubric_dir, resolve_track, track_aliases
from lvtest.scoring import compute_all, compute_overall
from lvtest.session import load_session
from tests.conftest import NOW, PACK_AXIS_KEYS, PACK_PROFILE, PROFILE, install_pack, make_session


# ---------- 내장 트랙 ----------

@pytest.mark.parametrize(
    "given,expected",
    [
        (None, "backend"), ("", "backend"), ("be", "backend"), ("backend", "backend"), ("BE", "backend"), ("  server ", "backend"),
        ("devops", "devops"), ("ops", "devops"), ("infra", "devops"), ("sre", "devops"),
        ("fe", "frontend"), ("front", "frontend"), ("web", "frontend"),
        ("de", "data"), ("dataeng", "data"), ("data-engineering", "data"),
    ],
)
def test_resolve_track_accepts_builtin_aliases(given, expected):
    assert resolve_track(given) == expected


def test_four_tracks_are_built_in():
    assert available_tracks() == ["backend", "data", "devops", "frontend"]
    assert sorted(set(track_aliases().values())) == ["backend", "data", "devops", "frontend"]
    assert track_aliases()["be"] == "backend" and track_aliases()["sre"] == "devops"


@pytest.mark.parametrize(
    "track,label,first_axis",
    [("backend", "백엔드", "api_design"), ("frontend", "프런트엔드", "component_design"),
     ("devops", "데브옵스", "iac_provisioning"), ("data", "데이터 엔지니어링", "data_modeling")],
)
def test_builtin_rubric_is_complete(track, label, first_axis):
    r = load_rubric(track)
    assert r.track == track and r.label == label and r.axis_keys[0] == first_axis
    assert {s: r.stages[s].pass_level for s in (1, 2, 3, 4)} == {1: 2, 2: 3, 3: 4, 4: 5}
    for axis in r.axes:
        assert axis.name and axis.description
        assert all(axis.levels[level] for level in (1, 2, 3, 4, 5))
        assert all(axis.probes[stage].strip() for stage in (1, 2, 3, 4))


def test_resolve_track_rejects_unknown_and_points_at_the_pack_directory(isolated_home):
    with pytest.raises(LvtestError) as ei:
        resolve_track("golang")
    assert ei.value.code == "unknown_track"
    assert ei.value.extra["track"] == "golang"
    assert ei.value.extra["available"] == ["backend", "data", "devops", "frontend"]
    assert ei.value.extra["pack_dir"] == str(isolated_home / "rubrics")
    assert pack_rubric_dir() == isolated_home / "rubrics"


def test_backend_rubric_has_label():
    assert load_rubric("backend").label == "백엔드"


# ---------- 추가 트랙(루브릭 팩) ----------

def test_installed_pack_becomes_a_track(pack):
    assert available_tracks() == ["backend", "data", "devops", "frontend", "mobile"]
    r = load_rubric("mobile")
    assert r.track == "mobile" and r.label == "모바일"
    assert r.axis_keys == PACK_AXIS_KEYS
    assert {s: r.stages[s].pass_level for s in (1, 2, 3, 4)} == {1: 2, 2: 3, 3: 4, 4: 5}


@pytest.mark.parametrize("alias", ["mobile", "app", "IOS", " app "])
def test_pack_declares_its_own_aliases(pack, alias):
    assert resolve_track(alias) == "mobile"
    assert load_rubric(alias).track == "mobile"


def test_pack_loads_in_english(pack):
    en = load_rubric("mobile", "en")
    assert en.track == "mobile" and en.axis_keys == PACK_AXIS_KEYS


def test_pack_without_a_translation_reports_the_missing_language(isolated_home):
    install_pack(isolated_home, langs=("ko",))
    assert load_rubric("mobile").track == "mobile"
    with pytest.raises(LvtestError) as ei:
        load_rubric("mobile", "en")
    assert ei.value.code == "unknown_track" and ei.value.extra["lang"] == "en"


def test_pack_cannot_replace_a_builtin_track_or_its_aliases(isolated_home):
    install_pack(isolated_home, track="backend", label="가짜")
    install_pack(isolated_home, track="mobile", aliases=("be", "app"))
    assert load_rubric("backend").label == "백엔드"
    assert resolve_track("be") == "backend"
    assert resolve_track("app") == "mobile"


def test_broken_pack_file_does_not_break_other_tracks(isolated_home):
    install_pack(isolated_home)
    (isolated_home / "rubrics" / "broken.yaml").write_text("track: [unclosed", encoding="utf-8")
    assert resolve_track("be") == "backend" and resolve_track("app") == "mobile"
    with pytest.raises(LvtestError) as ei:
        load_rubric("broken")
    assert ei.value.code == "invalid_rubric"


# ---------- 세션 ----------

@pytest.fixture
def resume(tmp_path):
    p = tmp_path / "resume.md"
    p.write_text("# 김모바일\n- 앱 스토어 배포 자동화\n", encoding="utf-8")
    return p


def test_start_normalizes_alias_to_canonical_track(resume):
    out = engine.start(str(resume), track="be", now=NOW, session_id="t1")
    assert out["track"] == "backend"
    assert load_session("t1").track == "backend"


def test_start_with_a_pack_track_returns_its_axes(resume, pack):
    out = engine.start(str(resume), track="app", now=NOW, session_id="t2")
    assert out["track"] == "mobile"
    assert [a["key"] for a in out["axes"]] == PACK_AXIS_KEYS
    assert load_session("t2").track == "mobile"


def test_start_rejects_unknown_track(resume):
    with pytest.raises(LvtestError) as ei:
        engine.start(str(resume), track="mobile", now=NOW, session_id="t3")
    assert ei.value.code == "unknown_track"


def test_unfinished_session_warning_names_the_track(resume, pack):
    engine.start(str(resume), track="mobile", now=NOW, session_id="earlier")
    out = engine.start(str(resume), track="mobile", now=NOW, session_id="later")
    assert any("earlier" in w and "mobile" in w for w in out["warnings"])


def test_profile_accepts_pack_axes(resume, pack):
    engine.start(str(resume), track="mobile", now=NOW, session_id="t4")
    out = engine.profile("t4", PACK_PROFILE)
    assert out["ok"] is True
    assert out["axes_without_hooks"] == ["store_release"]


def test_profile_rejects_axes_of_another_track(resume, pack):
    engine.start(str(resume), track="mobile", now=NOW, session_id="t5")
    with pytest.raises(LvtestError) as ei:
        engine.profile("t5", PROFILE)
    assert ei.value.code == "invalid_profile"
    assert "store_release" in ei.value.extra["fields"]


def test_pack_track_runs_a_question_turn(resume, pack):
    engine.start(str(resume), track="mobile", now=NOW, session_id="t6")
    engine.profile("t6", PACK_PROFILE)
    nxt = engine.next_question("t6")
    assert nxt["axis"] in PACK_AXIS_KEYS and nxt["anchors"]["3"]
    assert nxt["progress"]["axes_total"] == 7
    engine.ask("t6", "질문", now=NOW)
    graded = engine.grade("t6", {"axis": nxt["axis"], "level_evidence": 3, "strength": 0.8, "quote": "답"})
    assert graded["thread_status"] == "continue"


# ---------- 리포트 ----------

def test_report_title_follows_the_track(pack):
    r = load_rubric("mobile")
    s = make_session(track="mobile", state="finished", end_reason="user_stop", finished="t")
    stats = compute_all(s, r)
    text = render_report(s, r, stats, compute_overall(stats), None)
    assert text.startswith("# 모바일 레벨테스트 결과 — 2026-08-24")


# ---------- 트랙 격리 ----------

def test_avoid_questions_do_not_leak_across_tracks(resume, pack):
    from lvtest.models import Thread, Turn
    from lvtest.session import save_session

    finished_backend = make_session(
        id="be-done", track="backend", state="finished", finished="2026-08-01T00:00:00+00:00",
        threads=[Thread(axis="data_db", hook="h", open=False,
                        turns=[Turn(question_no=1, stage=1, question="백엔드 옛 질문", asked_at="t")])],
    )
    save_session(finished_backend)
    out = engine.start(str(resume), track="mobile", now=NOW, session_id="fresh-mobile")
    assert out["avoid_questions"] == []


# ---------- 트랙 목록 ----------

def test_engine_tracks_lists_each_track_with_its_axes(pack):
    out = engine.tracks()
    assert out["pack_dir"] == str(pack)
    assert [t["track"] for t in out["tracks"]] == ["backend", "data", "devops", "frontend", "mobile"]
    backend, data, devops, frontend, mobile = out["tracks"]
    assert devops["aliases"] == ["devops", "infra", "ops", "sre"]
    assert data["aliases"] == ["data", "data-engineering", "dataeng", "de"]
    assert frontend["aliases"] == ["fe", "front", "frontend", "web"]
    assert backend["label"] == "백엔드"
    assert backend["aliases"] == ["backend", "be", "server"]
    assert [a["key"] for a in mobile["axes"]] == PACK_AXIS_KEYS
    assert mobile["aliases"] == ["app", "ios", "mobile"]
    assert mobile["rubric_version"] == "1"


def test_tracks_command_emits_json():
    result = CliRunner().invoke(app, ["tracks"])
    assert result.exit_code == 0
    assert [t["track"] for t in json.loads(result.stdout)["tracks"]] == ["backend", "data", "devops", "frontend"]
