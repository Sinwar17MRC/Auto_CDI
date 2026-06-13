"""End-to-end CLI for the jobs pipeline (two-stage shortlist-gated flow).

STAGE 1 — discover (cheap, automated):
    scrape -> Sonnet-extract JD -> Sonnet-score fit -> notify shortlist
    Jobs land as status=discovered. You approve some via Telegram/Excel.

STAGE 2 — tailor (expensive, gated by your approval):
    for each status=approved -> Opus-tailor CV + cover -> compile -> outbox
    -> status=ready. You submit manually, then mark status=submitted.

Usage:
    python -m jobs.pipeline check
    python -m jobs.pipeline init
    python -m jobs.pipeline telegram-setup
    python -m jobs.pipeline discover                # Stage 1 only
    python -m jobs.pipeline tailor                  # Stage 2 only
    python -m jobs.pipeline poll-telegram           # consume button taps
    python -m jobs.pipeline run-all                 # discover + poll + tailor (cron-friendly)
    python -m jobs.pipeline sync-excel              # DB -> xlsx
    python -m jobs.pipeline from-excel              # xlsx -> DB (status/notes edits)
    python -m jobs.pipeline compile-test            # latex smoke test
"""
from __future__ import annotations

import json
import re
import sys
import traceback
from datetime import datetime
from pathlib import Path

import click

from shared import db, notify
from shared.config import settings
from shared.models import Application, ApplicationStatus, JobPosting
from shared.notify import DigestSection

from . import adapter, compiler, cv_registry, excel_sync, extract, matcher, scoring, telegram_io
from .sources import ALL_SOURCES

PROFILE = {
    "name": "BZIZ Imad",
    "email": "imad37.bziz@gmail.com",
    "phone": "+212 6 24 95 72 50",
    "location": "Rabat, Maroc",
    "linkedin": "",
    "github": "",
}


def _slug(s: str, max_len: int = 40) -> str:
    s = re.sub(r"[^a-zA-Z0-9]+", "-", s.strip().lower()).strip("-")
    return (s or "x")[:max_len]


def _outbox_dir(job: JobPosting) -> Path:
    stem = f"{datetime.now():%Y-%m-%d}_{_slug(job.company)}_{_slug(job.role)}"
    d = settings.OUTBOX_DIR / stem
    d.mkdir(parents=True, exist_ok=True)
    return d


