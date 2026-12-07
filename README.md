# lvtest — resume-based developer level test

<!-- mcp-name: io.github.Almondshin/lvtest -->

**English** | [한국어](README.ko.md)

lvtest interviews you on your own resume. It runs as a Claude Code plugin (`/lvtest`) or as an MCP server for any MCP client. It asks follow-up questions the way an interviewer would, grades seven competency axes from 1 to 5 against a fixed rubric, and reports an overall level from L1 (Entry) to L5 (Staff).

It is a **self-assessment tool**: use it to find out where you stand and what to work on next. It is not designed to screen candidates.

```
/lvtest ~/Documents/resume.pdf
```

## Tracks

One session covers one track. Each track has its own seven axes. All four tracks are built in, in English and Korean.

| Track | Aliases | Axes |
|---|---|---|
| `backend` | `be`, `server` | API & service design · data modeling, databases & transactions · concurrency, performance & caching · architecture & trade-offs · testing & quality · operations, deployment & observability · security & authentication |
| `frontend` | `fe`, `front`, `web` | component & UI design · state management & data fetching · rendering & performance · architecture & build · testing & quality · accessibility, UX & compatibility · delivery, observability & security |
| `devops` | `ops`, `infra`, `sre` | IaC & provisioning · CI/CD & release · containers & orchestration · observability & incident response · reliability, scaling & capacity · network & infrastructure · security, secrets & compliance |
| `data` | `de`, `dataeng`, `data-engineering` | data modeling & warehousing · batch pipelines & orchestration · streaming & real-time processing · distributed processing, performance & cost · data quality & testing · platform operations & observability · governance & security |

## Requirements

