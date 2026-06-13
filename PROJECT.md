# PROJECT.md — auto-pfe Reference

The full technical reference for `auto-pfe`. If `AGENTS.md` is the briefing, this is the manual. Skim section 1 for orientation; come back to the rest as needed.

---

## 1. Mission and Scope

### 1.1 Goal

Remove ~95% of the grunt work in a Moroccan post-graduation job hunt — discovery, JD normalization, CV tailoring, cover-letter drafting, email composition — without ever putting the user's name in front of a recruiter without his explicit consent at every meaningful decision point.

### 1.2 User

BZIZ Imad, finishing his engineering cursus at École Mohammadia des Ingénieurs (EMI), Rabat, in June 2026. Profile: Python / ML / data engineering / AI generative. Looking primarily for CDI roles in Morocco.

### 1.3 What's in scope

- Discovery of job postings on Rekrute, Emploi.ma, Anapec, and (via `python-jobspy`) LinkedIn / Indeed / Glassdoor.
- LLM-based extraction of `(company, role, location, contract, summary, deadline, recruiter email)` from raw HTML.
- LLM-based fit scoring (1–5) against Imad's profile.
- Tailoring of base LaTeX CVs (AI / Data Eng / Analytics) per JD, compiled to PDF.
- Drafting of cover letter (LaTeX) and email body (plain text) per JD.
- Gmail draft creation with both PDFs attached, ready for human review.
- Tracking of every application's lifecycle in Supabase, mirrored to Excel.
- Telegram + Excel surfaces for human decisions at three points: shortlist approve, tailored-CV confirm, sent-mark.

### 1.4 What's out of scope (deliberately, do not add without user approval)

- **Auto-submitting** any application on any platform. Ever. Hard rule.
- **Auto-sending** the drafted email. The draft lands in Gmail; the user clicks Send.
- Tracking of schools / academic opportunities (was descoped on 2026-06-13).
- Foreign job markets (France, Canada, etc.).
- Web UI or mobile app — Telegram + Excel are the entire user surface.
- Multi-user support. This is a single-user system.

### 1.5 Non-negotiable guardrails

1. **No auto-submit / auto-send.** See §1.4. Any PR that adds it must be rejected.
2. **No fabrication of biographical facts.** CV/cover/email may not change name, email, phone, employer names, employment dates, education, or contact info. Aggressive adaptation mode (default) may add skills, project bullets, and reframings — but only against real employers/periods.
3. **No commits of secrets.** `.env` is gitignored. New secrets go to `.env.example` as documented placeholders.
4. **No silent state-machine shortcuts.** Status transitions follow the documented lifecycle exactly. No "skip to submitted" backdoors.
5. **No model swaps that change cost class without user approval.** Switching Gemini Flash → Opus 4 is a 50× cost change. Ask first.

---

## 2. Architecture

### 2.1 Topology

Two environments share one Supabase database:

```
┌───────────────────┐                        ┌────────────────────┐
│  Local (Windows)  │                        │   GCP Cloud Run    │
│  Python 3.14 venv │                        │   Job, scheduled   │
│  MiKTeX           │                        │   every 30 min     │
│  jobs.xlsx        │                        │   (8h discover     │
│                   │                        │    gate internal)  │
└──────┬────────────┘                        └─────────┬──────────┘
       │                                               │
       └─────────────────┬─────────────────────────────┘
                         ▼
                ┌────────────────────┐
                │ Supabase Postgres  │
                │  jobs              │
                │  applications      │
                │  state (kv)        │
                │  raw_snapshots     │
                └────────────────────┘
                         ▲
                         │ (telegram bot, gmail api)
                         ▼
                ┌────────────────────┐
                │ User's phone /     │
                │ Gmail / Excel      │
                └────────────────────┘
```

The local install and the cloud job run identical code paths. They synchronize via Supabase. The user can run either, both, or neither at any moment — no state lives only in one place.

