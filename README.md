# lvtest — resume-based developer level test

[한국어](README.ko.md)

lvtest is a Claude Code plugin that interviews you on your own resume. It asks follow-up questions the way an interviewer would, grades seven competency axes from 1 to 5 against a fixed rubric, and reports an overall level from L1 (Entry) to L5 (Staff).

It is a **self-assessment tool**: use it to find out where you stand and what to work on next. It is not designed to screen candidates.

```
/lvtest ~/Documents/resume.pdf
```

## Tracks

One session covers one track. Each track has its own seven axes.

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

## Usage

Inside Claude Code:

```
/lvtest ~/Documents/resume.pdf            # backend (default)
/lvtest fe ~/Documents/resume.pdf         # frontend
/lvtest devops ~/Documents/resume.pdf     # DevOps / infrastructure
/lvtest data ~/Documents/resume.pdf       # data engineering
/lvtest devops en ~/Documents/resume.pdf  # force English (or `ko` for Korean)
/lvtest be                                # no resume file: describe your experience instead
/lvtest audit                             # measure grading consistency of the latest session
```

- **Resume formats**: pdf, docx, md, txt. Scanned PDFs without a text layer are not supported.
- **Language**: English and Korean. Without a language token the interview follows the language you write in. Questions, rubric and report all use the session language.
- **No resume**: omit the path and you are asked to paste your resume text or describe your experience in a few sentences. That text is used in place of the resume.
- During the interview you can answer "I don't know", "skip", or "stop".

A session takes about 15–22 questions (25 at most). The report is written to `~/.lvtest/reports/` as Markdown, and the next session on the same track is compared with it.

## How it works

The design goal is that the result does not drift from run to run. Claude does only the work that needs judgment; everything else is deterministic, tested Python.

| Who | Does what |
|---|---|
| **`lvtest` CLI** (deterministic) | extracts resume text, stores session state, chooses the next axis and depth, validates grade JSON, computes scores and confidence, decides when to stop, renders the report, compares with history |
| **Claude** (following `skills/lvtest/SKILL.md`) | extracts per-axis hooks from the resume, writes each question, compares each answer with the rubric and writes the grade JSON, writes the final summary |

One turn:

1. `lvtest next` picks **the axis it is least sure about** and a depth stage, and returns the rubric anchors for it.
2. Claude writes one question that quotes your resume.
3. You answer.
4. Claude grades the answer against the anchors and submits it with `lvtest grade`; the CLI validates it and decides whether to continue.

Depth stages: S1 experience → S2 rationale and alternatives → S3 trade-offs and limits → S4 changed conditions. If an answer clears the stage, the next question digs deeper on the same topic; otherwise the interview moves to another axis.

Scoring:

```
axis score  = Σ(strength × level_evidence) / Σstrength
variance    = Σ(strength × (level_evidence − score)²) / Σstrength
confidence  = min(1, Σstrength / 2) × (1 − min(variance, 1) / 2)
overall     = mean of the axis scores (equal weight)
level       = floor(overall + 0.5), clamped to 1..5
```

The interview ends when every axis reaches confidence 0.7, or at 25 questions, or when you stop.

### Grading consistency audit

Grading is the one step an LLM performs, so lvtest can measure how stable it is. `/lvtest audit` re-grades every answer of a finished session without seeing the original grades, and `lvtest audit` compares the two: exact-agreement rate, within-one-level rate, mean level difference, how many pass/fail decisions flipped, and whether the overall level stayed the same. The audit never modifies the session.

## Privacy

Everything stays on your machine. Resume text, your answers, sessions and reports are stored under `~/.lvtest/` (override with `LVTEST_HOME`). lvtest itself makes no network calls (uv downloads the Python dependencies on first run); the interview runs inside your Claude Code session, so your answers go to Claude like any other message you type.

## Development

```bash
uv sync
uv run pytest
uv run lvtest --help
uv run lvtest tracks     # tracks and their axes
```

Rubrics live in `src/lvtest/rubric/<track>.yaml` (Korean, the source) and `src/lvtest/rubric/en/<track>.yaml` (English).

To add a track:

1. Write `src/lvtest/rubric/<track>.yaml` with exactly seven axes, and its translation `src/lvtest/rubric/en/<track>.yaml` with the same keys.
2. Register its aliases in `TRACK_ALIASES` in `src/lvtest/rubric.py`.

The tests check that every track loads in every language and that the translations have the same structure.

Design notes (Korean): [`docs/how-lvtest-was-built.md`](docs/how-lvtest-was-built.md), [`docs/superpowers/specs/2026-08-24-lvtest-design.md`](docs/superpowers/specs/2026-08-24-lvtest-design.md)

## License

[MIT](LICENSE)
