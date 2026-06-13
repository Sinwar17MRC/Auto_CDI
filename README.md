# auto-pfe

Automated Moroccan job discovery + per-JD LaTeX CV adaptation + human-in-the-loop apply tracker.

## How it works (two-stage flow)

```
                ┌──────────────────────────────────────────────┐
                │  STAGE 1 — discover  (cheap, on a cron)      │
                │                                              │
  Job boards ───┼──> scrape ──> LLM-extract JD ──> LLM-score   │
                │                                       │      │
                │                                       ▼      │
                │                                fit_score 1-5 │
                │                                       │      │
                │                              shortlist >= 3  │
                └──────────────────────────────────────┬───────┘
                                                       │
                                ┌──────────────────────┴────────────────────┐
                                │                                           │
                                ▼                                           ▼
                       Telegram card                              data/jobs.xlsx
                       Approve / Skip buttons                     set status=approved
                                │                                           │
                                └────────────┬──────────────────────────────┘
                                             │
                ┌────────────────────────────▼─────────────────────────────┐
                │  STAGE 2 — tailor  (expensive, only on approved jobs)    │
                │                                                          │
                │   for each approved -> Opus tailors CV + cover           │
                │                     -> latexmk compiles                  │
                │                     -> jobs/outbox/<date>_<co>_<role>/   │
                │                     -> status=ready                      │
                └──────────────────────────┬───────────────────────────────┘
                                           │
                                           ▼
                       You open outbox, click submit on the site,
                       mark status=submitted in Excel.
```

**You never auto-apply.** No bot clicks submit on LinkedIn/Indeed (ToS + ban risk). The bot does the 95% of grunt work; you do the 30-second submit and 2-second status edit.

## Minimum setup (3 things)

### 1. Supabase

- https://supabase.com → new free project.
- Settings → Database → Connection string → URI (`postgresql://...:6543/postgres` pooler form is fine).
- Paste into `.env` as `DATABASE_URL`.

### 2. OpenRouter

- https://openrouter.ai/keys → create key, paste into `.env` as `OPENROUTER_API_KEY`.

### 3. Install + init

```powershell
cd C:\Users\hj\OneDrive\Bureau\auto-pfe
copy .env.example .env
notepad .env           # fill the two required values

py -3 -m venv .venv    # only first time
.\.venv\Scripts\python -m pip install -e .

.\.venv\Scripts\python -m jobs.pipeline check
.\.venv\Scripts\python -m jobs.pipeline init      # creates Supabase tables
```

## Optional: Telegram bot (~2 min, makes shortlist approval one-tap)

1. Open Telegram → `@BotFather` → `/newbot` → name it. **Copy the token.**
2. Search for your new bot in Telegram → tap **Start** → send any message ("hi").
3. Run:
   ```powershell
   .\.venv\Scripts\python -m jobs.pipeline telegram-setup
   ```
   Paste the token when prompted. It auto-discovers your `chat_id` and writes both to `.env`.

That's it. The bot will now send you a card per shortlisted job with **✅ Approve** and **⏭ Skip** buttons.

## Optional: Email digest

In `.env`:

```
GMAIL_ADDRESS=imad37.bziz@gmail.com
GMAIL_APP_PASSWORD=xxxx xxxx xxxx xxxx
```

The app password is generated at https://myaccount.google.com/apppasswords (requires 2-step verification). 16 chars, paste with the spaces.

## Daily use

```powershell
# Manual (do everything once):
.\.venv\Scripts\python -m jobs.pipeline run-all

# Or staged:
.\.venv\Scripts\python -m jobs.pipeline discover           # Stage 1
# ... approve in Telegram OR mark status=approved in jobs.xlsx ...
.\.venv\Scripts\python -m jobs.pipeline from-excel         # if you used Excel
.\.venv\Scripts\python -m jobs.pipeline poll-telegram      # if you used Telegram
.\.venv\Scripts\python -m jobs.pipeline tailor             # Stage 2

# After you submit on the site, change status=submitted in jobs.xlsx, then:
.\.venv\Scripts\python -m jobs.pipeline from-excel
```