### 2.2 The 6-stage lifecycle

```
┌────────────────────────┐
│ 1. discover            │  cron, Gemini Flash, cheap
│   scrape → extract     │  ~$0.002 per job
│   → score → upsert     │
│   → Telegram shortlist │
│   status = discovered  │
└──────────┬─────────────┘
           ▼
┌────────────────────────┐
│ 2. approve  (USER)     │  Telegram ✅ tap, or Excel edit
│   status = approved    │
└──────────┬─────────────┘
           ▼
┌────────────────────────┐
│ 3. tailor              │  cron, Sonnet, parallel
│   match base CV        │  ~$0.04 per job
│   rewrite .tex         │
│   draft cover .tex     │
│   latexmk → PDFs       │
│   outbox/<job>/        │
│   status = ready       │
└──────────┬─────────────┘
           ▼
┌────────────────────────┐
│ 4. send-confirmations  │  cron, free
│   bot sends PDFs +     │
│   [Confirm][Retry][X]  │
│   status = awaiting_   │
│           confirmation │
└──────────┬─────────────┘
           ▼
┌────────────────────────┐
│ 5. confirm  (USER tap) │  → triggers inline:
│                        │     - Sonnet drafts email body
│                        │     - extracts recruiter email
│                        │     - Gmail API creates draft
│                        │       with PDFs attached
│   status = email_      │
│           drafted      │
└──────────┬─────────────┘
           ▼
┌────────────────────────┐
│ 6. send  (USER)        │  Opens Gmail Drafts, sends.
│   status = submitted   │  Taps 📨 Sent in Telegram.
│   applied_at = NOW     │
└────────────────────────┘
           │
           ▼  later, manually
   interviewing / rejected / offer
```

Side branches: `tail:retry` resets `ready → approved` (re-tailor on next cron). `tail:cancel` and `mail:discard` set status to `passed`. `app:skip` on the shortlist sets `discovered → passed`.

### 2.3 Why 2 cron stages + 1 cadence gate

Cloud Scheduler fires the job every 30 min for Telegram poll responsiveness (button taps process within ≤30 min). But scraping job boards every 30 min is wasteful and likely to get rate-limited. So `discover` checks `state.last_discover_at` and skips itself if `< DISCOVER_INTERVAL_HOURS` (default 8) have passed. This gives 8h scraping cadence + 30-min button responsiveness from a single scheduled invocation. Override with `--force`.

---

## 3. File-by-File Map

### 3.1 `shared/` — reusable spine

| File | Purpose |
|---|---|
| `config.py` | All env vars surface here. `Settings` class. Properties raise on missing required vars (lazy — import is safe without `.env`). |
| `models.py` | Pydantic models: `JobPosting`, `Application`, `ApplicationStatus` enum, `CVProfile`. |
| `db.py` | Postgres connection + every read/write helper. Single transaction per call. All helpers idempotent on conflict. |
| `schema.sql` | `CREATE TABLE` + idempotent `ALTER … ADD COLUMN IF NOT EXISTS`. Run via `init_db()`. |
| `llm.py` | OpenRouter client (uses `openai` SDK pointed at `https://openrouter.ai/api/v1`). `chat(...)` and `chat_json(...)`. Routes by `task=` arg: `TASK_DISCOVER` / `TASK_TAILOR` / `TASK_EMAIL`. |
| `http.py` | `httpx.Client` with rotating User-Agents, per-host throttling, tenacity retries. Used by HTML scrapers. |
| `notify.py` | Multi-channel fan-out: email (SMTP fallback), Telegram, always-on `data/digest.md`. |

### 3.2 `jobs/` — pipeline logic

