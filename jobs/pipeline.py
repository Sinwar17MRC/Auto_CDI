"""End-to-end CLI for the jobs pipeline.

Lifecycle:

    discover    --> Stage 1: scrape + extract + score + notify shortlist
                    (cheap; Gemini Flash). Run on cron every DISCOVER_INTERVAL_HOURS.

    [user approves in Telegram or in jobs.xlsx]

    tailor      --> Stage 2: for each status=approved, Sonnet tailors CV + cover,
                    latexmk compiles, writes outbox/<job>/, status=ready.
                    Runs in parallel (TAILOR_PARALLELISM workers).

    send-confirmations --> sends each 'ready' job to Telegram with the PDFs +
                    inline keyboard (Confirm / Re-tailor / Cancel).
                    Status -> awaiting_confirmation.

    [user taps Confirm in Telegram]
        poll-telegram handles the tap: drafts email body, creates Gmail draft,
        status -> email_drafted, replies with "Sent" button.

    [user sends from Gmail, taps Sent]
        status -> submitted, applied_at = NOW.

    run-all     --> One-shot for cron: discover (if due) -> poll -> tailor
                    -> send-confirmations -> poll.

Usage:
    python -m jobs.pipeline check
    python -m jobs.pipeline init
    python -m jobs.pipeline telegram-setup
    python -m jobs.pipeline gmail-setup
    python -m jobs.pipeline status
    python -m jobs.pipeline discover
    python -m jobs.pipeline tailor
    python -m jobs.pipeline send-confirmations
    python -m jobs.pipeline poll-telegram
    python -m jobs.pipeline run-all
    python -m jobs.pipeline sync-excel
    python -m jobs.pipeline from-excel
    python -m jobs.pipeline compile-test
"""
from __future__ import annotations

import concurrent.futures as cf
import json
import re
import sys
import traceback
from datetime import datetime, timedelta, timezone
from pathlib import Path

import click

from shared import db, notify
from shared.config import settings
from shared.models import Application, ApplicationStatus, JobPosting
from shared.notify import DigestSection

from . import (
    adapter,
    compiler,
    cv_registry,
    excel_sync,
    extract,
    gmail_draft,
    matcher,
    scoring,
    status as status_mod,
    telegram_io,
)
from .sources import ALL_SOURCES

PROFILE = {
    "name": "BZIZ Imad",
    "email": "imad37.bziz@gmail.com",
    "phone": "+212 6 24 95 72 50",
    "location": "Rabat, Maroc",
    "linkedin": "",
    "github": "",
}
_LAST_DISCOVER_KEY = "last_discover_at"


# --------------------------------------------------------------------------- helpers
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
**Apply URL:** {job_row.get('apply_url') or job_row.get('url','')}

## Base CV used
{base_label} — {rationale}

## Fit reason
{job_row.get('fit_reason','')}