## Automation (Windows Task Scheduler — one line)

```powershell
schtasks /Create /SC HOURLY /TN "auto-pfe" `
  /TR "C:\Users\hj\OneDrive\Bureau\auto-pfe\.venv\Scripts\pythonw.exe -m jobs.pipeline run-all"
```

That runs `discover + poll-telegram + tailor` every hour. Discovery is cheap; tailoring only fires on approved jobs.

## CV adaptation mode

`.env`:
```
ADAPTATION_MODE=aggressive   # or stretch, or safe
```

| Mode | What the LLM may do |
|---|---|
| **safe** | Only reorder + rephrase what's already in your CV. |
| **stretch** | Above + claim transferable tech (pandas → polars, PyTorch → JAX). |
| **aggressive** *(default)* | Above + invent project bullets / add technologies to match the JD, framed against your real employers/dates. May claim familiarity with tools you haven't used. **Interview risk** — be ready to back any claim if asked. |

Adaptation never changes: your name, employers, dates, education, or contact info.

## Status values

| Status | Meaning |
|---|---|
| `discovered` | Just scraped, not yet reviewed by you |
| `approved` | You said yes — Stage 2 will tailor on next run |
| `ready` | CV + cover compiled, sitting in outbox, waiting for you to submit |
| `submitted` | You clicked submit on the real site |
| `interviewing` / `rejected` / `offer` | Outcomes |
| `passed` | You skipped this one |

## Sources

| Source | Mechanism | Status |
|---|---|---|
| `rekrute` | HTML scrape + LLM JD extraction | wired |
| `emploi_ma` | HTML scrape + LLM JD extraction | wired |
| `anapec` | HTML scrape + LLM JD extraction | wired |
| `jobspy` | `python-jobspy` library — LinkedIn + Indeed + Glassdoor in one shot | wired |

Add a source by dropping `jobs/sources/<name>.py` with a `discover(max_pages)` function returning `[(external_id, url)]`, or `discover_jobs()` returning `list[JobPosting]` directly. Register it in `jobs/sources/__init__.py`.

## Repo layout

```
auto-pfe/
├── shared/            # llm, http, db, notify, models, config
├── jobs/
│   ├── sources/       # rekrute, emploi_ma, anapec, jobspy_src
│   ├── extract.py     # generic JD -> JobPosting via LLM
│   ├── scoring.py     # 1..5 fit score per JD
│   ├── cv_registry.py # the 3 base CVs (AI, DataEng, Analytics)
│   ├── matcher.py     # JD -> best base CV
│   ├── adapter.py     # JD + base.tex -> tailored.tex (modes: safe/stretch/aggressive)
│   ├── compiler.py    # latexmk wrapper
│   ├── telegram_io.py # shortlist cards + callback polling
│   ├── excel_sync.py  # DB <-> jobs.xlsx
│   └── pipeline.py    # CLI orchestration
├── data/              # auto-generated: jobs.xlsx, digest.md, logs/
└── jobs/outbox/       # per-job ready-to-submit packets
```

## Troubleshooting

- **`latexmk: MISSING`** — `winget install MiKTeX.MiKTeX`, then open a fresh PowerShell.
- **Source returns 0 jobs** — anti-bot may have throttled you. `http.py` already does throttling + UA rotation; wait, or run with `--source jobspy` to bypass the HTML scrapers.
- **LaTeX compile fails** — open `jobs/outbox/<job>/cv.tex`, look for stray markdown or unbalanced braces. Re-running `tailor` regenerates from scratch (it's idempotent on approved status).
- **Telegram button does nothing** — buttons fire `callback_query` events; you need `poll-telegram` (or `run-all`) running on a schedule to process them. Each tap is queued by Telegram until polled.
- **`Model not found`** — set `LLM_MODEL_FAST` / `LLM_MODEL_QUALITY` in `.env` to whatever OpenRouter slugs you have credits on.