| File | Purpose |
|---|---|
| `pipeline.py` | The CLI. Every user-facing command is a `@cli.command()` here. |
| `sources/rekrute.py` | HTML scrape of Rekrute listing pages; regex matches detail URLs. Returns `(external_id, url)` pairs. |
| `sources/emploi_ma.py` | Same shape, for Emploi.ma. |
| `sources/anapec.py` | Same shape, for Anapec. Liferay-based site, heuristic URL match. |
| `sources/jobspy_src.py` | Wrapper around `python-jobspy` library. Returns full `JobPosting` objects directly via `discover_jobs()` (bypasses generic LLM extractor). Pulls LinkedIn + Indeed + Glassdoor. |
| `sources/__init__.py` | Registers `ALL_SOURCES = {...}`. |
| `extract.py` | Generic detail-page → `JobPosting` extractor. Fetches URL, BS4-cleans to text, sends to Gemini Flash with strict JSON schema. Used by all HTML scrapers. |
| `scoring.py` | Fit score 1..5 + 1-sentence reason. Gemini Flash. |
| `matcher.py` | LLM picks best base CV (ai / data_eng / analytics) for a job. Keyword-overlap fallback. |
| `cv_registry.py` | The 3 base CVs registered. Filenames + role labels + keyword lists. |
| `adapter.py` | Tailor CV `.tex` and cover letter `.tex` via Sonnet. Three modes (safe/stretch/aggressive) via `_PROMPT_BY_MODE`. |
| `compiler.py` | `latexmk -pdf` wrapper. Checks tool presence, runs, cleans aux. |
| `email_drafter.py` | Sonnet drafts email subject + body + extracts recruiter email from JD. |
| `gmail_draft.py` | OAuth flow (bootstrap once, token cached in Supabase `state` table). `create_draft(...)` uses Gmail API. |
| `telegram_io.py` | Three callback namespaces (`app:`, `tail:`, `mail:`), text command handler (`/status`), poll loop. Confirmation card sends PDFs via `sendDocument`. |
| `status.py` | Tracker text rendering (used by CLI and Telegram /status). |
| `excel_sync.py` | Bidirectional: `export()` writes `data/jobs.xlsx` from DB; `reverse_sync()` reads `status` + `notes` edits back. |

### 3.3 Top level

| File | Purpose |
|---|---|
| `pyproject.toml` | Deps + entry point. Pins `numpy>=2.1` to override jobspy's broken pin. |
| `.env.example` | Every env var documented with sensible defaults. Copy to `.env`. |
| `Dockerfile` | python:3.12-slim + texlive-lang-french + latexmk + our code. ~700MB image, fine for Cloud Run Jobs. |
| `.dockerignore` | Excludes venv / outbox / data / git. Does **not** exclude `cvs/` (the deploy script stages CVs there). |
| `gcp/deploy.sh` | Idempotent: Artifact Registry → Cloud Build → Cloud Run Job → Cloud Scheduler. Stages local cvbz `.tex` files into `./cvs/` for the build context. |
| `README.md` | The user-facing how-to. Setup + daily use + cloud deploy. |
| `AGENTS.md` | First-read briefing for incoming agents. |
| `WORKLOG.md` | Chronological agent log + entry template. |
| `PROJECT.md` | This file. |

---

## 4. Configuration

### 4.1 Required env

| Var | Source | Notes |
|---|---|---|
| `OPENROUTER_API_KEY` | https://openrouter.ai/keys | User has credits there. |
| `DATABASE_URL` | Supabase → Settings → Database → Connection string (URI) | Use pooler URL (port 6543 or 5432). |

### 4.2 Optional but recommended

| Var | Source | Notes |
|---|---|---|
| `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` | `pipeline telegram-setup` after BotFather | Without these, the bot surface is dead but the pipeline still runs. |
| `GMAIL_OAUTH_CLIENT_ID`, `GMAIL_OAUTH_CLIENT_SECRET` | GCP Console → OAuth client ID (Desktop app) | Required for Gmail draft creation. Run `pipeline gmail-setup` once to obtain the OAuth token, stored in Supabase state. |
| `GMAIL_ADDRESS` | user's gmail | Used as `From:` in drafts and as fallback `To:` if no recruiter email found. |

