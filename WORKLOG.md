# WORKLOG.md

Chronological record of every agent's work on this project. **Append-only.** Newest entries at the top.

---

## Entry template

Copy this block when starting a new piece of work. Fill in as you go.

```markdown
## YYYY-MM-DD — <short title in imperative mood>

**Agent:** <model + role, e.g. "Claude Sonnet 4.6 / claude-code">
**Session shape:** <one line: feature / bugfix / refactor / docs / deploy / investigation>
**Status:** in-progress | done | abandoned (with reason)
**Spawned by:** <user prompt summary, OR "follow-up to YYYY-MM-DD entry">

### Scope
What this entry covers. 2-3 sentences. State explicit non-goals if there's risk of confusion with adjacent work.

### Decisions made
Bullets. Each one ends with a brief "because …". Skip if no decisions.
- Chose X over Y because <reason>.

### Files touched
- `path/to/file.py` — what changed
- `path/to/other.md` — what changed

### New deps / env vars
- `PACKAGE_NAME` — why
- `NEW_ENV_VAR` — default value, where documented

### Verification
What you ran to confirm it works. Paste exit codes or one-line outcomes. If you couldn't verify (needed user creds, network, GCP access), say so explicitly.
- `pipeline check` → all green
- imports clean
- one real discover run on rekrute → 3 jobs scored, 1 shortlisted

### Follow-ups for the next agent
- <thing you noticed but didn't fix>
- <known limitation worth flagging>

### Commit
- `<short_sha>` <commit message>
```

### Rules

1. **Append, don't edit other agents' entries.** Correcting your own in-progress entry is fine until you flip status to `done`.
2. **Don't skip the template.** Even for a 1-file fix.
3. **Status must be accurate when you stop working.** `in-progress` means the next agent should check with the user before touching the same area.
4. **Verification must be honest.** "Didn't run it, no Supabase access" is fine. "Tested" without proof is not.
5. **The follow-ups section is the gift you leave to the next agent.** Use it.

---

# History

## 2026-06-13 — Wire GitHub remote and push history

**Agent:** Claude Sonnet 4.6 / claude-code
**Session shape:** ops
**Status:** done
**Spawned by:** user — "we doing git add and commit on auto-pfe where there isn't already a cloud repo on github connected with it" → user created the GitHub repo and supplied the URL.

### Scope
Added the `origin` remote pointing at `https://github.com/Sinwar17MRC/Auto_CDI.git`, renamed the local branch to `main`, pushed all 6 existing commits. No code changes. Repo on GitHub is **private** (confirmed by user before pushing) because `jobs/pipeline.py` PROFILE dict contains personal contact info and the CV registry references personal files. Initial `push -u` had to be run from the user's PowerShell because the tool's bash has no TTY for Git Credential Manager's browser prompt; after that one auth, Windows Credential Manager caches the credential and future pushes from any shell work.

### Decisions made
- Used `git -C <abs path>` for every git call after the BidGen wrong-repo incident earlier in the session — bash cwd was unreliable in this session and `-C` makes the target unambiguous.
- Did **not** install the `gh` CLI just for this; manual repo creation on github.com is faster.
- Did **not** push BidGen anywhere; that's a separate project.

### Files touched
None (ops only).

### New deps / env vars
None.

### Verification
- `git remote -v` shows `origin https://github.com/Sinwar17MRC/Auto_CDI.git`
- `git ls-remote origin main` returns the same SHA as local `HEAD` after push completed.
- `.gitignore` reviewed before push — `.env`, `.venv/`, `data/*`, `jobs/outbox/`, `cvs/` are all excluded; no secrets shipped.

### Follow-ups for the next agent
- README + AGENTS.md don't yet mention the GitHub URL — fine to add as a "source" link if useful, but no urgency since the docs are intra-repo.
- If you ever wire GitHub Actions, the workflow file goes in `.github/workflows/`. Repo currently has none — `gcp/deploy.sh` is the only deployment automation.
- `gh` CLI still not installed — install with `winget install GitHub.cli` next time the user needs PR / issue workflows.

### Commit
- (no commit — ops only; this entry is a record of the push event, not of a code change.)

---

## 2026-06-13 — Author project docs (AGENTS.md, PROJECT.md, WORKLOG.md)

**Agent:** Claude Sonnet 4.6 / claude-code
**Session shape:** docs
**Status:** done
**Spawned by:** user request — "write me md files documenting the project + a log file with entry template for future agents"

