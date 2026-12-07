import json
import sys

import typer

from lvtest import __version__, engine
from lvtest.errors import LvtestError
from lvtest.rubric import DEFAULT_LANG, DEFAULT_TRACK, LANGS, available_tracks, track_aliases

app = typer.Typer(add_completion=False, help="Resume-based developer level test engine (backend / frontend / devops / data)")


def _emit(obj) -> None:
    typer.echo(json.dumps(obj, ensure_ascii=False, indent=2))


def _run(fn, *args, **kwargs) -> None:
    try:
        _emit(fn(*args, **kwargs))
    except LvtestError as e:
        _emit(e.to_dict())
        raise typer.Exit(code=1)
    except Exception as e:  # noqa: BLE001 — CLI boundary: stdout must stay a single JSON object
        _emit({"error": {"code": "internal", "message": f"{type(e).__name__}: {e}"}})
        raise typer.Exit(code=1)


def _read_json_arg(value: str, what: str) -> dict:
    raw = sys.stdin.read() if value == "-" else value
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as e:
        raise LvtestError("invalid_json", f"{what}: {e.msg} at pos {e.pos}")
    if not isinstance(data, dict):
        raise LvtestError("invalid_json", f"{what}: top-level must be a JSON object")
    return data


@app.callback(invoke_without_command=True)
def main(
    ctx: typer.Context,
    version: bool = typer.Option(False, "--version", help="Print the version"),
) -> None:
    if version:
        _emit({"lvtest": __version__})
        raise typer.Exit()
    if ctx.invoked_subcommand is None:
        typer.echo(ctx.get_help())
        raise typer.Exit()


@app.command(help="Create a session from a resume file (or from --text, a self-introduction)")
def start(
    resume_path: str | None = typer.Argument(None, help="Path to a pdf / docx / md resume (omit when using --text)"),
    track: str = typer.Option(
        DEFAULT_TRACK,
        "--track",
        help=f"Track {available_tracks()} · aliases {sorted(track_aliases())}",
    ),
    lang: str = typer.Option(DEFAULT_LANG, "--lang", help=f"Rubric and report language {sorted(LANGS)}"),
    text: str | None = typer.Option(None, "--text", help="Self-introduction text used instead of a resume (- reads stdin)"),
    questions: int | None = typer.Option(None, "--questions", help="Question limit for this session, 7-25 (default 25)"),
    followups: bool = typer.Option(True, "--followups/--no-followups", help="Ask follow-up questions on each topic"),
) -> None:
    if text == "-":
        text = sys.stdin.read()
    _run(engine.start, resume_path, track, lang=lang, text=text, max_questions=questions, followups=followups)


@app.command(help="Store the per-axis profile JSON written by Claude (--json - reads stdin)")
def profile(session_id: str, json_: str | None = typer.Option(None, "--json")) -> None:
    if json_ is None:
        _emit(LvtestError("invalid_json", "pass --json <profile> (or --json - for stdin)").to_dict())
        raise typer.Exit(code=1)
    _run(lambda: engine.profile(session_id, _read_json_arg(json_, "profile")))


@app.command("next", help="Return the axis, depth stage and anchors to ask about next (no state change)")
def next_cmd(session_id: str) -> None:
    _run(engine.next_question, session_id)


@app.command(help="Record the question that was actually asked")
def ask(session_id: str, question: str | None = typer.Option(None, "--question")) -> None:
    if question is None:
        _emit(LvtestError("invalid_question", 'pass --question "<text>"').to_dict())
        raise typer.Exit(code=1)
    if question == "-":
        question = sys.stdin.read()
    _run(engine.ask, session_id, question)


@app.command(help="Validate and record a grade JSON (--json - reads stdin, --ungradable records an ungradable answer)")
def grade(
    session_id: str,
    json_: str | None = typer.Option(None, "--json"),
    ungradable: bool = typer.Option(False, "--ungradable"),
) -> None:
    if ungradable:
        _run(engine.grade_ungradable, session_id)
        return
    if json_ is None:
        _emit(LvtestError("invalid_json", "pass --json <grade> (or --json - for stdin) or --ungradable").to_dict())
        raise typer.Exit(code=1)
    _run(lambda: engine.grade(session_id, _read_json_arg(json_, "grade")))


@app.command(help="Return the current state and what to do next (for recovery)")
def status(session_id: str) -> None:
    _run(engine.status, session_id)


@app.command(help="Write the report. Call again with --summary to attach the summary")
def finish(
    session_id: str,
    reason: str | None = typer.Option(None, "--reason", help="done | max | user_stop"),
    summary: str | None = typer.Option(None, "--summary"),
) -> None:
    _run(engine.finish, session_id, reason, summary)


@app.command(help="Return questions and answers for re-grading (original grades are left out)")
def transcript(session_id: str) -> None:
    _run(engine.transcript, session_id)


@app.command(help="Compare re-grades with the original grades (--json - reads stdin; the session is not changed)")
def audit(session_id: str, json_: str | None = typer.Option(None, "--json")) -> None:
    if json_ is None:
        _emit(LvtestError("invalid_json", "pass --json <regrades> (or --json - for stdin)").to_dict())
        raise typer.Exit(code=1)
    _run(lambda: engine.audit(session_id, _read_json_arg(json_, "audit")))


@app.command(help="List the supported tracks and their axes")
def tracks() -> None:
    _run(engine.tracks)


@app.command(help="List finished sessions (newest first)")
def history() -> None:
    _run(engine.history)


@app.command(help="List unfinished sessions")
def sessions() -> None:
    _run(engine.sessions)


if __name__ == "__main__":
    app()