### 4.3 Behavior knobs (all optional, sensible defaults)

| Var | Default | Effect |
|---|---|---|
| `DISCOVER_MODEL` | `google/gemini-2.5-flash` | Used for JD extract, fit score, CV match. |
| `TAILOR_MODEL` | `anthropic/claude-sonnet-4` | Used for CV tailoring, cover letter. |
| `EMAIL_MODEL` | `anthropic/claude-sonnet-4` | Used for per-job email body. |
| `ADAPTATION_MODE` | `aggressive` | `safe` / `stretch` / `aggressive`. See §5.2. |
| `MIN_FIT_SCORE` | `3` | Jobs below this score are not Telegram-pushed (but are still DB-stored). |
| `TAILOR_PARALLELISM` | `4` | ThreadPool workers for the tailor stage. |
| `DISCOVER_INTERVAL_HOURS` | `8` | Internal cadence gate. |
| `MAX_JOBS_PER_RUN` | `20` | Per `discover` invocation cap, so a cron tick can't blow up. |
| `CV_BASE_DIR` | `~/OneDrive/Bureau/cvbz` (local), `/app/cvs` (cloud) | Folder containing the 3 base `.tex` files. |

### 4.4 Loaded at import time?

No. `shared/config.py` exposes properties that raise lazily when accessed. Importing the module is always safe (used by `pipeline check` to report what's missing).

---

## 5. Behaviors That Need Explanation

### 5.1 Why LLM extraction instead of CSS selectors

Discovery scrapers only extract **URLs** from listing pages. The detail page is then fed (as cleaned text) to Gemini Flash with a strict JSON schema. Sites can change their markup without breaking the pipeline — only URL patterns matter, and those are stable. Cost: ~$0.002 per job for extraction.

### 5.2 ADAPTATION_MODE — what aggressive means

The user explicitly chose `aggressive` after being shown the tradeoff. Concretely:

- **`safe`** — reorder + rephrase only what's in the source CV. ATS keywords come from the JD but mapped to existing experience.
- **`stretch`** — adds transferable tech in the same family (pandas → polars, PyTorch → JAX, Airflow → Prefect). No invented projects.
- **`aggressive`** (default) — may add skills/technologies not in the source CV, may add or rewrite project bullets under **existing** employers/dates, may extend impact numbers within plausibility. **Never** invents an employer, period, school, or contact detail. This is an explicit user choice — do not gate it back to `stretch` without asking.

The cover letter and email body inherit the same spirit but tone is fixed: short, direct, no filler.

### 5.3 Why three Telegram callback namespaces

- `app:approve|skip:<job_id>` — shortlist decisions (Stage 2 entry).
- `tail:confirm|retry|cancel:<job_id>` — tailored-CV review (Stage 5 entry).
- `mail:sent|discard:<job_id>` — post-send marking (Stage 6 entry).

Separating namespaces prevents accidental double-tap or stale callbacks from corrupting state. The poll loop dispatches by namespace and never processes the same `update_id` twice (offset stored in `state.telegram_offset`).

### 5.4 Gmail OAuth token: why Supabase, not a file

For local + cloud parity. The token (with refresh capability) is JSON, stored in `state` row `key='gmail_oauth_token'`. Cloud Run Jobs are ephemeral; the token outlives them. Local installs read/write the same row. The user runs `gmail-setup` once locally — cloud picks up the token on the next tick.

### 5.5 Excel as a manual override

`data/jobs.xlsx` is generated from the DB. The user can edit the `status` and `notes` columns manually and run `pipeline from-excel` to push the edits back. All other columns are overwritten on the next `sync-excel`. This is the escape hatch when the Telegram flow gets stuck or the user wants to bulk-act.

### 5.6 The 89.8 KB number

Reference: a clean compile of `new_CDI_AI.tex` produces an ~90 KB PDF. If a tailored CV PDF lands much above 150 KB or below 50 KB, something went wrong (probably page overflow or LaTeX swallowed content). Use as a sanity check.

---

## 6. Database Schema

### 6.1 `jobs`
Stores raw discovered postings.

| Column | Type | Notes |
|---|---|---|
| `id` | BIGSERIAL PK | |
| `source` | TEXT | e.g. `rekrute`, `jobspy/linkedin` |
| `external_id` | TEXT | unique with `source` |
| `url` | TEXT | listing URL |
| `company`, `role`, `location`, `contract_type`, `seniority`, `salary`, `language` | TEXT | from LLM extraction |
| `jd_text`, `jd_summary` | TEXT | full text + 2-sentence summary |
| `apply_url` | TEXT | if different from `url` |
| `closes_at` | DATE | if parsed |
| `fit_score` | SMALLINT | 1..5, 0 = unscored |
| `fit_reason` | TEXT | LLM rationale |
| `shortlist_msg_id` | BIGINT | Telegram message_id of the shortlist card |
| `discovered_at` | TIMESTAMPTZ | |

### 6.2 `applications`
One per job; tracks lifecycle.

| Column | Type | Notes |
|---|---|---|
| `id` | BIGSERIAL PK | |
| `job_id` | BIGINT FK→jobs, UNIQUE | |
| `base_cv` | TEXT | `ai`/`data_eng`/`analytics` |
| `tailored_cv_path`, `cover_letter_path`, `outbox_dir` | TEXT | local/cloud filesystem paths |
| `status` | TEXT | the lifecycle enum (see §2.2) |
| `confirmation_msg_id` | BIGINT | Telegram message_id of the confirm card |
| `recruiter_email` | TEXT | extracted from JD if found |
| `email_subject`, `email_body` | TEXT | persisted draft (in case Gmail API call fails or for reference) |
| `gmail_draft_id` | TEXT | returned from Gmail API |
| `applied_at`, `follow_up_at`, `response_at` | TIMESTAMPTZ/DATE | |
| `notes` | TEXT | user-editable via Excel |

### 6.3 `state`
KV store for cross-run state.

| Key | Value |
|---|---|
| `telegram_offset` | last processed Telegram update_id |
| `last_discover_at` | ISO timestamp of last full discover |
| `gmail_oauth_token` | JSON token for Gmail API |

### 6.4 `raw_snapshots`
Historical HTML/JSON archive for debugging scraper regressions. Currently written by `db.save_raw_snapshot()` but only called opportunistically. Free to prune rows older than 30 days.

---

## 7. Deployment

### 7.1 Local

Python 3.14 venv. `latexmk` 4.88. MiKTeX install on first compile auto-pulls missing packages. The user keeps CVs at `C:\Users\hj\OneDrive\Bureau\cvbz`. `python -m jobs.pipeline run-all` is the daily entrypoint; can be wired to Windows Task Scheduler.

### 7.2 GCP Cloud Run Job

- Region: `europe-west1` (default, supports Jobs + Scheduler, close to MA).
- Image: `python:3.12-slim` + `texlive-{latex-recommended,fonts-recommended,lang-french,latex-extra}` + `latexmk`. ~700 MB.
- Job config: 1 vCPU, 1 GiB RAM, 30 min task timeout, max-retries 1.
- Scheduler: cron `*/30 * * * *`, time zone Africa/Casablanca, OAuth-authed via dedicated service account `auto-pfe-scheduler@…` with role `roles/run.invoker`.
- All env vars (OpenRouter key, Supabase URL, Telegram tokens, Gmail OAuth creds) passed via `--set-env-vars` at deploy time.
- CVs baked into image at build time (deploy script stages `cvbz/*.tex` into `./cvs/`).

Deploy: `./gcp/deploy.sh` after setting `PROJECT_ID` + secrets in the shell. Script is idempotent — re-running updates instead of duplicating.

### 7.3 What's deliberately not in the cloud

- The Excel file (`data/jobs.xlsx`) — only meaningful when the user opens it on Windows.
- Outbox folders — ephemeral in the cloud (regenerable, not user-facing).
- Telegram webhook server — we use long-polling from the scheduled job for simplicity.

---

## 8. Known Gotchas

| Symptom | Cause | Fix |
|---|---|---|
| `Segmentation fault` on `import jobspy` | python-jobspy pinned `NUMPY==1.26.3` which has no Python 3.14 wheel; pip pulled MinGW build | `pip install --upgrade "numpy>=2.1"` |
| `jobs.pipeline check` says env missing but `.env` exists | Run from project root, not from a subdirectory | `cd auto-pfe` first |
| Telegram buttons do nothing | Poll loop not running | Cron `run-all` includes a poll; or run `poll-telegram` manually |
| LaTeX compile fails on tailored CV | LLM emitted stray markdown or unbalanced braces | Open `outbox/<job>/cv_error.txt` for log tail; rerun `tailor` to regenerate |
| OpenRouter "model not found" | Model slug renamed | Override `DISCOVER_MODEL`/`TAILOR_MODEL` in `.env` with the current slug |
| Gmail draft creation fails | Token expired, scopes changed, or test-user list changed in GCP console | Re-run `gmail-setup` |
| `discover` keeps saying "skipped — next run in …" | 8h cadence gate active | `--force` to override, or wait |

---

## 9. Extension Points (low-risk additions)

These are pre-thought-through hooks. Adding any of them only touches one or two files.

- **New job source** — drop `jobs/sources/<name>.py` with either `discover(max_pages: int) -> list[tuple[str,str]]` or `discover_jobs() -> list[JobPosting]`. Register in `__init__.py`. The pipeline auto-discovers it.
- **New Telegram command** — extend `telegram_io._handle_text_command()`. Trigger words match against `text.strip().lower()`.
- **New tailor mode** — add an entry to `_PROMPT_BY_MODE` in `adapter.py`. Document in `.env.example`.
- **Per-source fit weighting** — wrap `scoring.score_job` with a multiplier table (jobspy/linkedin × 1.1, anapec × 0.9 etc.) if some sources turn out lower-signal.
- **Follow-up reminders** — already half-built: `applications.follow_up_at` exists. Add a query in `status.py` for "submitted > 14d ago with no response" and surface via Telegram.

## 10. Extension Points (require care)

- **Allowing email auto-send** — forbidden; see §1.5.
- **Multi-user** — would require rethinking the `state` table and the `chat_id` env var. Not on the roadmap.
- **Removing `aggressive` mode** — user explicitly opted in. Don't change the default without asking.
- **Switching scoring to a non-LLM model** — possible but loses generalization across languages. Default stays LLM.
- **Adding webhooks instead of polling for Telegram** — requires a Cloud Run *Service* (always-on) instead of *Job*. Increases idle cost. Polling within the scheduled Job is the deliberate choice.

---

## 11. Verification Checklist (run before claiming done)

```powershell
# Imports clean
.\.venv\Scripts\python -c "from jobs import pipeline, telegram_io, scoring, adapter, matcher, compiler, extract, email_drafter, gmail_draft, status; from jobs.sources import ALL_SOURCES; print('OK:', list(ALL_SOURCES.keys()))"

# Env + tools
.\.venv\Scripts\python -m jobs.pipeline check

# LaTeX round-trip
.\.venv\Scripts\python -m jobs.pipeline compile-test --label ai

# Optional, if you touched scrapers / extractors / models:
.\.venv\Scripts\python -m jobs.pipeline discover --source rekrute --limit 1 --force
```

If all four pass, the change is verified. Then commit, then log in `WORKLOG.md`.

---

For onboarding instructions, see `AGENTS.md`. For history and the entry template you must use, see `WORKLOG.md`.