## JD summary
{job_row.get('jd_summary','')}
"""
    (out / "apply.md").write_text(md, encoding="utf-8")


def _load_cover_template() -> str:
    cand = settings.CV_BASE_DIR / "cover_dell.tex"
    return cand.read_text(encoding="utf-8") if cand.exists() else ""


def _job_posting_from_row(row: dict) -> JobPosting:
    return JobPosting(
        source=row["source"],
        external_id=row["external_id"],
        url=row["url"],
        company=row.get("company") or "",
        role=row.get("role") or "",
        location=row.get("location") or "",
        contract_type=row.get("contract_type") or "",
        seniority=row.get("seniority") or "",
        salary=row.get("salary") or "",
        language=row.get("language") or "fr",
        jd_text=row.get("jd_text") or "",
        jd_summary=row.get("jd_summary") or "",
        apply_url=row.get("apply_url") or "",
        fit_score=row.get("fit_score") or 0,
        fit_reason=row.get("fit_reason") or "",
    )


def _tailor_one(row: dict) -> tuple[int, Path | None, str | None, str | None]:
    """Tailor one job. Returns (job_id, outbox_dir, base_label, error_msg)."""
    job = _job_posting_from_row(row)
    job_id = int(row["id"])
    try:
        base_label, rationale = matcher.pick_base_cv(job)
        out = _outbox_dir(job)
        cv_tex = adapter.tailor_cv(job, base_label)
        (out / "cv.tex").write_text(cv_tex, encoding="utf-8")
        compiler.compile_tex(out / "cv.tex")

        cover_template = _load_cover_template()
        if cover_template:
            try:
                cover_tex = adapter.tailor_cover_letter(job, cover_template)
                (out / "cover.tex").write_text(cover_tex, encoding="utf-8")
                compiler.compile_tex(out / "cover.tex")
            except Exception as e:
                (out / "cover_error.txt").write_text(str(e), encoding="utf-8")

        _write_form_data(out, dict(row))
        _write_apply_md(out, dict(row), base_label, rationale)
        return job_id, out, base_label, None
    except Exception as e:
        return job_id, None, None, f"{e}\n\n{traceback.format_exc()[-1500:]}"


# --------------------------------------------------------------------------- CLI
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
    """Verify env, latexmk, CV files, Gmail/Telegram config."""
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
    click.echo(f"TAILOR_PARALLELISM: {settings.TAILOR_PARALLELISM}")
    click.echo(f"DISCOVER_INTERVAL_HOURS: {settings.DISCOVER_INTERVAL_HOURS}")
    click.echo(f"DISCOVER_MODEL: {settings.DISCOVER_MODEL}")
    click.echo(f"TAILOR_MODEL: {settings.TAILOR_MODEL}")
    click.echo(f"EMAIL_MODEL: {settings.EMAIL_MODEL}")
    click.echo(f"Telegram: {'configured' if settings.TELEGRAM_BOT_TOKEN and settings.TELEGRAM_CHAT_ID else 'OFF'}")
    try:
        gmail_ok = gmail_draft.is_configured()
    except Exception:
        gmail_ok = False
    click.echo(f"Gmail drafts (OAuth): {'OK' if gmail_ok else 'NOT YET (run gmail-setup)'}")
    if errors:
        sys.exit(1)


@cli.command()
@click.option("--source", "source_name", default=None)
@click.option("--limit", default=None, type=int)
@click.option("--max-pages", default=2, type=int)
@click.option("--force", is_flag=True, help="Run even if not due (overrides 8h gate).")
def discover(source_name: str | None, limit: int | None, max_pages: int, force: bool) -> None:
    """Stage 1: scrape + extract + score + notify shortlist."""
    # 8h cadence gate
    if not force and not source_name:
        last_raw = db.get_state(_LAST_DISCOVER_KEY, "")
        if last_raw:
            try:
                last = datetime.fromisoformat(last_raw)
            except ValueError:
                last = None
            if last:
                elapsed = datetime.now(timezone.utc) - last
                if elapsed < timedelta(hours=settings.DISCOVER_INTERVAL_HOURS):
                    remain = timedelta(hours=settings.DISCOVER_INTERVAL_HOURS) - elapsed
                    click.echo(f"[discover] skipped — next run in {remain}. Use --force to override.")
                    return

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
                items = mod.discover_jobs()
                click.echo(f"{name}: {len(items)} candidate postings (direct)")
            else:
                items = mod.discover(max_pages=max_pages)
                click.echo(f"{name}: {len(items)} candidate URLs")
        except Exception as e:
            errors.append(f"{name}: discovery crashed: {e}")
            continue

        for item in items:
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
            db.upsert_application(Application(job_id=job_id, status=ApplicationStatus.discovered))

            if score >= settings.MIN_FIT_SCORE:
                row = {
                    "id": job_id, "source": job.source, "role": job.role,
                    "company": job.company, "location": job.location,
                    "contract_type": job.contract_type, "fit_score": score,
                    "jd_summary": job.jd_summary, "url": job.url,
                }
                shortlisted.append(row)
                try:
                    telegram_io.send_shortlist_card(row)
                except Exception as e:
                    errors.append(f"telegram card for {job_id} failed: {e}")

    db.set_state(_LAST_DISCOVER_KEY, datetime.now(timezone.utc).isoformat())
    excel_sync.export()

    sections = [
        DigestSection(
            title=f"Discovered {new_count} new — {len(shortlisted)} above fit {settings.MIN_FIT_SCORE}",
            body_md="Approve in Telegram (tap ✅) or set status=approved in jobs.xlsx.",
            items=[f"{r['fit_score']}/5 · {r['role']} — {r['company']} ({r['source']})" for r in shortlisted[:15]],
        )
    ]
    if errors:
        sections.append(DigestSection(title="Errors", body_md="", items=errors[:20]))
    notify.digest(f"auto-pfe discover — {len(shortlisted)} shortlist", sections)
    click.echo(f"\ndone: {new_count} new, {len(shortlisted)} shortlisted")


@cli.command()
@click.option("--limit", default=20, type=int)
@click.option("--workers", default=None, type=int)
def tailor(limit: int, workers: int | None) -> None:
    """Stage 2: tailor CVs in parallel for everything you've approved."""
    pending = db.list_pending_tailoring(limit=limit)
    if not pending:
        click.echo("Nothing to tailor.")
        return
    n_workers = workers or settings.TAILOR_PARALLELISM
    click.echo(f"Tailoring {len(pending)} jobs across {n_workers} workers...")
    ready = 0
    errors: list[str] = []
    with cf.ThreadPoolExecutor(max_workers=n_workers) as pool:
        futures = {pool.submit(_tailor_one, dict(row)): row for row in pending}
        for fut in cf.as_completed(futures):
            row = futures[fut]
            job_id, out_dir, base_label, err = fut.result()
            if err:
                errors.append(f"{row['company']}/{row['role']}: {err.splitlines()[0]}")
                continue
            db.upsert_application(
                Application(
                    job_id=job_id,
                    base_cv=base_label or "",
                    tailored_cv_path=str(out_dir / "cv.pdf") if out_dir else "",
                    cover_letter_path=str(out_dir / "cover.pdf") if out_dir else "",
                    outbox_dir=str(out_dir) if out_dir else "",
                    status=ApplicationStatus.ready,
                )
            )
            ready += 1
            click.echo(f" ✓ {row['company']} / {row['role']}")
    excel_sync.export()
    click.echo(f"\ndone: {ready} ready, {len(errors)} errors")
    if errors:
        for e in errors[:5]:
            click.echo(f"  ✗ {e}")