### Scope
Wrote three onboarding docs at repo root: `AGENTS.md` (read-first briefing), `PROJECT.md` (deep technical reference), `WORKLOG.md` (this file, with append-only template). No code touched.

### Decisions made
- Three docs instead of one because they serve different reading moments (first 5 min / deep reference / append history). Single mega-README would be either too long for fast onboarding or too shallow for reference.
- Hard-coded the "no auto-submit / no auto-send" rule in both AGENTS.md §2 and PROJECT.md §1.5 because it's the project's central guardrail and the most likely thing a careless agent would break.
- Made the WORKLOG template explicit about `in-progress` status and the anti-conflict protocol because the user flagged multi-agent collaboration as a concern.

### Files touched
- `AGENTS.md` — new, ~7 KB
- `PROJECT.md` — new, ~14 KB
- `WORKLOG.md` — new, this file

### New deps / env vars
None.

### Verification
- Reviewed all three docs for cross-references; AGENTS.md §3 reading order matches PROJECT.md section structure.
- Did not run `pipeline check` since no code changed.

### Follow-ups for the next agent
- README.md and PROJECT.md overlap on setup steps. If they drift, treat README as user-facing source of truth and PROJECT.md as developer-facing.
- No `LICENSE` file in repo yet. Add one if this ever goes public.

### Commit
- `1594994` docs: AGENTS.md / PROJECT.md / WORKLOG.md (onboarding + history + entry template)

---

## 2026-06-13 — Email drafts + Telegram confirmation + GCP Cloud Run + per-task models + parallel tailor

**Agent:** Claude Sonnet 4.6 / claude-code
**Session shape:** feature (major)
**Status:** done
**Spawned by:** user request — "discover model = gemini 2.5 flash, tailor = sonnet; propose email after CV/cover confirmation; tracker; parallel; 8h cadence; deploy to GCP"

### Scope
Substantial expansion to the pipeline:
1. Per-task model routing (DISCOVER_MODEL / TAILOR_MODEL / EMAIL_MODEL env vars).
2. Parallel tailoring via ThreadPoolExecutor (`TAILOR_PARALLELISM`, default 4).
3. New lifecycle states `awaiting_confirmation` and `email_drafted`; new Telegram callback namespaces `tail:` and `mail:`.
4. `jobs/email_drafter.py` — Sonnet drafts personalized email body + extracts recruiter email from JD.
5. `jobs/gmail_draft.py` — Gmail API draft creation via OAuth; token stored in Supabase `state` table for local+cloud parity.
6. `jobs/telegram_io.py` rewritten — sends CV+cover PDFs as Telegram documents, then a message with [Confirm / Re-tailor / Cancel] inline keyboard.
7. `jobs/status.py` + `pipeline status` CLI + Telegram `/status` handler for tracker visibility.
8. 8-hour discover cadence gate via `state.last_discover_at`. Scheduler can poke every 30 min for Telegram poll latency without re-scraping sites.
9. `Dockerfile` (python:3.12-slim + texlive-lang-french) + `.dockerignore` + `gcp/deploy.sh` (idempotent: Artifact Registry, Cloud Build, Cloud Run **Job**, Cloud Scheduler).

### Decisions made
- Gmail via **OAuth-created drafts in user's Drafts folder**, not SMTP send-to-self, because that's the right UX — user reviews and sends in Gmail, not in a forwarded copy.
- After draft is created, user taps `📨 Sent` in Telegram to flip status to `submitted`. Polling Gmail's Sent folder to auto-detect was rejected as more complex than the user-tap.
- Cloud Run **Job** (not Service) because Job is cron-shaped, scales to zero, no idle cost. Telegram polling lives inside the Job (every 30 min wakeup), accepting ≤30 min button-tap latency in exchange for simpler ops.
- 8h cadence gate is **internal** (DB state) rather than via the scheduler, because the Job needs to wake up more often for Telegram polling.
- Gmail OAuth token in Supabase `state` table because Cloud Run instances are ephemeral; can't ship a token file.
- ADAPTATION_MODE stayed `aggressive` by default per the user's prior explicit choice. Did not change without asking.

