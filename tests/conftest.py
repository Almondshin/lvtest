from datetime import datetime, timezone

import pytest

from lvtest.models import ProfileAxis, ResumeInfo, Session


@pytest.fixture(autouse=True)
def isolated_home(tmp_path, monkeypatch):
    home = tmp_path / "lvtest-home"
    monkeypatch.setenv("LVTEST_HOME", str(home))
    return home


NOW = datetime(2026, 8, 24, 12, 0, tzinfo=timezone.utc)

PROFILE = {
    "api_design": {"relevance": 0.6, "hooks": ["주문 API를 REST로 설계"]},
    "data_db": {"relevance": 0.9, "hooks": ["재고 차감에 비관적 락 적용", "PostgreSQL 마이그레이션 주도"]},
    "concurrency_perf": {"relevance": 0.7, "hooks": ["Redis 캐시로 응답 40% 개선"]},
    "architecture": {"relevance": 0.5, "hooks": ["모놀리스를 도메인별 모듈로 분리"]},
    "testing_quality": {"relevance": 0.3, "hooks": ["JUnit 통합 테스트 작성"]},
    "ops_infra": {"relevance": 0.4, "hooks": ["GitHub Actions로 배포 자동화"]},
    "security": {"relevance": 0.1, "hooks": []},
}

# 추가 트랙(루브릭 팩) 테스트용 가짜 트랙. 내장 backend 루브릭을 복사해 이름과 마지막 축만 바꾼다.
PACK_AXIS_KEYS = [
    "api_design", "data_db", "concurrency_perf", "architecture",
    "testing_quality", "ops_infra", "store_release",
]
PACK_PROFILE = {k: {"relevance": 0.5, "hooks": ["훅"]} for k in PACK_AXIS_KEYS[:-1]}
PACK_PROFILE["store_release"] = {"relevance": 0.1, "hooks": []}

PROFILES = {"backend": PROFILE, "mobile": PACK_PROFILE}


def install_pack(home, track="mobile", label="모바일", aliases=("app", "ios"), langs=("ko", "en")):
    """LVTEST_HOME/rubrics 아래에 추가 트랙을 설치한다."""
    import yaml

    from lvtest.rubric import builtin_rubric_dir

    for lang in langs:
        rel = "backend.yaml" if lang == "ko" else f"{lang}/backend.yaml"
        data = yaml.safe_load((builtin_rubric_dir() / rel).read_text(encoding="utf-8"))
        data["track"] = track
        data["label"] = label if lang == "ko" else track.capitalize()
        data["aliases"] = list(aliases)
        data["axes"] = {("store_release" if k == "security" else k): v for k, v in data["axes"].items()}
        dest = home / "rubrics" / (f"{track}.yaml" if lang == "ko" else f"{lang}/{track}.yaml")
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")


@pytest.fixture
def pack(isolated_home):
    install_pack(isolated_home)
    return isolated_home / "rubrics"


def make_session(**overrides) -> Session:
    track = overrides.pop("track", "backend")
    base = dict(
        id="20260824-120000-abc123",
        created_at=NOW.isoformat(timespec="seconds"),
        track=track,
        rubric_version="1",
        resume=ResumeInfo(path="/tmp/r.md", sha256="0" * 64, text="이력서 본문", chars=6),
        profile={k: ProfileAxis(**v) for k, v in PROFILES.get(track, PROFILE).items()},
        state="need_question",
    )
    base.update(overrides)
    return Session(**base)
