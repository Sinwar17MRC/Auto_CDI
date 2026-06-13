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
                jd_text, jd_summary, apply_url, closes_at,
                fit_score, fit_reason, discovered_at
            ) VALUES (
                %(source)s, %(external_id)s, %(url)s, %(company)s, %(role)s, %(location)s,
                %(contract_type)s, %(seniority)s, %(salary)s, %(language)s,
                %(jd_text)s, %(jd_summary)s, %(apply_url)s, %(closes_at)s,
                %(fit_score)s, %(fit_reason)s, %(discovered_at)s
            )
            ON CONFLICT (source, external_id) DO UPDATE SET
                url = EXCLUDED.url,
                jd_summary = COALESCE(NULLIF(EXCLUDED.jd_summary,''), jobs.jd_summary),
                fit_score = GREATEST(EXCLUDED.fit_score, jobs.fit_score),
                fit_reason = COALESCE(NULLIF(EXCLUDED.fit_reason,''), jobs.fit_reason)
            RETURNING id, (xmax = 0) AS was_new
            """,
            job.model_dump(mode="json"),
        )
        row = cur.fetchone()
        conn.commit()
        return int(row["id"]), bool(row["was_new"])


def set_shortlist_msg(job_id: int, msg_id: int) -> None:
    with connect() as conn, conn.cursor() as cur:
        cur.execute("UPDATE jobs SET shortlist_msg_id = %s WHERE id = %s", (msg_id, job_id))
        conn.commit()


def get_state(key: str, default: str = "") -> str:
    with connect() as conn, conn.cursor() as cur:
        cur.execute("SELECT value FROM state WHERE key = %s", (key,))
        row = cur.fetchone()
        return row["value"] if row else default


def set_state(key: str, value: str) -> None:
    with connect() as conn, conn.cursor() as cur:
        cur.execute(
            "INSERT INTO state (key, value) VALUES (%s, %s) "
            "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value",
            (key, value),
        )
        conn.commit()


def list_pending_tailoring(limit: int = 20) -> list[dict[str, Any]]:
    """Approved jobs whose application is not yet 'ready'."""
    with connect() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT j.*, a.status
              FROM jobs j
              JOIN applications a ON a.job_id = j.id
             WHERE a.status = 'approved'
             ORDER BY j.fit_score DESC, j.discovered_at DESC
             LIMIT %s
            """,
            (limit,),
        )
        return list(cur.fetchall())


def list_new_for_shortlist(limit: int = 30) -> list[dict[str, Any]]:
    """Discovered jobs (not yet approved/skipped) sorted by fit, for the shortlist notification."""
    with connect() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT j.*, a.status
              FROM jobs j
              JOIN applications a ON a.job_id = j.id
             WHERE a.status = 'discovered'
             ORDER BY j.fit_score DESC, j.discovered_at DESC
             LIMIT %s
            """,
            (limit,),
        )
        return list(cur.fetchall())


def set_application_status_by_job_id(job_id: int, status: str) -> bool:
    with connect() as conn, conn.cursor() as cur:
        cur.execute(
            "UPDATE applications SET status = %s WHERE job_id = %s",
            (status, job_id),
        )
        conn.commit()
        return cur.rowcount > 0


def upsert_application(app: Application) -> int:
    with connect() as conn, conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO applications (
                job_id, base_cv, tailored_cv_path, cover_letter_path,
                outbox_dir, status, confirmation_msg_id,
                recruiter_email, email_subject, email_body, gmail_draft_id,
                applied_at, follow_up_at, response_at, notes
            ) VALUES (
                %(job_id)s, %(base_cv)s, %(tailored_cv_path)s, %(cover_letter_path)s,
                %(outbox_dir)s, %(status)s, %(confirmation_msg_id)s,
                %(recruiter_email)s, %(email_subject)s, %(email_body)s, %(gmail_draft_id)s,
                %(applied_at)s, %(follow_up_at)s, %(response_at)s, %(notes)s
            )
            ON CONFLICT (job_id) DO UPDATE SET
                base_cv = COALESCE(NULLIF(EXCLUDED.base_cv,''), applications.base_cv),
                tailored_cv_path = COALESCE(NULLIF(EXCLUDED.tailored_cv_path,''), applications.tailored_cv_path),
                cover_letter_path = COALESCE(NULLIF(EXCLUDED.cover_letter_path,''), applications.cover_letter_path),
                outbox_dir = COALESCE(NULLIF(EXCLUDED.outbox_dir,''), applications.outbox_dir),
                status = EXCLUDED.status,
                confirmation_msg_id = COALESCE(EXCLUDED.confirmation_msg_id, applications.confirmation_msg_id),
                recruiter_email = COALESCE(NULLIF(EXCLUDED.recruiter_email,''), applications.recruiter_email),
                email_subject = COALESCE(NULLIF(EXCLUDED.email_subject,''), applications.email_subject),
                email_body = COALESCE(NULLIF(EXCLUDED.email_body,''), applications.email_body),
                gmail_draft_id = COALESCE(NULLIF(EXCLUDED.gmail_draft_id,''), applications.gmail_draft_id),
                notes = EXCLUDED.notes
            RETURNING id
            """,
            app.model_dump(mode="json"),
        )
        row = cur.fetchone()
        conn.commit()
        return int(row["id"])