### Files touched
- `shared/config.py` — DISCOVER_MODEL/TAILOR_MODEL/EMAIL_MODEL, TAILOR_PARALLELISM, DISCOVER_INTERVAL_HOURS, GMAIL_OAUTH_*
- `shared/llm.py` — `task=` arg routes to per-task model; legacy `quality=True` still supported
- `shared/models.py` — `awaiting_confirmation`, `email_drafted` enum values; new Application fields
- `shared/schema.sql` — idempotent `ALTER TABLE applications ADD COLUMN IF NOT EXISTS` for 5 new cols
- `shared/db.py` — `upsert_application` rewritten to COALESCE-merge; `list_ready_for_confirmation`, `get_job_and_application`, `save_email_draft`, `status_counts`, `recent_applications`, `set_confirmation_msg`
- `jobs/scoring.py`, `jobs/extract.py`, `jobs/matcher.py`, `jobs/adapter.py` — `task=` model routing
- `jobs/email_drafter.py` — **new**
- `jobs/gmail_draft.py` — **new**
- `jobs/status.py` — **new**
- `jobs/telegram_io.py` — full rewrite: 3 callback namespaces, doc upload via `sendDocument`, `/status` text command, confirmation card
- `jobs/pipeline.py` — `run-all`, `tailor` (parallel), `send-confirmations`, `status`, `gmail-setup`, 8h gate in `discover`
- `pyproject.toml` — `google-api-python-client`, `google-auth-oauthlib`, `google-auth-httplib2`, `numpy>=2.1` override
- `Dockerfile`, `.dockerignore`, `gcp/deploy.sh` — **new**
- `.env.example`, `README.md` — fully rewritten to match new flow

### New deps / env vars
- `google-api-python-client>=2.140`
- `google-auth-oauthlib>=1.2`
- `google-auth-httplib2>=0.2`
- `DISCOVER_MODEL`, `TAILOR_MODEL`, `EMAIL_MODEL`
- `TAILOR_PARALLELISM`
- `DISCOVER_INTERVAL_HOURS`
- `GMAIL_OAUTH_CLIENT_ID`, `GMAIL_OAUTH_CLIENT_SECRET`

### Verification
- All modules import: ✓ `python -c "from jobs import pipeline, telegram_io, scoring, adapter, matcher, compiler, extract, email_drafter, gmail_draft, status; from jobs.sources import ALL_SOURCES" → OK ['rekrute', 'emploi_ma', 'anapec', 'jobspy']`
- numpy>=2.4.6 verified after package conflict — `python-jobspy` keeps pulling numpy 1.26 (no py3.14 wheels, segfaults). Documented in PROJECT.md §8 and AGENTS.md §6.
- Did **not** run end-to-end against real Supabase / OpenRouter / Telegram / GCP — needs the user's credentials.

### Follow-ups for the next agent
- **Telegram media group**: currently sends CV and cover as separate `sendDocument` calls (then the keyboard message). Could be one `sendMediaGroup` for compactness, but inline keyboards don't work on media groups. Current impl is fine.
- **Re-tailor loop**: tapping 🔄 Re-tailor resets `awaiting_confirmation → approved`. Same base CV will likely produce the same output. Consider rotating temperature or passing the previous attempt as "this didn't fit because…" feedback.
- **Token rotation**: Gmail token refresh works, but if the refresh fails the user just gets cryptic errors. Add a graceful "run gmail-setup again" suggestion in error paths.
- **Cloud + local on the same `state.telegram_offset`**: if both run simultaneously, they'll race to bump the offset. Acceptable for one user but worth knowing.
- **No tests yet.** A small pytest suite around the lifecycle state machine (status transitions only, no LLM calls) would be cheap insurance.

### Commit
- `7dbc2cd` feat: per-task models, parallel tailor, telegram confirmation flow, gmail drafts, status tracker, GCP cloud-run-job deploy

---

## 2026-06-13 — Two-stage shortlist flow + jobspy + aggressive adaptation + Telegram approval

**Agent:** Claude Sonnet 4.6 / claude-code
**Session shape:** feature (major)
**Status:** done
**Spawned by:** user feedback after first MVP — "human should approve before CV tailoring; allow inventing if needed; add LinkedIn"

### Scope
Restructured the pipeline from "tailor every discovered job" to a two-stage shortlist-gated flow with Telegram tap-to-approve.