- [Claude Code](https://claude.com/claude-code)
- [uv](https://docs.astral.sh/uv/) (uv manages Python 3.11+ for you)

## Install

### Claude Code plugin

From the plugin marketplace in this repository:

```
/plugin marketplace add Almondshin/lvtest
/plugin install lvtest@lvtest
```

Or from a local clone:

```bash
git clone https://github.com/Almondshin/lvtest ~/dev/lvtest
claude --plugin-dir ~/dev/lvtest
```

### MCP server

The same engine runs as a local MCP server (stdio) for Claude Desktop, Claude Code, Cursor and other MCP clients. It runs on your machine; your resume and answers are not sent to any server of ours. The only requirement is [uv](https://docs.astral.sh/uv/); `uvx` fetches the server straight from this repository.

**Claude Code**

```bash
claude mcp add lvtest -- uvx --from git+https://github.com/Almondshin/lvtest lvtest-mcp
```

**Claude Desktop, Cursor and other clients** — add this to the client's MCP configuration (for Claude Desktop: Settings → Developer → Edit Config, then restart the app):

```json
{
  "mcpServers": {
    "lvtest": {
      "command": "uvx",
      "args": ["--from", "git+https://github.com/Almondshin/lvtest", "lvtest-mcp"]
    }
  }
}
```

If the client cannot find `uvx`, put its full path in `command` (`which uvx` prints it).

## Usage

### Over MCP

Ask in plain words. Name the track and the language if you want something other than backend in the language you are writing in:

| You say | What runs |
|---|---|
| "Run a level test on /Users/me/Documents/resume.pdf" | backend, your language |
| "Frontend level test with /Users/me/resume.pdf" | frontend |
| "DevOps level test in English, resume at /Users/me/resume.pdf" | devops, English |
| "Data engineering level test, I don't have a resume file" | data; you describe your experience instead |
| "Backend level test, 10 questions, no follow-ups, /Users/me/resume.pdf" | a short session (see [Session length](#session-length)) |
| "Audit the grading of my last level test" | grading consistency audit |
| "Show my level test history" | past sessions |

Give the resume as a full path: the server reads the file from your disk. If your client lists MCP prompts, the `lvtest` prompt does the same with `track`, `lang`, `resume_path`, `questions` and `followups` arguments.

The server exposes 14 tools. The model reads the procedure from `lvtest_guide` and then drives the interview with `lvtest_start`, `lvtest_profile`, `lvtest_next`, `lvtest_ask`, `lvtest_grade` and `lvtest_finish`; `lvtest_report` returns the full report, `lvtest_transcript` and `lvtest_audit` run the audit, and `lvtest_tracks`, `lvtest_status`, `lvtest_history` and `lvtest_sessions` are for looking things up. Your client will ask you to approve the tools on first use.

### As a Claude Code plugin

```
/lvtest ~/Documents/resume.pdf            # backend (default)
/lvtest fe ~/Documents/resume.pdf         # frontend
/lvtest devops ~/Documents/resume.pdf     # DevOps / infrastructure
/lvtest data ~/Documents/resume.pdf       # data engineering
/lvtest devops en ~/Documents/resume.pdf  # force English (or `ko` for Korean)
/lvtest be                                # no resume file: describe your experience instead
/lvtest be 10 ~/Documents/resume.pdf      # at most 10 questions
/lvtest fe 15 nofollow ~/resume.pdf       # 15 questions, no follow-up questions
/lvtest audit                             # measure grading consistency of the latest session
```

- **Resume formats**: pdf, docx, md, txt. Scanned PDFs without a text layer are not supported.
- **Language**: English and Korean. Without a language token the interview follows the language you write in. Questions, rubric and report all use the session language.
- **No resume**: omit the path and you are asked to paste your resume text or describe your experience in a few sentences. That text is used in place of the resume.
- During the interview you can answer "I don't know", "skip", or "stop".

### Session length

Before the first question you are asked two things, so a session does not have to be long:

| Setting | Choices | Default |
|---|---|---|
| Number of questions | any number from 7 to 25 — for example 10, 15, 20 | 25 |
| Follow-up questions | on / off | on |

- **Number of questions** is an upper limit. The interview still ends earlier when every axis is settled. Every one of the seven axes gets at least one question, however small the limit.
- **Follow-up questions off** means one question per topic: no "why" and "what if" follow-ups on the same topic. Such a session has at most 14 questions.
- Shorter sessions are less certain. The report shows the confidence per axis and states the settings that were used.

Say "default" to skip the choice, or give it up front (`/lvtest be 10 nofollow …`, or "10 questions, no follow-ups" over MCP) and you are not asked.

With the defaults a session takes about 15–22 questions. The report is written to `~/.lvtest/reports/` as Markdown, and the next session on the same track is compared with it.

## How it works

The design goal is that the result does not drift from run to run. Claude does only the work that needs judgment; everything else is deterministic, tested Python.

| Who | Does what |
|---|---|
| **`lvtest` CLI** (deterministic) | extracts resume text, stores session state, chooses the next axis and depth, validates grade JSON, computes scores and confidence, decides when to stop, renders the report, compares with history |
| **Claude** (following `skills/lvtest/SKILL.md`, or `lvtest_guide` over MCP) | extracts per-axis hooks from the resume, writes each question, compares each answer with the rubric and writes the grade JSON, writes the final summary |

One turn:

1. `lvtest next` picks **the axis it is least sure about** and a depth stage, and returns the rubric anchors for it.
2. Claude writes one question that quotes your resume.
3. You answer.
4. Claude grades the answer against the anchors and submits it with `lvtest grade`; the CLI validates it and decides whether to continue.

Depth stages: S1 experience → S2 rationale and alternatives → S3 trade-offs and limits → S4 changed conditions. If an answer clears the stage, the next question digs deeper on the same topic; otherwise the interview moves to another axis. With follow-up questions off, every question stays at S1.

Scoring:

```
axis score  = Σ(strength × level_evidence) / Σstrength
variance    = Σ(strength × (level_evidence − score)²) / Σstrength
confidence  = min(1, Σstrength / 2) × (1 − min(variance, 1) / 2)
overall     = mean of the axis scores (equal weight)
level       = floor(overall + 0.5), clamped to 1..5
```

The interview ends when every axis reaches confidence 0.7, or at the question limit (25 unless you chose fewer), or when you stop.

### Grading consistency audit

Grading is the one step an LLM performs, so lvtest can measure how stable it is. `/lvtest audit` re-grades every answer of a finished session without seeing the original grades, and `lvtest audit` compares the two: exact-agreement rate, within-one-level rate, mean level difference, how many pass/fail decisions flipped, and whether the overall level stayed the same. The audit never modifies the session.

## Custom tracks

A track is a pair of rubric files: `<track>.yaml` (Korean) and `en/<track>.yaml` (English). Besides the built-in tracks, lvtest loads any track you put in `~/.lvtest/rubrics/` (`$LVTEST_HOME/rubrics/`):

```
~/.lvtest/rubrics/
├── mobile.yaml
└── en/
    └── mobile.yaml
```

The track then appears in `lvtest tracks` and works with `/lvtest mobile` and over MCP. Updating lvtest does not touch this folder, and a custom track cannot replace a built-in one. See [Development](#development) for the file format.

## Privacy

Everything stays on your machine. Resume text, your answers, sessions and reports are stored under `~/.lvtest/` (override with `LVTEST_HOME`). lvtest itself makes no network calls (uv downloads the Python dependencies on first run); the interview runs inside your Claude Code session, so your answers go to Claude like any other message you type.

## Development

```bash
uv sync
uv run pytest
uv run lvtest --help
uv run lvtest tracks     # tracks and their axes
uv run lvtest-mcp        # MCP server on stdio
```

The built-in rubrics live in `src/lvtest/rubric/<track>.yaml` (Korean, the source) and `src/lvtest/rubric/en/<track>.yaml` (English).

To write a track:

1. Copy `backend.yaml` and its English translation from `src/lvtest/rubric/`, and rewrite them with exactly seven axes. Both files must have the same axis keys.
2. Set `track` to the file name and list the short names in `aliases`.
3. Put the files in `~/.lvtest/rubrics/` (a personal track) or in `src/lvtest/rubric/` (a built-in track).

The tests check that every built-in track loads in every language and that the translations have the same structure.

Design notes (Korean): [`docs/how-lvtest-was-built.md`](docs/how-lvtest-was-built.md), [`docs/superpowers/specs/2026-08-24-lvtest-design.md`](docs/superpowers/specs/2026-08-24-lvtest-design.md)

## License

[MIT](LICENSE)
