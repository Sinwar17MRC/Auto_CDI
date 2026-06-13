# auto-pfe

Automated Moroccan job discovery + per-JD LaTeX CV adaptation + human-in-the-loop apply tracker.

## What it does

1. **Discovers** new job postings on Rekrute, Emploi.ma, and Anapec.
2. **Extracts** each JD with an LLM into a normalized record (company, role, contract, location, summary, deadline).
3. **Picks** the best base CV from your three (`new_CDI_AI`, `new_CDI_DataEng`, `new_CDI_Analytics`) using an LLM matcher with keyword-overlap fallback.
4. **Tailors** the LaTeX CV to the JD vocabulary (without inventing experience) and drafts a short cover letter, using Opus for quality.
5. **Compiles** both to PDF with `latexmk`.
6. **Drops** a ready-to-submit folder under `jobs/outbox/<date>_<company>_<role>/` with `cv.pdf`, `cover.pdf`, `form_data.json`, and `apply.md` (checklist + apply URL).
7. **Tracks** everything in Supabase Postgres and mirrors it to `data/jobs.xlsx` for hand-editing.
8. **Notifies** you (email + Telegram + local digest.md).

**You stay in the loop on submit.** No auto-clicking — auto-apply violates LinkedIn/Indeed ToS and produces worse applications. The bot does the 95% of grunt work; you do the 30 seconds of clicking.

## Minimum setup (3 steps)

### 1. Create a Supabase project

- Go to https://supabase.com, create a free project.
- Project Settings -> Database -> Connection string -> **URI** (the `postgresql://...:6543/postgres` pooler URL works).
- Paste it into `.env` as `DATABASE_URL`.

### 2. Drop in your OpenRouter key

- Get the key from https://openrouter.ai/keys.
- Paste into `.env` as `OPENROUTER_API_KEY`.

### 3. Configure & init

```powershell
# Copy the template and edit the two required values:
copy .env.example .env
notepad .env

# Create the venv (if you haven't yet) and install:
py -3 -m venv .venv
.\.venv\Scripts\python -m pip install -e .

# Verify env + latexmk + CV files:
.\.venv\Scripts\python -m jobs.pipeline check

# Create the Supabase tables:
.\.venv\Scripts\python -m jobs.pipeline init
```

That's it. No notifications are required to run — they're optional.

## Daily use

```powershell
# Full run: scrape -> extract -> match -> tailor -> compile -> outbox -> Excel
.\.venv\Scripts\python -m jobs.pipeline run

# Or scoped:
.\.venv\Scripts\python -m jobs.pipeline run --source rekrute --limit 3

# Review the outbox folders, submit manually, then in jobs.xlsx mark status=submitted:
.\.venv\Scripts\python -m jobs.pipeline from-excel
```

## Optional: notifications

Add to `.env`:

```
# Gmail SMTP (one-time app password):
GMAIL_ADDRESS=imad37.bziz@gmail.com
GMAIL_APP_PASSWORD=xxxx xxxx xxxx xxxx    # https://myaccount.google.com/apppasswords

# Telegram bot (DM @BotFather, then visit https://api.telegram.org/bot<TOKEN>/getUpdates):
TELEGRAM_BOT_TOKEN=...
TELEGRAM_CHAT_ID=...
```

Each channel is independent — the pipeline writes `data/digest.md` regardless.

## Scheduled run (optional, Windows Task Scheduler)

```powershell
schtasks /Create /SC HOURLY /MO 6 /TN "auto-pfe-jobs" `
  /TR "C:\Users\hj\OneDrive\Bureau\auto-pfe\.venv\Scripts\pythonw.exe -m jobs.pipeline run" `
  /SD 01/01/2026 /ST 08:00
```

## Repo layout

```
auto-pfe/
├── shared/            # llm, http, db, notify, models, config
├── jobs/
│   ├── sources/       # rekrute, emploi_ma, anapec
│   ├── extract.py     # generic JD -> JobPosting via LLM
│   ├── cv_registry.py # the 3 base CVs
│   ├── matcher.py     # JD -> best base CV
│   ├── adapter.py     # JD + base.tex -> tailored.tex + cover.tex
│   ├── compiler.py    # latexmk wrapper
│   ├── excel_sync.py  # DB <-> jobs.xlsx
│   └── pipeline.py    # CLI orchestration
├── data/              # auto-generated: jobs.xlsx, digest.md, logs/
└── jobs/outbox/       # per-job ready-to-submit packets
```

## Editing the Excel tracker

`data/jobs.xlsx` is **derived from Supabase**. Edits to the `status` and `notes` columns flow back when you run `from-excel`. All other columns are overwritten on the next `sync-excel`/`run`.

Status values: `discovered`, `ready`, `submitted`, `interviewing`, `rejected`, `offer`, `passed`.

## Troubleshooting

- **`latexmk: MISSING`** — install MiKTeX: `winget install MiKTeX.MiKTeX`. Open a fresh PowerShell so the new PATH is picked up.
- **Source returns 0 jobs** — the site may have rate-limited you, or changed markup. Inspect `data/logs/`. The HTTP client has rotating UAs and throttling, but you may need to wait or adjust `_MIN_GAP` in `shared/http.py`.
- **LaTeX compile fails on a tailored CV** — open `jobs/outbox/<job>/cv.tex` and look for unbalanced braces or stray markdown. The error log is `cv_error.txt` next to it. Re-running `pipeline run` regenerates from scratch.
- **OpenRouter model not found** — set `LLM_MODEL_FAST` / `LLM_MODEL_QUALITY` in `.env` to whatever you have credits on. Defaults: `anthropic/claude-sonnet-4` and `anthropic/claude-opus-4`.

## Known limits (deliberate)

- **LinkedIn & Indeed** are not in the source list yet — both are aggressive about anti-bot. LinkedIn discovery is best done via a saved-search RSS feed; add a source module under `jobs/sources/` when you have one.
- **Foreign opportunities** out of scope.
- **No auto-submit.** This is a feature, not a limitation.