### Decisions made
- Two stages (`discover` cheap, `tailor` gated) because the user pointed out that tailoring every discovered job wastes Opus calls on jobs they'd never apply to. Expected ~85% Opus savings.
- Added `python-jobspy` (covers LinkedIn + Indeed + Glassdoor) instead of writing per-site scrapers. Less stable but free.
- Adopted `ADAPTATION_MODE=aggressive` as default after explicit user choice; documented `safe` and `stretch` for fallback.
- Inline keyboard buttons (Approve / Skip) instead of numbered-reply because the user explicitly picked "tappable buttons" for the Telegram UX.

### Files touched
- `shared/schema.sql` — added `fit_score`, `fit_reason`, `shortlist_msg_id` to jobs; added `state` kv table
- `shared/models.py` — `JobPosting.fit_score/fit_reason`; `ApplicationStatus.approved`
- `shared/db.py` — `upsert_job` upsert merges fit fields; `set_shortlist_msg`, `get_state`, `set_state`, `list_pending_tailoring`, `list_new_for_shortlist`, `set_application_status_by_job_id`
- `shared/config.py` — `ADAPTATION_MODE`, `MIN_FIT_SCORE`
- `jobs/scoring.py` — **new**: 1..5 fit score with reason
- `jobs/sources/jobspy_src.py` — **new**: wrapper around python-jobspy returning JobPostings directly
- `jobs/sources/__init__.py` — register jobspy
- `jobs/adapter.py` — `_PROMPT_BY_MODE` for safe/stretch/aggressive
- `jobs/telegram_io.py` — **new**: shortlist cards, poll loop, callback dispatch
- `jobs/pipeline.py` — split into `discover` / `tailor` / `run-all`; `telegram-setup` helper
- `jobs/excel_sync.py` — `fit_score`, `fit_reason` columns
- `.env.example`, `README.md`

### New deps / env vars
- `python-jobspy>=1.1.82`
- `numpy>=2.1` (override jobspy's broken pin)
- `ADAPTATION_MODE`, `MIN_FIT_SCORE`

### Verification
- Imports clean.
- `compile-test --label ai` produced a clean 89.8 KB PDF (no LLM round-trip needed to test).
- Discovered that python-jobspy's NumPy 1.26 pin is broken on Python 3.14; pinned `numpy>=2.1` in pyproject.toml.

### Follow-ups for the next agent
- LinkedIn discovery via jobspy may break when LinkedIn changes markup. Backup path is rss.app feeds (paid).
- Anapec scraper is heuristic; may need real-site inspection if it returns 0 results.

### Commit
- `ca40aaf` feat: two-stage shortlist-gated flow + Telegram buttons + jobspy + aggressive adaptation
- `fec4e05` deps: pin python-jobspy + numpy>=2.1 (override jobspy's py3.14-broken numpy 1.26 pin)

---

## 2026-06-13 — Initial scaffold

**Agent:** Claude Sonnet 4.6 / claude-code
**Session shape:** scaffold
**Status:** done
**Spawned by:** user request — "build automation for Moroccan job hunt + LaTeX CV adaptation + Excel tracker"

### Scope
Created the project from scratch at `C:\Users\hj\OneDrive\Bureau\auto-pfe`. Single-tier flow: discover → extract → tailor → outbox → tracker. Initial scope included a separate Moroccan post-bac schools tracker; user dropped that branch in the same session.

### Decisions made
- Python 3.14 venv (Python launcher already present).
- Supabase (free Postgres) instead of local SQLite because user has a Supabase account already.
- OpenRouter via OpenAI SDK pointed at `https://openrouter.ai/api/v1` so model swaps are config-only.
- Three base CVs registered: AI, DataEng, Analytics. User confirmed others in `cvbz/` are already-tailored derivatives, not bases.
- Scrapers extract only URLs; LLM extracts JD details. Robust against markup changes.
- Cover letter template = `cover_dell.tex` (user's existing one).

### Files touched
- Whole repo scaffold (see `git log -p 1c69edb` for everything).

### New deps / env vars
Initial: httpx, beautifulsoup4, openai, psycopg[binary], openpyxl, pydantic, python-dotenv, click, tenacity, feedparser.

### Verification
- `latexmk --version` → 4.88
- `pipeline compile-test --label ai` → 89.8 KB PDF (works).
- `pipeline check` → correctly flags missing OPENROUTER_API_KEY and DATABASE_URL.

### Follow-ups for the next agent
- (Superseded by 2026-06-13 two-stage flow entry above.)

### Commit
- `1c69edb` feat: initial auto-pfe scaffold (jobs discovery + LaTeX CV adaptation + Excel tracker)
