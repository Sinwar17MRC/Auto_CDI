# auto-pfe

Automated Moroccan job discovery + per-JD LaTeX CV adaptation + per-job Gmail draft + tracker. Human-in-the-loop on every step that matters; bot does the rest.

## Flow

```
   discover  (cron, Gemini Flash)         Stage 1 — cheap
   ───────────────────────────────────────────────────────
   scrape Rekrute, Emploi.ma, Anapec, LinkedIn/Indeed/Glassdoor (jobspy)
        → LLM extract JD into normalized record
        → LLM score fit 1..5 against your profile
        → upsert into Supabase
        → if score >= MIN_FIT_SCORE: Telegram card with ✅/⏭ buttons

                              ↓  (you tap ✅ or set status=approved in Excel)

   tailor   (parallel, Sonnet)            Stage 2 — focused
   ───────────────────────────────────────────────────────
   ThreadPool of TAILOR_PARALLELISM workers, for each approved:
        → matcher picks best base CV (ai / data_eng / analytics)
        → Sonnet rewrites .tex (aggressive mode = may add skills/bullets)
        → Sonnet drafts cover letter
        → latexmk compiles both
        → outbox/<date>_<company>_<role>/{cv,cover}.pdf
        → status = ready

                              ↓

   send-confirmations  (instant on next tick)
   ───────────────────────────────────────────────────────
   For each ready job: bot sends cv.pdf + cover.pdf as Telegram docs
                       + message with [✅ Confirm & draft email] [🔄 Re-tailor] [❌ Cancel]
   status = awaiting_confirmation

                              ↓  (you tap ✅ Confirm in Telegram)

   poll-telegram handles the tap:
        → Sonnet drafts a personalized email body + extracts recruiter email from JD
        → Gmail API creates a draft in your Gmail Drafts folder with both PDFs attached
        → status = email_drafted
        → bot replies: "Draft created. Open Gmail, review, send. Then tap 📨 Sent."

                              ↓  (you send in Gmail, tap 📨 Sent)

   status = submitted, applied_at = NOW
```

Tracker: `data/jobs.xlsx` + `python -m jobs.pipeline status` + Telegram `/status` command.

## Minimum local setup

### 1. Supabase (free)
- New project at supabase.com → Settings → Database → Connection string (URI)
- Paste into `.env` as `DATABASE_URL`

### 2. OpenRouter (your credits)
- https://openrouter.ai/keys → paste into `.env` as `OPENROUTER_API_KEY`

### 3. Install + init
```powershell
cd C:\Users\hj\OneDrive\Bureau\auto-pfe
copy .env.example .env
notepad .env

py -3 -m venv .venv
.\.venv\Scripts\python -m pip install -e .
# Force-upgrade numpy (python-jobspy pins an old version with no py3.14 wheels)
.\.venv\Scripts\python -m pip install --upgrade "numpy>=2.1"

.\.venv\Scripts\python -m jobs.pipeline check
.\.venv\Scripts\python -m jobs.pipeline init
```

## Telegram bot (~3 min — enables one-tap approve)

1. Open Telegram → `@BotFather` → `/newbot` → name it. **Copy the token.**
2. Search for your new bot → tap **Start** → send any message ("hi").
3. `.\.venv\Scripts\python -m jobs.pipeline telegram-setup` — paste token. Chat_id auto-discovered and written to `.env`.

## Gmail OAuth (for drafts) — ~5 min

