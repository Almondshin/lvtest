from __future__ import annotations

from pathlib import Path

import yaml
from pydantic import BaseModel, Field, ValidationError, model_validator

from lvtest.errors import LvtestError
from lvtest.paths import lvtest_home

BACKEND_AXIS_KEYS: list[str] = [
    "api_design",
    "data_db",
    "concurrency_perf",
    "architecture",
    "testing_quality",
    "ops_infra",
    "security",
]

# 트랙이 달라도 축 개수는 7로 고정한다 — 25문항 안에서 축당 확신도를 채울 수 있는 상한이다.
AXIS_COUNT = 7

DEFAULT_TRACK = "backend"

DEFAULT_LANG = "ko"

# 루브릭·리포트 언어. ko 가 원본이고 나머지는 rubric/<lang>/ 아래에 같은 구조의 번역본을 둔다.
LANGS: tuple[str, ...] = ("ko", "en")


def resolve_lang(lang: str | None) -> str:
    key = (lang or "").strip().lower()
    if not key:
        return DEFAULT_LANG
    if key not in LANGS:
        raise LvtestError(
            "unknown_lang",
            f"unknown language '{lang}'; use one of {sorted(LANGS)}",
            lang=lang,
            available=sorted(LANGS),
        )
    return key


def builtin_rubric_dir() -> Path:
    return Path(__file__).parent / "rubric"


def pack_rubric_dir() -> Path:
    """추가 트랙(루브릭 팩)을 두는 곳. 내장 디렉터리와 같은 구조다: <track>.yaml, <lang>/<track>.yaml"""
    return lvtest_home() / "rubrics"


def _rubric_dirs() -> list[Path]:
    # 내장이 먼저다 — 팩이 내장 트랙을 덮어쓸 수 없다.
    return [builtin_rubric_dir(), pack_rubric_dir()]


def _track_files() -> dict[str, Path]:
    found: dict[str, Path] = {}
    for base in _rubric_dirs():
        if not base.is_dir():
            continue
        for path in sorted(base.glob("*.yaml")):
            found.setdefault(path.stem.lower(), path)
    return found


def builtin_tracks() -> list[str]:
    return sorted(p.stem.lower() for p in builtin_rubric_dir().glob("*.yaml"))


def available_tracks() -> list[str]:
    return sorted(_track_files())


def track_aliases() -> dict[str, str]:
    """사용자가 /lvtest 에 쓰는 별칭 -> 트랙 이름. 별칭은 각 루브릭 파일의 `aliases` 에 적는다."""
    files = _track_files()
    aliases: dict[str, str] = {name: name for name in files}
    for name, path in files.items():
        try:
            declared = (yaml.safe_load(path.read_text(encoding="utf-8")) or {}).get("aliases") or []
        except (yaml.YAMLError, OSError, AttributeError):
            continue  # 깨진 파일은 load_rubric 이 invalid_rubric 으로 알린다
        if not isinstance(declared, list):
            continue
        for alias in declared:
            aliases.setdefault(str(alias).strip().lower(), name)
    return aliases


def resolve_track(track: str | None) -> str:
    """별칭('be', 'server', ...)을 루브릭 트랙 이름으로 바꾼다. 빈 값은 기본 트랙."""
    key = (track or "").strip().lower()
    if not key:
        return DEFAULT_TRACK
    aliases = track_aliases()
    if key not in aliases:
        raise LvtestError(
            "unknown_track",
            f"track '{track}' is not installed; installed tracks: {available_tracks()} "
            f"(aliases: {sorted(aliases)}). Additional tracks are rubric packs placed in {pack_rubric_dir()}",
            track=track,
            available=available_tracks(),
            pack_dir=str(pack_rubric_dir()),
        )
    return aliases[key]


class Stage(BaseModel):
    goal: str
    pass_level: int = Field(ge=1, le=5)


class Axis(BaseModel):
    key: str
    name: str
    description: str
    levels: dict[int, list[str]]
    probes: dict[int, str]

    @model_validator(mode="after")
    def _check(self) -> "Axis":
        if set(self.levels) != {1, 2, 3, 4, 5}:
            raise ValueError(f"{self.key}: levels must be exactly 1..5")
        empty = [l for l, v in self.levels.items() if not v]
        if empty:
            raise ValueError(f"{self.key}: level {empty} has no anchor")
        if set(self.probes) != {1, 2, 3, 4}:
            raise ValueError(f"{self.key}: probes must be exactly 1..4")
        return self


class Rubric(BaseModel):
    version: str
    track: str
    label: str
    levels: dict[int, str]
    stages: dict[int, Stage]
    axes: list[Axis]

    @model_validator(mode="after")
    def _check(self) -> "Rubric":
        keys = [a.key for a in self.axes]
        if len(keys) != AXIS_COUNT:
            raise ValueError(f"a track must have exactly {AXIS_COUNT} axes, got {len(keys)}: {keys}")
        if len(set(keys)) != len(keys):
            raise ValueError(f"axis keys must be unique, got {keys}")
        if set(self.stages) != {1, 2, 3, 4}:
            raise ValueError("stages must be exactly 1..4")
        if set(self.levels) != {1, 2, 3, 4, 5}:
            raise ValueError("levels must be exactly 1..5")
        return self

    @property
    def axis_keys(self) -> list[str]:
        return [a.key for a in self.axes]

    def axis(self, key: str) -> Axis:
        for a in self.axes:
            if a.key == key:
                return a
        raise KeyError(key)


def rubric_path(track: str, lang: str = DEFAULT_LANG) -> Path:
    rel = Path(f"{track}.yaml") if lang == DEFAULT_LANG else Path(lang) / f"{track}.yaml"
    for base in _rubric_dirs():
        if (base / rel).exists():
            return base / rel
    return builtin_rubric_dir() / rel


def parse_rubric(data: dict) -> Rubric:
    try:
        axes = [Axis(key=k, **v) for k, v in data["axes"].items()]
        return Rubric(
            version=str(data["version"]),
            track=data["track"],
            label=data.get("label") or data["track"],
            levels=data["levels"],
            stages=data["stages"],
            axes=axes,
        )
    except (ValidationError, ValueError, KeyError, TypeError) as e:
        raise LvtestError("invalid_rubric", f"rubric is invalid: {e}") from e


def load_rubric(track: str | None = DEFAULT_TRACK, lang: str | None = DEFAULT_LANG) -> Rubric:
    track = resolve_track(track)
    lang = resolve_lang(lang)
    path = rubric_path(track, lang)
    if not path.exists():
        raise LvtestError(
            "unknown_track",
            f"no rubric file for track '{track}' (lang '{lang}')",
            track=track,
            lang=lang,
            available=available_tracks(),
        )
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as e:
        raise LvtestError("invalid_rubric", f"rubric file {path.name} is not valid YAML: {e}", track=track) from e
    rubric = parse_rubric(data)
    if rubric.track != track:
        raise LvtestError(
            "invalid_rubric",
            f"rubric file {path.name} declares track '{rubric.track}' but was loaded as '{track}'",
            track=track,
        )
    return rubric
