# AGENTS.md — Read Me First

You are an agent picking up work on `auto-pfe`. This file is your 60-second briefing and your map to the rest of the docs. **Read it before touching any code.**

## 1. What this project is, in one sentence

A local-or-cloud Python pipeline that scrapes Moroccan job boards, tailors LaTeX CVs per JD, drafts emails with Gmail attachments, and lets the user (BZIZ Imad, EMI Rabat, 2026 grad) approve every decision via Telegram or Excel — **never** auto-submitting anything.

## 2. The single rule you must not break

> **No auto-submit. No auto-send. Every state transition that puts the user's name in front of a recruiter requires an explicit human tap or click.**

This is not a politeness — it's the user's explicit, repeated requirement. The pipeline can do everything else automatically. It can draft, propose, queue, attach, and remind. The final "send to recruiter" action is always human-driven. If you propose a feature that violates this, push back or refuse.

A second rule that has near-equal weight: **don't change employer names, dates, education, or contact info** anywhere in the CV/cover/email pipeline, even in `ADAPTATION_MODE=aggressive`. Inventing skills and project bullets is allowed (user opted in). Inventing a job at a company they didn't work at is not.

## 3. How to get contextualized — read these in order

1. **This file** (you're here) — 5 min.
2. **`PROJECT.md`** — the deep reference. Mission, architecture, lifecycle, every file's role, all env vars, database schema, deploy shape. ~20 min read.
3. **`WORKLOG.md`** — chronological history of every agent's work. Read at least the last 3 entries to know what was just done and what's pending. Also contains the entry template you'll use when logging your own work.
4. **`README.md`** — the user-facing setup guide. Skim it; useful when the user asks "how do I…".
5. **`shared/config.py`** — the source of truth for every env var. Open it once so you know what knobs exist.
6. **`jobs/pipeline.py`** — the CLI surface. Every command lives here. Open it; it's the entry point to almost everything.
7. **Memory file** at `C:\Users\hj\.claude\projects\C--Users-hj-OneDrive-Bureau-PFE\memory\project_auto_pfe.md` — short structured summary. Already loaded into your context if the user is on this project.

After this you should be able to answer: where do I add a new job source? where does the bot store its state? what does `awaiting_confirmation` mean? If any of those are still fuzzy, re-read `PROJECT.md`.

## 4. Where things live

| Need to… | Go here |
|---|---|
| Add a new job source (board, RSS, API) | `jobs/sources/<name>.py` + register in `jobs/sources/__init__.py` |
| Change how a JD is extracted | `jobs/extract.py` (LLM prompt) |
| Tune fit scoring | `jobs/scoring.py` |
| Adjust CV tailoring prompts / modes | `jobs/adapter.py` (`_CV_RULES_*`) |
| Change the email draft prompt | `jobs/email_drafter.py` |
| Add a Telegram button / callback | `jobs/telegram_io.py` — note the `app:`/`tail:`/`mail:` namespaces |
| Add a CLI command | `jobs/pipeline.py` — `@cli.command(...)` |
| Add a DB column | `shared/schema.sql` (idempotent ALTER) + `shared/models.py` + `shared/db.py` |
| Touch GCP deploy | `Dockerfile`, `gcp/deploy.sh` |
| Look at the status of the world | `python -m jobs.pipeline status` (CLI) or `data/jobs.xlsx` |

## 5. Anti-conflict protocol

This project is worked on by multiple agents over time. **Before you make any non-trivial change:**

1. **Read the last 5 `WORKLOG.md` entries.** If your work overlaps with an in-progress entry (status `in-progress`), stop and ask the user before continuing.
2. **Append your own entry to `WORKLOG.md`** *as you start* with status `in-progress`, then update it to `done` when finished. The template is at the top of `WORKLOG.md`.
3. **Don't rewrite history.** Add new entries. Never edit other agents' entries.
4. **Commit at the end** with a conventional message (`feat:`, `fix:`, `refactor:`, `docs:`). Always run `python -m jobs.pipeline check` before claiming "done".

## 6. Guardrails when editing code

- **No new files in `jobs/outbox/`, `data/`, or `cvs/` via git** — these are .gitignored runtime artifacts.
- **Don't commit secrets** — `.env` is gitignored. Anything you add that needs a secret goes in `.env.example` as a documented placeholder.
- **Don't downgrade numpy.** `python-jobspy` pins NumPy 1.26 which has no Python 3.14 wheels and segfaults. We override to `numpy>=2.1` in `pyproject.toml`. If you reinstall deps, re-run `pip install --upgrade "numpy>=2.1"` and verify with `python -c "import jobspy"`.
- **Don't shortcut the lifecycle.** Status transitions are: `discovered → approved → ready → awaiting_confirmation → email_drafted → submitted`. Each transition has a clear trigger (cron stage or user tap). Don't skip steps; don't add side-channels.
- **Don't add tools that need extra user setup unless the user asked.** Each new env var is a tax on the user's onboarding. Default off, document in `.env.example`.

## 7. Verifying your changes

The user runs Windows. Test commands they can copy-paste:

```powershell
cd C:\Users\hj\OneDrive\Bureau\auto-pfe
.\.venv\Scripts\python -m jobs.pipeline check        # env + tools sanity
.\.venv\Scripts\python -m jobs.pipeline compile-test # latex round-trip
.\.venv\Scripts\python -c "from jobs import pipeline" # import smoke
```

If you change LLM prompts, run one real-world example through `discover --limit 1 --force` and eyeball the output. The user pays per token, so don't burn credits on stress tests.

## 8. When to ask the user vs. decide yourself

| Situation | Action |
|---|---|
| Adding a feature with multiple defensible shapes | **Ask** (use AskUserQuestion). Don't assume. |
| Bug fix with one obvious cause | Fix it, log it. |
| Refactor that doesn't change behavior | Just do it, log it. |
| Anything touching `ADAPTATION_MODE=aggressive` semantics | **Ask** — this is ethically loaded; the user calibrated it deliberately. |
| Anything that auto-sends | Refuse. See §2. |
| New external dependency | Ask if it's > 50MB or adds a runtime config burden. |
| GCP deploy changes that affect cost | Ask. |

## 9. The user's collaboration style (relevant snippets)

- Direct. Prefers concise, structured responses with concrete next steps.
- Wants final reports after substantial work, listing what's done + what they need to do.
- Will say "good" when satisfied. Silence ≠ approval — confirm before assuming.
- French/English bilingual; the CV/cover/email outputs are in French. The codebase + comments are English.
- Wants automation but values reviewing the output before it ships.

## 10. Useful one-liners

```powershell
# Force a discovery run regardless of 8h gate
.\.venv\Scripts\python -m jobs.pipeline discover --force --limit 5

# Tail what's queued for tailoring right now
.\.venv\Scripts\python -m jobs.pipeline status

# Re-run the full flow once
.\.venv\Scripts\python -m jobs.pipeline run-all --force-discover
```

```bash
# GCP one-off run (when you want to test the cloud deploy)
gcloud run jobs execute auto-pfe-job --region europe-west1 --project $PROJECT_ID
```

---

When you're done reading: open `PROJECT.md`.