1. **Google Cloud Console** → new project (or reuse the one you'll use for GCP deploy).
2. **APIs & Services → Library** → enable **Gmail API**.
3. **OAuth consent screen** → External → fill the form. Add yourself as a Test User.
4. **APIs & Services → Credentials → Create credentials → OAuth client ID** → Application type: **Desktop app** → name it. Copy the Client ID and Client Secret.
5. Paste into `.env`:
   ```
   GMAIL_OAUTH_CLIENT_ID=...apps.googleusercontent.com
   GMAIL_OAUTH_CLIENT_SECRET=...
   ```
6. `.\.venv\Scripts\python -m jobs.pipeline gmail-setup` → browser opens → consent → token stored in Supabase (so cloud workers can use it too).

## Local daily use

```powershell
.\.venv\Scripts\python -m jobs.pipeline run-all      # discover (if due) + poll + tailor + send-confirmations + poll
.\.venv\Scripts\python -m jobs.pipeline status       # current tracker
.\.venv\Scripts\python -m jobs.pipeline sync-excel   # refresh jobs.xlsx
```

Or stage-by-stage:
```powershell
.\.venv\Scripts\python -m jobs.pipeline discover --force
.\.venv\Scripts\python -m jobs.pipeline tailor
.\.venv\Scripts\python -m jobs.pipeline send-confirmations
.\.venv\Scripts\python -m jobs.pipeline poll-telegram
```

## Cloud deploy (GCP, 24/7) — one script

You need: `gcloud` CLI installed and authenticated (`gcloud auth login`), a GCP project with billing/credits enabled.

```bash
# In a Git Bash / WSL shell (the deploy script is bash):
cd /c/Users/hj/OneDrive/Bureau/auto-pfe
chmod +x gcp/deploy.sh

# Required env (drop in a tmp script you delete after):
export PROJECT_ID=your-gcp-project-id
export OPENROUTER_API_KEY=sk-or-v1-...
export DATABASE_URL='postgresql://postgres.xxx:PASSWORD@aws-0-eu-central-1.pooler.supabase.com:6543/postgres'
export TELEGRAM_BOT_TOKEN=...
export TELEGRAM_CHAT_ID=...
export GMAIL_ADDRESS=imad37.bziz@gmail.com
export GMAIL_OAUTH_CLIENT_ID=...
export GMAIL_OAUTH_CLIENT_SECRET=...
export CV_BASE_DIR_LOCAL=/c/Users/hj/OneDrive/Bureau/cvbz   # for staging CVs into image

# Run:
./gcp/deploy.sh
```

What the script does:
1. Enables Artifact Registry repo (if missing).
2. **Stages your local cvbz/*.tex into `./cvs/`** — Dockerfile bakes them into the image.
3. Builds + pushes the image via **Cloud Build** (no local Docker needed).
4. Creates/updates a **Cloud Run Job** with your env as variables.
5. Creates a **Cloud Scheduler** entry that invokes the job every 30 min (Africa/Casablanca TZ).

Cloud Run Job uses Supabase for **all** state (Telegram offset, last discover time, Gmail OAuth token). The cloud and local installs share the same database, so nothing diverges.

**8-hour cadence:** Scheduler hits the job every 30 min for Telegram poll responsiveness, but `discover` internally checks `state.last_discover_at` and only scrapes if `>= DISCOVER_INTERVAL_HOURS` (default 8) have passed. So you get fresh job scraping every 8h and ≤30-min latency on button taps.

After deploy:
```bash
# Test it:
gcloud run jobs execute auto-pfe-job --region europe-west1 --project $PROJECT_ID

# Tail logs:
gcloud beta run jobs logs tail auto-pfe-job --region europe-west1 --project $PROJECT_ID
```

To bump CVs / code: edit, re-run `./gcp/deploy.sh`. Same idempotent path.

## Models

| Task | Default model | Env var |
|---|---|---|
| JD extraction / fit scoring / CV matching | `google/gemini-2.5-flash` | `DISCOVER_MODEL` |
| CV tailoring / cover letter | `anthropic/claude-sonnet-4` | `TAILOR_MODEL` |
| Email body | `anthropic/claude-sonnet-4` | `EMAIL_MODEL` |

## Status values

| Status | Meaning |
|---|---|
| `discovered` | Just scraped |
| `approved` | You said yes — Stage 2 will tailor on next run |
| `ready` | CV + cover compiled, waiting to be sent for confirmation |
| `awaiting_confirmation` | Sent to Telegram; you haven't tapped yet |
| `email_drafted` | Gmail draft exists; you need to send it |
| `submitted` | You sent it |
| `interviewing` / `rejected` / `offer` | Outcomes |
| `passed` | Skipped |

## Repo layout

```
auto-pfe/
├── shared/                # llm, http, db, notify, models, config
├── jobs/
│   ├── sources/           # rekrute, emploi_ma, anapec, jobspy_src
│   ├── extract.py         # JD -> JobPosting via LLM
│   ├── scoring.py         # 1..5 fit score
│   ├── matcher.py         # JD -> base CV pick
│   ├── adapter.py         # CV + cover tailoring (safe/stretch/aggressive)
│   ├── compiler.py        # latexmk wrapper
│   ├── email_drafter.py   # email body + recruiter-email extraction
│   ├── gmail_draft.py     # Gmail API draft creation (OAuth)
│   ├── telegram_io.py     # cards, callbacks, /status
│   ├── status.py          # tracker view
│   ├── excel_sync.py      # DB <-> jobs.xlsx
│   ├── cv_registry.py     # ai / data_eng / analytics base CVs
│   └── pipeline.py        # CLI orchestration
├── gcp/deploy.sh          # one-shot GCP deploy
├── Dockerfile             # python:3.12 + texlive
├── data/                  # auto-generated
└── jobs/outbox/           # per-job application packets
```

## Troubleshooting

- **numpy segfault on Windows** — `python-jobspy` pins NumPy 1.26.3 (no py3.14 wheels). Fix: `pip install --upgrade "numpy>=2.1"`.
- **latexmk: MISSING** — `winget install MiKTeX.MiKTeX`, then fresh PowerShell.
- **Gmail draft fails** — run `gmail-setup` again; check OAuth consent screen has your email as a Test User.
- **Source returns 0 jobs** — anti-bot throttling. Wait, or run with `--source jobspy` only.
- **Cloud Run Job times out** — bump `--task-timeout` in `gcp/deploy.sh`; default is 30m which fits 20 jobs.