def list_ready_for_confirmation(limit: int = 10) -> list[dict[str, Any]]:
    """Jobs whose CV+cover are compiled but not yet sent to Telegram for confirmation."""
    with connect() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT j.*, a.outbox_dir, a.tailored_cv_path, a.cover_letter_path
              FROM jobs j
              JOIN applications a ON a.job_id = j.id
             WHERE a.status = 'ready'
             ORDER BY j.fit_score DESC
             LIMIT %s
            """,
            (limit,),
        )
        return list(cur.fetchall())


def get_job_and_application(job_id: int) -> dict[str, Any] | None:
    """Single job + application row, used by callback handlers."""
    with connect() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT j.*, a.outbox_dir, a.tailored_cv_path, a.cover_letter_path,
                   a.recruiter_email, a.gmail_draft_id, a.status,
                   a.confirmation_msg_id, a.base_cv
              FROM jobs j
              JOIN applications a ON a.job_id = j.id
             WHERE j.id = %s
            """,
            (job_id,),
        )
        return cur.fetchone()


def set_confirmation_msg(job_id: int, msg_id: int) -> None:
    with connect() as conn, conn.cursor() as cur:
        cur.execute(
            "UPDATE applications SET confirmation_msg_id = %s WHERE job_id = %s",
            (msg_id, job_id),
        )
        conn.commit()


def save_email_draft(
    job_id: int,
    *,
    subject: str,
    body: str,
    recruiter_email: str,
    gmail_draft_id: str,
) -> None:
    with connect() as conn, conn.cursor() as cur:
        cur.execute(
            """
            UPDATE applications
               SET status = 'email_drafted',
                   email_subject = %s,
                   email_body = %s,
                   recruiter_email = %s,
                   gmail_draft_id = %s
             WHERE job_id = %s
            """,
            (subject, body, recruiter_email, gmail_draft_id, job_id),
        )
        conn.commit()


def status_counts() -> dict[str, int]:
    with connect() as conn, conn.cursor() as cur:
        cur.execute("SELECT status, COUNT(*) AS n FROM applications GROUP BY status")
        return {row["status"]: int(row["n"]) for row in cur.fetchall()}


def recent_applications(limit: int = 10) -> list[dict[str, Any]]:
    with connect() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT j.company, j.role, a.status, a.applied_at, a.response_at
              FROM applications a
              JOIN jobs j ON j.id = a.job_id
             WHERE a.status IN ('email_drafted','submitted','interviewing','rejected','offer')
             ORDER BY COALESCE(a.applied_at, j.discovered_at) DESC
             LIMIT %s
            """,
            (limit,),
        )
        return list(cur.fetchall())


def list_active_view() -> list[dict[str, Any]]:
    """All jobs + their application row, joined, sorted newest first."""
    with connect() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT j.id AS job_id, j.source, j.company, j.role, j.location,
                   j.contract_type, j.seniority, j.salary, j.url, j.apply_url,
                   j.jd_summary, j.closes_at, j.discovered_at,
                   j.fit_score, j.fit_reason,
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