@cli.command("send-confirmations")
@click.option("--limit", default=10, type=int)
def send_confirmations(limit: int) -> None:
    """Push 'ready' jobs to Telegram with PDFs + confirm/retry/cancel buttons."""
    pending = db.list_ready_for_confirmation(limit=limit)
    if not pending:
        click.echo("No 'ready' jobs to send.")
        return
    sent = 0
    for row in pending:
        cv = Path(row.get("tailored_cv_path") or "")
        cover = Path(row.get("cover_letter_path") or "")
        try:
            telegram_io.send_confirmation_card(dict(row), cv, cover if cover.exists() else None)
            sent += 1
            click.echo(f" ✓ sent {row['company']} / {row['role']}")
        except Exception as e:
            click.echo(f" ✗ {row['company']}: {e}")
    click.echo(f"done: {sent} confirmation cards sent")


@cli.command("poll-telegram")
def poll_telegram() -> None:
    """Drain Telegram updates: button taps + /status commands."""
    n = telegram_io.poll_callbacks()
    click.echo(f"OK — {n} update(s) processed.")


@cli.command()
def status() -> None:
    """Print a status summary."""
    click.echo(status_mod.text_report())


@cli.command("run-all")
@click.option("--max-pages", default=2)
@click.option("--limit-discover", default=None, type=int)
@click.option("--limit-tailor", default=20, type=int)
@click.option("--force-discover", is_flag=True)
def run_all(max_pages: int, limit_discover: int | None, limit_tailor: int, force_discover: bool) -> None:
    """One-shot for cron: discover (if due) -> poll -> tailor -> send-confirmations -> poll."""
    ctx = click.get_current_context()
    ctx.invoke(discover, source_name=None, limit=limit_discover, max_pages=max_pages, force=force_discover)
    ctx.invoke(poll_telegram)
    ctx.invoke(tailor, limit=limit_tailor, workers=None)
    ctx.invoke(send_confirmations, limit=10)
    ctx.invoke(poll_telegram)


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
    """Interactive: paste bot token, we auto-discover chat_id and write to .env."""
    token = click.prompt("Paste your BotFather token", hide_input=False).strip()
    click.echo("Now open Telegram, find your bot, tap Start, send any message.")
    click.pause("Press Enter once you've sent the message...")
    chat_id = telegram_io.discover_chat_id(token)
    if not chat_id:
        click.echo("Could not find a chat_id. Make sure you actually messaged the bot.")
        sys.exit(1)
    click.echo(f"Found chat_id: {chat_id}")
    env_path = Path(__file__).resolve().parent.parent / ".env"
    env_lines = env_path.read_text(encoding="utf-8").splitlines() if env_path.exists() else []
    keys = {"TELEGRAM_BOT_TOKEN": token, "TELEGRAM_CHAT_ID": str(chat_id)}
    seen, out_lines = set(), []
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


@cli.command("gmail-setup")
def gmail_setup() -> None:
    """Run Gmail OAuth once. Token saved to Supabase 'state' table."""
    try:
        gmail_draft.bootstrap_oauth()
    except Exception as e:
        click.echo(f"ERROR: {e}")
        sys.exit(1)
    click.echo("OK — Gmail draft creation is now available (token persisted in Supabase).")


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
