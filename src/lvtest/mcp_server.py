"""lvtest MCP 서버 — CLI와 같은 엔진을 MCP 도구로 노출한다 (stdio, 로컬 전용).

도구는 CLI와 같은 JSON을 돌려준다. 실패도 예외가 아니라 {"error": {...}} 로 돌려줘서
모델이 error.code 를 보고 스스로 복구할 수 있게 한다.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

from mcp.server.mcpserver import MCPServer

from lvtest import __version__, engine
from lvtest.errors import LvtestError
from lvtest.report import report_path_for
from lvtest.session import load_session

GUIDE_PATH = Path(__file__).parent / "interviewer.md"

INSTRUCTIONS = (
    "lvtest runs a resume-based developer level test: you interview the user with follow-up questions "
    "on their own resume, grade 7 competency axes against a fixed rubric, and the tools compute an L1–L5 level. "
    "It is a self-assessment, not a hiring screen. "
    "Before the first interview or audit in a conversation, call lvtest_guide and follow that procedure exactly: "
    "one question per turn, never reveal grades during the interview, and let lvtest_next decide what to ask about."
)


def guide_text() -> str:
    return GUIDE_PATH.read_text(encoding="utf-8")


def _call(fn: Callable[..., dict], *args: Any, **kwargs: Any) -> dict:
    try:
        return fn(*args, **kwargs)
    except LvtestError as e:
        return e.to_dict()
    except Exception as e:  # noqa: BLE001 — 도구 경계: 결과는 항상 JSON 객체 하나
        return {"error": {"code": "internal", "message": f"{type(e).__name__}: {e}"}}


def _report(session_id: str) -> dict:
    session = load_session(session_id)
    path = report_path_for(session)
    if not path.exists():
        raise LvtestError(
            "invalid_state",
            f"session '{session_id}' has no report yet; call lvtest_finish first",
            state=session.state,
        )
    return {"session_id": session.id, "report_path": str(path), "markdown": path.read_text(encoding="utf-8")}


def build_server() -> MCPServer:
    server = MCPServer(
        "lvtest",
        title="lvtest — resume-based developer level test",
        instructions=INSTRUCTIONS,
        website_url="https://github.com/Almondshin/lvtest",
        version=__version__,
    )

    @server.tool(description="Return the interviewer procedure. Call this once before running an interview or an audit.")
    def lvtest_guide() -> str:
        return guide_text()

    @server.tool(description="List the available tracks with their aliases and 7 axes.")
    def lvtest_tracks() -> dict:
        return _call(engine.tracks)

    @server.tool(
        description=(
            "Create an interview session. Pass exactly one of resume_path (absolute path to a pdf/docx/md/txt resume "
            "on this machine) or text (the user's resume text or self-introduction, verbatim). "
            "track defaults to backend; lang is 'ko' or 'en'. max_questions (7-25, default 25) caps the length of the "
            "interview; followups=false asks one question per topic with no follow-ups. "
            "Returns session_id, resume_text and the track's axes."
        )
    )
    def lvtest_start(
        resume_path: str | None = None,
        text: str | None = None,
        track: str | None = None,
        lang: str | None = None,
        max_questions: int | None = None,
        followups: bool = True,
    ) -> dict:
        return _call(engine.start, resume_path, track, lang=lang, text=text, max_questions=max_questions, followups=followups)

    @server.tool(
        description=(
            "Store the per-axis profile extracted from the resume: "
            '{<axis key>: {"relevance": 0-1, "hooks": [up to 5 claims the resume makes]}} for every axis of the track.'
        )
    )
    def lvtest_profile(session_id: str, profile: dict) -> dict:
        return _call(engine.profile, session_id, profile)

    @server.tool(
        description=(
            "Return what to ask next: axis, depth stage, rubric anchors, probe guide, resume hook and progress. "
            "Does not change state. continue=false means the interview is over."
        )
    )
    def lvtest_next(session_id: str) -> dict:
        return _call(engine.next_question, session_id)

    @server.tool(description="Record the question you are about to ask. After it succeeds, show the question and wait for the user's answer.")
    def lvtest_ask(session_id: str, question: str) -> dict:
        return _call(engine.ask, session_id, question)

    @server.tool(
        description=(
            "Record the grade for the pending answer: {axis, level_evidence 1-5, strength 0-1, answer_kind "
            "(answered | dont_know | pass), signals, gaps, quote, answer}. "
            "Pass ungradable=true instead when a valid grade cannot be produced. Returns whether to continue."
        )
    )
    def lvtest_grade(session_id: str, grade: dict | None = None, ungradable: bool = False) -> dict:
        if ungradable:
            return _call(engine.grade_ungradable, session_id)
        if grade is None:
            return LvtestError("invalid_grade", "pass grade={...} or ungradable=true", fields={"grade": "missing"}).to_dict()
        return _call(engine.grade, session_id, grade)

    @server.tool(description="Return the session's state and what to do next. Use it to recover when you lose track.")
    def lvtest_status(session_id: str) -> dict:
        return _call(engine.status, session_id)

    @server.tool(
        description=(
            "Compute the result and write the report. Call once without summary (reason='user_stop' if the user stopped), "
            "then again with summary to attach your one-paragraph summary."
        )
    )
    def lvtest_finish(session_id: str, reason: str | None = None, summary: str | None = None) -> dict:
        return _call(engine.finish, session_id, reason, summary)

    @server.tool(description="Return the finished session's full Markdown report (evidence quotes and the complete Q&A).")
    def lvtest_report(session_id: str) -> dict:
        return _call(_report, session_id)

    @server.tool(description="Return a finished session's questions, answers and anchors without the grades, for blind re-grading.")
    def lvtest_transcript(session_id: str) -> dict:
        return _call(engine.transcript, session_id)

    @server.tool(
        description=(
            "Compare blind re-grades with the original grades: grades=[{question_no, level_evidence, strength}, ...]. "
            "Returns agreement rates and whether the overall level is stable. Does not change the session."
        )
    )
    def lvtest_audit(session_id: str, grades: list[dict]) -> dict:
        return _call(engine.audit, session_id, {"grades": grades})

    @server.tool(description="List finished sessions, newest first.")
    def lvtest_history() -> dict:
        return _call(engine.history)

    @server.tool(description="List unfinished sessions.")
    def lvtest_sessions() -> dict:
        return _call(engine.sessions)

    @server.prompt(
        name="lvtest",
        title="Start a level test",
        description="Run a resume-based developer level test. All arguments are optional.",
    )
    def lvtest_prompt(track: str = "", lang: str = "", resume_path: str = "", questions: str = "", followups: str = "") -> str:
        request = [
            "Run an lvtest level test with me, following the procedure below.",
            f"Track: {track or 'backend (default)'}",
            f"Language: {lang or 'the language I am writing in'}",
            f"Resume: {resume_path or 'no file — ask me to describe my experience'}",
            f"Number of questions: {questions or 'ask me'}",
            f"Follow-up questions: {followups or 'ask me'}",
        ]
        return "\n".join(request) + "\n\n---\n\n" + guide_text()

    return server


def main() -> None:
    build_server().run("stdio")


if __name__ == "__main__":
    main()
