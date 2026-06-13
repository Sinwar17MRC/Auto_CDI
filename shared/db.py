from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

import psycopg
from psycopg.rows import dict_row

from .config import settings
from .models import Application, JobPosting

SCHEMA_PATH = Path(__file__).resolve().parent / "schema.sql"


@contextmanager
def connect() -> Iterator[psycopg.Connection]:
    with psycopg.connect(settings.DATABASE_URL, row_factory=dict_row) as conn:
        yield conn


def init_db() -> None:
    sql = SCHEMA_PATH.read_text(encoding="utf-8")
    with connect() as conn, conn.cursor() as cur:
        cur.execute(sql)
        conn.commit()


def upsert_job(job: JobPosting) -> tuple[int, bool]:
    """Insert or update a job by (source, external_id). Returns (job_id, was_new)."""
    with connect() as conn, conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO jobs (
                source, external_id, url, company, role, location,
                contract_type, seniority, salary, language,
                jd_text, jd_summary, apply_url, closes_at, discovered_at
            ) VALUES (
                %(source)s, %(external_id)s, %(url)s, %(company)s, %(role)s, %(location)s,
                %(contract_type)s, %(seniority)s, %(salary)s, %(language)s,
                %(jd_text)s, %(jd_summary)s, %(apply_url)s, %(closes_at)s, %(discovered_at)s
            )
            ON CONFLICT (source, external_id) DO UPDATE SET
                url = EXCLUDED.url,
                jd_summary = COALESCE(NULLIF(EXCLUDED.jd_summary,''), jobs.jd_summary)
            RETURNING id, (xmax = 0) AS was_new
            """,
            job.model_dump(mode="json"),
        )
        row = cur.fetchone()
        conn.commit()
        return int(row["id"]), bool(row["was_new"])


def upsert_application(app: Application) -> int:
    with connect() as conn, conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO applications (
                job_id, base_cv, tailored_cv_path, cover_letter_path,
                outbox_dir, status, applied_at, follow_up_at, response_at, notes
            ) VALUES (
                %(job_id)s, %(base_cv)s, %(tailored_cv_path)s, %(cover_letter_path)s,
                %(outbox_dir)s, %(status)s, %(applied_at)s, %(follow_up_at)s, %(response_at)s, %(notes)s
            )
            ON CONFLICT (job_id) DO UPDATE SET
                base_cv = EXCLUDED.base_cv,
                tailored_cv_path = EXCLUDED.tailored_cv_path,
                cover_letter_path = EXCLUDED.cover_letter_path,
                outbox_dir = EXCLUDED.outbox_dir,
                status = EXCLUDED.status,
                notes = EXCLUDED.notes
            RETURNING id
            """,
            app.model_dump(mode="json"),
        )
        row = cur.fetchone()
        conn.commit()
        return int(row["id"])


def list_active_view() -> list[dict[str, Any]]:
    """All jobs + their application row, joined, sorted newest first."""
    with connect() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT j.id AS job_id, j.source, j.company, j.role, j.location,
                   j.contract_type, j.seniority, j.salary, j.url, j.apply_url,
                   j.jd_summary, j.closes_at, j.discovered_at,
                   a.base_cv, a.outbox_dir, a.status, a.applied_at,
                   a.follow_up_at, a.response_at, a.notes
            FROM jobs j
            LEFT JOIN applications a ON a.job_id = j.id
            ORDER BY j.discovered_at DESC
            """
        )
        return list(cur.fetchall())


def update_application_from_excel(job_id: int, status: str, notes: str) -> None:
    with connect() as conn, conn.cursor() as cur:
        cur.execute(
            """
            UPDATE applications
               SET status = %s,
                   notes = %s,
                   applied_at = CASE
                       WHEN %s = 'submitted' AND applied_at IS NULL THEN NOW()
                       ELSE applied_at
                   END,
                   response_at = CASE
                       WHEN %s IN ('rejected','offer','interviewing') AND response_at IS NULL THEN NOW()
                       ELSE response_at
                   END
             WHERE job_id = %s
            """,
            (status, notes, status, status, job_id),
        )
        conn.commit()


def save_raw_snapshot(source: str, url: str, body: str) -> None:
    with connect() as conn, conn.cursor() as cur:
        cur.execute(
            "INSERT INTO raw_snapshots (source, url, body) VALUES (%s, %s, %s)",
            (source, url, body[:1_000_000]),
        )
        conn.commit()


def job_exists(source: str, external_id: str) -> bool:
    with connect() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT 1 FROM jobs WHERE source = %s AND external_id = %s",
            (source, external_id),
        )
        return cur.fetchone() is not None
