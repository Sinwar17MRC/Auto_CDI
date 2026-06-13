"""End-to-end CLI for the jobs pipeline.

Usage:
    python -m jobs.pipeline init                # create Supabase tables
    python -m jobs.pipeline check               # verify env, latexmk, CV files
    python -m jobs.pipeline run                 # full pipeline (discover -> adapt -> outbox)
    python -m jobs.pipeline run --source rekrute --limit 3
    python -m jobs.pipeline sync-excel          # DB -> xlsx
    python -m jobs.pipeline from-excel          # xlsx -> DB (status/notes edits)
    python -m jobs.pipeline compile-test        # compile a base CV as a sanity check
"""
from __future__ import annotations

import json
import re
import sys
import traceback
from datetime import date, datetime
from pathlib import Path

import click

from shared import db, notify
from shared.config import settings
from shared.models import Application, ApplicationStatus, JobPosting
from shared.notify import DigestSection

from . import adapter, compiler, cv_registry, excel_sync, extract, matcher
from .sources import ALL_SOURCES

PROFILE_NAME = "BZIZ Imad"
PROFILE = {
    "name": PROFILE_NAME,
    "email": "imad37.bziz@gmail.com",
    "phone": "+212 6 24 95 72 50",
    "location": "Rabat, Maroc",
    "linkedin": "",  # fill once you have it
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


def _write_form_data(out: Path, job: JobPosting) -> None:
    payload = {
        **PROFILE,
        "job_company": job.company,
        "job_role": job.role,
        "job_location": job.location,
        "job_url": job.url,
        "apply_url": job.apply_url or job.url,
    }
    (out / "form_data.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _write_apply_md(out: Path, job: JobPosting, base_label: str, rationale: str) -> None:
    md = f"""# {job.role} — {job.company}

**Source:** {job.source}
**Location:** {job.location}
**Contract:** {job.contract_type}
**Closes:** {job.closes_at or 'n/a'}
**Apply URL:** {job.apply_url or job.url}

## Why this base CV ({base_label})
{rationale}

## JD summary
{job.jd_summary}

## Submit checklist
- [ ] Open `cv.pdf` — verify it reads naturally and stays on one page.
- [ ] Open `cover.pdf` — verify the opening reflects the JD.
- [ ] Copy fields from `form_data.json` if the form needs them.
- [ ] Submit on: {job.apply_url or job.url}
- [ ] In `data/jobs.xlsx`, mark row `job_id={{the row}}` as `status=submitted`.
- [ ] Run `python -m jobs.pipeline from-excel` to sync that status back.
"""
    (out / "apply.md").write_text(md, encoding="utf-8")


def _load_cover_template() -> str:
    cand = settings.CV_BASE_DIR / "cover_dell.tex"
    return cand.read_text(encoding="utf-8") if cand.exists() else ""


def _process_one(job: JobPosting) -> tuple[Path, str] | None:
    """Pick base CV, tailor, compile, build outbox folder. Returns (outbox_dir, base_label)."""
    base_label, rationale = matcher.pick_base_cv(job)
    out = _outbox_dir(job)

    # CV
    try:
        cv_tex = adapter.tailor_cv(job, base_label)
        cv_path = out / "cv.tex"
        cv_path.write_text(cv_tex, encoding="utf-8")
        cv_pdf = compiler.compile_tex(cv_path)
    except Exception as e:
        (out / "cv_error.txt").write_text(f"{e}\n\n{traceback.format_exc()}", encoding="utf-8")
        print(f"[pipeline] {job.company} / {job.role}: CV step failed: {e}")
        return None

    # Cover letter (optional — skip silently if template missing)
    cover_template = _load_cover_template()
    if cover_template:
        try:
            cover_tex = adapter.tailor_cover_letter(job, cover_template)
            cover_path = out / "cover.tex"
            cover_path.write_text(cover_tex, encoding="utf-8")
            compiler.compile_tex(cover_path)
        except Exception as e:
            (out / "cover_error.txt").write_text(f"{e}\n\n{traceback.format_exc()}", encoding="utf-8")
            print(f"[pipeline] cover letter failed: {e}")

    _write_form_data(out, job)
    _write_apply_md(out, job, base_label, rationale)
    return out, base_label


@click.group()
def cli() -> None:
    pass


@cli.command()
def init() -> None:
    """Create Supabase tables (idempotent)."""
    db.init_db()
    click.echo("OK — tables created/verified.")


@cli.command()
def check() -> None:
    """Verify env, latexmk, CV files."""
    errors: list[str] = []
    try:
        _ = settings.OPENROUTER_API_KEY
        click.echo("OPENROUTER_API_KEY: set")
    except Exception as e:
        errors.append(str(e))
        click.echo(f"OPENROUTER_API_KEY: MISSING ({e})")
    try:
        _ = settings.DATABASE_URL
        click.echo("DATABASE_URL: set")
    except Exception as e:
        errors.append(str(e))
        click.echo(f"DATABASE_URL: MISSING ({e})")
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
    if errors:
        sys.exit(1)


@cli.command()
@click.option("--source", "source_name", default=None, help="Single source to run; default = all.")
@click.option("--limit", "limit", default=None, type=int, help="Cap new jobs processed.")
@click.option("--max-pages", default=2, type=int, help="Listing pages to scan per source.")
@click.option("--no-notify", is_flag=True, help="Skip email/Telegram digest.")
def run(source_name: str | None, limit: int | None, max_pages: int, no_notify: bool) -> None:
    """Discover -> extract -> match -> adapt -> compile -> outbox -> tracker -> notify."""
    sources = (
        {source_name: ALL_SOURCES[source_name]} if source_name else ALL_SOURCES
    )

    new_count = 0
    ready_count = 0
    errors: list[str] = []
    highlights: list[str] = []
    cap = limit if limit is not None else settings.MAX_JOBS_PER_RUN

    for name, mod in sources.items():
        click.echo(f"\n=== discovering: {name} ===")
        try:
            pairs = mod.discover(max_pages=max_pages)
        except Exception as e:
            errors.append(f"{name}: discovery crashed: {e}")
            continue
        click.echo(f"{name}: {len(pairs)} candidate URLs")

        for external_id, url in pairs:
            if new_count >= cap:
                break
            if db.job_exists(name, external_id):
                continue

            click.echo(f" -> {external_id}")
            job = extract.extract_job(name, external_id, url)
            if job is None:
                continue

            job_id, was_new = db.upsert_job(job)
            if not was_new:
                continue
            new_count += 1

            db.upsert_application(
                Application(
                    job_id=job_id,
                    status=ApplicationStatus.discovered,
                )
            )

            try:
                result = _process_one(job)
            except Exception as e:
                errors.append(f"{name}/{external_id}: pipeline crashed: {e}")
                continue
            if result is None:
                continue
            outbox_dir, base_label = result

            db.upsert_application(
                Application(
                    job_id=job_id,
                    base_cv=base_label,
                    tailored_cv_path=str(outbox_dir / "cv.pdf"),
                    cover_letter_path=str(outbox_dir / "cover.pdf"),
                    outbox_dir=str(outbox_dir),
                    status=ApplicationStatus.ready,
                )
            )
            ready_count += 1
            highlights.append(f"{job.company} — {job.role} ({outbox_dir.name})")

        if new_count >= cap:
            click.echo(f"\n[run] hit MAX_JOBS_PER_RUN={cap}, stopping discovery")
            break

    excel_sync.export()
    click.echo(f"\nExcel synced: {settings.JOBS_XLSX}")

    sections: list[DigestSection] = [
        DigestSection(
            title="New jobs ready to review",
            body_md=f"**{ready_count}** new application packets built, **{new_count}** new jobs discovered total.",
            items=highlights[:10],
        )
    ]
    if errors:
        sections.append(DigestSection(title="Errors", body_md="", items=errors[:20]))

    if not no_notify:
        results = notify.digest(f"auto-pfe — {ready_count} new application(s)", sections)
        click.echo(f"Notify result: {results}")


@cli.command("sync-excel")
def sync_excel() -> None:
    path = excel_sync.export()
    click.echo(f"OK -> {path}")


@cli.command("from-excel")
def from_excel() -> None:
    n = excel_sync.reverse_sync()
    click.echo(f"OK — {n} rows synced from Excel back to DB.")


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
