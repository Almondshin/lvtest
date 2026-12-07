from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

AnswerKind = Literal["answered", "dont_know", "pass", "ungradable"]
State = Literal["need_profile", "need_question", "awaiting_answer", "need_finish", "finished"]
EndReason = Literal["done", "max", "user_stop"]
Lang = Literal["ko", "en"]
ResumeSource = Literal["file", "text"]


class Grade(BaseModel):
    axis: str
    level_evidence: int = Field(ge=1, le=5)
    strength: float = Field(ge=0.0, le=1.0)
    answer_kind: AnswerKind = "answered"
    signals: list[str] = Field(default_factory=list)
    gaps: list[str] = Field(default_factory=list)
    quote: str = ""


class Turn(BaseModel):
    question_no: int
    stage: int
    question: str
    asked_at: str
    answer: str = ""  # 답변 전문 — 채점 일관성 감사(transcript/audit)에서 다시 채점할 때 쓴다
    grade: Grade | None = None


class Thread(BaseModel):
    axis: str
    hook: str
    stage: int = 1
    open: bool = True
    turns: list[Turn] = Field(default_factory=list)


class ProfileAxis(BaseModel):
    relevance: float = Field(ge=0.0, le=1.0)
    hooks: list[str] = Field(default_factory=list, max_length=5)


class ResumeInfo(BaseModel):
    path: str
    sha256: str
    text: str
    chars: int
    source: ResumeSource = "file"  # text = 이력서 파일 없이 자기소개 텍스트로 시작한 세션


class AvoidQuestion(BaseModel):
    axis: str
    text: str


class Session(BaseModel):
    id: str
    created_at: str
    track: str
    lang: Lang = "ko"
    rubric_version: str
    resume: ResumeInfo
    profile: dict[str, ProfileAxis] | None = None
    threads: list[Thread] = Field(default_factory=list)
    state: State = "need_profile"
    end_reason: EndReason | None = None
    finished: str | None = None
    summary: str | None = None
    avoid_questions: list[AvoidQuestion] = Field(default_factory=list)
    max_questions: int = 25  # 이 세션의 문항 상한 (start 에서 정한다)
    followups: bool = True  # False 면 꼬리 질문 없이 주제마다 한 문항만 묻는다

    @property
    def question_no(self) -> int:
        return sum(len(t.turns) for t in self.threads)

    def open_thread_index(self) -> int | None:
        for i, t in enumerate(self.threads):
            if t.open:
                return i
        return None

    def turns_for_axis(self, axis: str) -> list[Turn]:
        return [turn for t in self.threads if t.axis == axis for turn in t.turns]

    def last_turn(self) -> Turn | None:
        turns = [turn for t in self.threads for turn in t.turns]
        return max(turns, key=lambda t: t.question_no) if turns else None

    def all_questions(self) -> list[AvoidQuestion]:
        turns = [(turn.question_no, t.axis, turn.question) for t in self.threads for turn in t.turns]
        return [AvoidQuestion(axis=a, text=q) for _, a, q in sorted(turns)]