def _write_form_data(out: Path, job_row: dict) -> None:
    payload = {
        **PROFILE,
        "job_company": job_row.get("company", ""),
        "job_role": job_row.get("role", ""),
        "job_location": job_row.get("location", ""),
        "job_url": job_row.get("url", ""),
        "apply_url": job_row.get("apply_url") or job_row.get("url", ""),
    }
    (out / "form_data.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _write_apply_md(out: Path, job_row: dict, base_label: str, rationale: str) -> None:
    md = f"""# {job_row.get('role','')} — {job_row.get('company','')}

**Source:** {job_row.get('source','')}
**Fit score:** {job_row.get('fit_score','?')}/5
**Location:** {job_row.get('location','')}
**Contract:** {job_row.get('contract_type','')}
**Closes:** {job_row.get('closes_at') or 'n/a'}
**Apply URL:** {job_row.get('apply_url') or job_row.get('url','')}

## Why this base CV ({base_label})
{rationale}

## Fit reason
{job_row.get('fit_reason','')}

## JD summary
{job_row.get('jd_summary','')}

## Submit checklist
- [ ] Open `cv.pdf` — verify it reads naturally and stays on one page.
- [ ] Open `cover.pdf` — verify the opening reflects the JD.
- [ ] Copy fields from `form_data.json` if the form needs them.
- [ ] Submit on: {job_row.get('apply_url') or job_row.get('url','')}
- [ ] In `data/jobs.xlsx`, mark row `job_id={job_row.get('id','')}` as `status=submitted`.
- [ ] Run `python -m jobs.pipeline from-excel` to sync that status back.
"""
    (out / "apply.md").write_text(md, encoding="utf-8")


def _load_cover_template() -> str:
    cand = settings.CV_BASE_DIR / "cover_dell.tex"
    return cand.read_text(encoding="utf-8") if cand.exists() else ""


def _tailor_one(job_row: dict) -> tuple[Path, str] | None:
    job = JobPosting(
        source=job_row["source"],
        external_id=job_row["external_id"],
        url=job_row["url"],
        company=job_row.get("company") or "",
        role=job_row.get("role") or "",
        location=job_row.get("location") or "",
        contract_type=job_row.get("contract_type") or "",
        seniority=job_row.get("seniority") or "",
        salary=job_row.get("salary") or "",
        language=job_row.get("language") or "fr",
        jd_text=job_row.get("jd_text") or "",
        jd_summary=job_row.get("jd_summary") or "",
        apply_url=job_row.get("apply_url") or "",
        fit_score=job_row.get("fit_score") or 0,
        fit_reason=job_row.get("fit_reason") or "",
    )
    base_label, rationale = matcher.pick_base_cv(job)
    out = _outbox_dir(job)

    try:
        cv_tex = adapter.tailor_cv(job, base_label)
        cv_path = out / "cv.tex"
        cv_path.write_text(cv_tex, encoding="utf-8")
        compiler.compile_tex(cv_path)
    except Exception as e:
        (out / "cv_error.txt").write_text(f"{e}\n\n{traceback.format_exc()}", encoding="utf-8")
        print(f"[tailor] {job.company} / {job.role}: CV step failed: {e}")
        return None

    cover_template = _load_cover_template()
    if cover_template:
        try:
            cover_tex = adapter.tailor_cover_letter(job, cover_template)
            cover_path = out / "cover.tex"
            cover_path.write_text(cover_tex, encoding="utf-8")
            compiler.compile_tex(cover_path)
        except Exception as e:
            (out / "cover_error.txt").write_text(f"{e}\n\n{traceback.format_exc()}", encoding="utf-8")
            print(f"[tailor] cover letter failed: {e}")

    _write_form_data(out, job_row)
    _write_apply_md(out, job_row, base_label, rationale)
    return out, base_label


@click.group()
def cli() -> None:
    pass


@cli.command()
def init() -> None:
    """Create / migrate Supabase tables (idempotent)."""
    db.init_db()
    click.echo("OK — tables created/verified.")


@cli.command()
def check() -> None:
    """Verify env, latexmk, CV files."""
    errors: list[str] = []
    for name in ("OPENROUTER_API_KEY", "DATABASE_URL"):
        try:
            getattr(settings, name)
            click.echo(f"{name}: set")
        except Exception as e:
            errors.append(str(e))
            click.echo(f"{name}: MISSING ({e})")
    try:
        compiler.ensure_latexmk()
        click.echo("latexmk: OK")
    except Exception as e:
        errors.append(str(e))
        click.echo(f"latexmk: MISSING ({e})")
    missing_cvs = cv_registry.missing_files()
    if missing_cvs:
        errors.append(f"missing CVs: {missing_cvs}")
        click.echo(f"CV files: MISSING for {missing_cvs}")
    else:
        click.echo(f"CV files: OK ({settings.CV_BASE_DIR})")
    click.echo(f"ADAPTATION_MODE: {settings.ADAPTATION_MODE}")
    click.echo(f"MIN_FIT_SCORE: {settings.MIN_FIT_SCORE}")
    click.echo(
        f"Telegram: {'configured' if settings.TELEGRAM_BOT_TOKEN and settings.TELEGRAM_CHAT_ID else 'OFF'}"
    )
    click.echo(
        f"Gmail: {'configured' if settings.GMAIL_ADDRESS and settings.GMAIL_APP_PASSWORD else 'OFF'}"
    )
    if errors:
        sys.exit(1)


@cli.command()
@click.option("--source", "source_name", default=None, help="Single source; default = all.")
@click.option("--limit", default=None, type=int, help="Cap new jobs processed.")
@click.option("--max-pages", default=2, type=int, help="Listing pages per HTML source.")
def discover(source_name: str | None, limit: int | None, max_pages: int) -> None:
    """Stage 1: scrape + extract + score + notify shortlist. Cheap. Run on cron."""
    sources = {source_name: ALL_SOURCES[source_name]} if source_name else ALL_SOURCES
    cap = limit if limit is not None else settings.MAX_JOBS_PER_RUN

    new_count = 0
    shortlisted: list[dict] = []
    errors: list[str] = []

    for name, mod in sources.items():
        if new_count >= cap:
            break
        click.echo(f"\n=== {name} ===")
        try:
            if hasattr(mod, "discover_jobs"):
                postings = mod.discover_jobs()
                click.echo(f"{name}: {len(postings)} candidate postings (direct)")
                pairs_or_postings = postings
            else:
                pairs = mod.discover(max_pages=max_pages)
                click.echo(f"{name}: {len(pairs)} candidate URLs (will extract via LLM)")
                pairs_or_postings = pairs
        except Exception as e:
            errors.append(f"{name}: discovery crashed: {e}")
            continue

        for item in pairs_or_postings:
            if new_count >= cap:
                break

            if isinstance(item, JobPosting):
                job = item
                if db.job_exists(job.source, job.external_id):
                    continue
            else:
                external_id, url = item
                if db.job_exists(name, external_id):
                    continue
                click.echo(f" -> extract {external_id}")
                job = extract.extract_job(name, external_id, url)
                if job is None:
                    continue

            score, reason = scoring.score_job(job)
            job.fit_score = score
            job.fit_reason = reason

            job_id, was_new = db.upsert_job(job)
            if not was_new:
                continue
            new_count += 1

            db.upsert_application(
                Application(job_id=job_id, status=ApplicationStatus.discovered)
            )

            if score >= settings.MIN_FIT_SCORE:
                row = {
                    "id": job_id,
                    "source": job.source,
                    "role": job.role,
                    "company": job.company,
                    "location": job.location,
                    "contract_type": job.contract_type,
                    "fit_score": score,
                    "jd_summary": job.jd_summary,
                    "url": job.url,
                }
                shortlisted.append(row)
                try:
                    telegram_io.send_shortlist_card(row)
                except Exception as e:
                    errors.append(f"telegram card for {job_id} failed: {e}")

    excel_sync.export()

    sections = [
        DigestSection(
            title=f"Discovered {new_count} new jobs — {len(shortlisted)} above fit threshold ({settings.MIN_FIT_SCORE})",
            body_md="Approve in Telegram, or set `status=approved` in `data/jobs.xlsx` then run `from-excel`.",
            items=[
                f"{r['fit_score']}/5 · {r['role']} — {r['company']} ({r['source']})"
                for r in shortlisted[:15]
            ],
        )
    ]
    if errors:
        sections.append(DigestSection(title="Errors", body_md="", items=errors[:20]))
    notify.digest(f"auto-pfe discover — {len(shortlisted)} shortlist", sections)
    click.echo(f"\ndone: {new_count} new, {len(shortlisted)} shortlisted")


@cli.command()
@click.option("--limit", default=10, type=int)
def tailor(limit: int) -> None:
    """Stage 2: tailor CVs for everything you've approved."""
    pending = db.list_pending_tailoring(limit=limit)
    click.echo(f"Pending tailoring: {len(pending)}")
    ready = 0
    errors: list[str] = []
    highlights: list[str] = []
    for row in pending:
        click.echo(f" -> {row['company']} / {row['role']}")
        try:
            result = _tailor_one(dict(row))
        except Exception as e:
            errors.append(f"{row['company']}/{row['role']}: {e}")
            continue
        if result is None:
            continue
        outbox_dir, base_label = result
        db.upsert_application(
            Application(
                job_id=int(row["id"]),
                base_cv=base_label,
                tailored_cv_path=str(outbox_dir / "cv.pdf"),
                cover_letter_path=str(outbox_dir / "cover.pdf"),
                outbox_dir=str(outbox_dir),
                status=ApplicationStatus.ready,
            )
        )
        ready += 1
        highlights.append(f"{row['company']} — {row['role']} ({outbox_dir.name})")
    excel_sync.export()
    sections = [
        DigestSection(
            title=f"{ready} new application packets ready to submit",
            body_md="Open each outbox folder, click submit, then mark status=submitted in jobs.xlsx.",
            items=highlights[:15],
        )
    ]
    if errors:
        sections.append(DigestSection(title="Errors", body_md="", items=errors[:20]))
    notify.digest(f"auto-pfe tailor — {ready} ready", sections)
    click.echo(f"done: {ready} ready")


@cli.command("poll-telegram")
def poll_telegram() -> None:
    """Consume pending Approve/Skip taps from Telegram and apply them to the DB."""
    n = telegram_io.poll_callbacks()
    click.echo(f"OK — {n} callback(s) processed.")


@cli.command("run-all")
@click.option("--max-pages", default=2)
@click.option("--limit-discover", default=None, type=int)
@click.option("--limit-tailor", default=10, type=int)
def run_all(max_pages: int, limit_discover: int | None, limit_tailor: int) -> None:
    """One-shot for cron: discover -> poll telegram -> tailor."""
    ctx = click.get_current_context()
    ctx.invoke(discover, source_name=None, limit=limit_discover, max_pages=max_pages)
    ctx.invoke(poll_telegram)
    ctx.invoke(tailor, limit=limit_tailor)


@cli.command("sync-excel")
def sync_excel() -> None:
    path = excel_sync.export()
    click.echo(f"OK -> {path}")


@cli.command("from-excel")
def from_excel() -> None:
    n = excel_sync.reverse_sync()
    click.echo(f"OK — {n} rows synced from Excel back to DB.")


@cli.command("telegram-setup")
def telegram_setup() -> None:
    """Interactive: paste your bot token, we find the chat_id and append both to .env."""
    token = click.prompt("Paste your BotFather token", hide_input=False).strip()
    click.echo("Now open Telegram, find your bot, tap Start, send any message.")
    click.pause("Press Enter once you've sent the message...")
    chat_id = telegram_io.discover_chat_id(token)
    if not chat_id:
        click.echo("Could not find a chat_id. Make sure you actually messaged the bot, then retry.")
        sys.exit(1)
    click.echo(f"Found chat_id: {chat_id}")
    env_path = Path(__file__).resolve().parent.parent / ".env"
    env_lines = env_path.read_text(encoding="utf-8").splitlines() if env_path.exists() else []
    keys = {"TELEGRAM_BOT_TOKEN": token, "TELEGRAM_CHAT_ID": str(chat_id)}
    seen = set()
    out_lines = []
    for line in env_lines:
        for k, v in keys.items():
            if line.startswith(f"{k}="):
                out_lines.append(f"{k}={v}")
                seen.add(k)
                break
        else:
            out_lines.append(line)
    for k, v in keys.items():
        if k not in seen:
            out_lines.append(f"{k}={v}")
    env_path.write_text("\n".join(out_lines) + "\n", encoding="utf-8")
    click.echo(f"Updated {env_path}")


@cli.command("compile-test")
@click.option("--label", default="ai", type=click.Choice(["ai", "data_eng", "analytics"]))
def compile_test(label: str) -> None:
    """Compile a base CV verbatim, as a sanity check of latexmk + template."""
    cv = cv_registry.get(label)
    work = settings.OUTBOX_DIR / f"_smoke_{label}"
    work.mkdir(parents=True, exist_ok=True)
    dst = work / cv.filename
    dst.write_text(cv.read(), encoding="utf-8")
    pdf = compiler.compile_tex(dst)
    click.echo(f"OK -> {pdf}")


if __name__ == "__main__":
    cli()
