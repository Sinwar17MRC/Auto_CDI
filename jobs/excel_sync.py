"""Two-way bridge between Postgres and data/jobs.xlsx."""
from __future__ import annotations

from datetime import date, datetime
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from shared import db
from shared.config import settings

COLUMNS = [
    ("job_id", 8),
    ("fit_score", 6),
    ("status", 14),
    ("source", 14),
    ("company", 24),
    ("role", 32),
    ("location", 18),
    ("contract_type", 12),
    ("seniority", 10),
    ("discovered_at", 16),
    ("closes_at", 12),
    ("url", 40),
    ("apply_url", 40),
    ("base_cv", 12),
    ("outbox_dir", 36),
    ("applied_at", 16),
    ("follow_up_at", 12),
    ("response_at", 16),
    ("fit_reason", 40),
    ("jd_summary", 60),
    ("notes", 30),
]

# Cells the user edits — read back by from_excel.
EDITABLE = {"status", "notes"}


def _fmt(v) -> str:
    if v is None:
        return ""
    if isinstance(v, (datetime,)):
        return v.strftime("%Y-%m-%d %H:%M")
    if isinstance(v, date):
        return v.strftime("%Y-%m-%d")
    return str(v)


def export() -> Path:
    settings.DATA_DIR.mkdir(parents=True, exist_ok=True)
    rows = db.list_active_view()
    wb = Workbook()
    ws = wb.active
    ws.title = "jobs"

    header_font = Font(bold=True, color="FFFFFF")
    header_fill = PatternFill("solid", fgColor="1B3A6B")
    for col_idx, (name, width) in enumerate(COLUMNS, start=1):
        c = ws.cell(row=1, column=col_idx, value=name)
        c.font = header_font
        c.fill = header_fill
        c.alignment = Alignment(vertical="center")
        ws.column_dimensions[get_column_letter(col_idx)].width = width
    ws.freeze_panes = "A2"

    for r, row in enumerate(rows, start=2):
        for col_idx, (name, _) in enumerate(COLUMNS, start=1):
            ws.cell(row=r, column=col_idx, value=_fmt(row.get(name)))

    wb.save(settings.JOBS_XLSX)
    return settings.JOBS_XLSX


def reverse_sync() -> int:
    """Read status/notes from jobs.xlsx and push back into Postgres. Returns rows updated."""
    if not settings.JOBS_XLSX.exists():
        print("[excel] no jobs.xlsx yet; nothing to sync")
        return 0
    wb = load_workbook(settings.JOBS_XLSX)
    ws = wb["jobs"]
    headers = [ws.cell(row=1, column=i + 1).value for i in range(len(COLUMNS))]
    idx_job = headers.index("job_id")
    idx_status = headers.index("status")
    idx_notes = headers.index("notes")

    updated = 0
    for row in ws.iter_rows(min_row=2, values_only=True):
        try:
            job_id = int(row[idx_job])
        except (TypeError, ValueError):
            continue
        status = (row[idx_status] or "").strip().lower() or "discovered"
        notes = row[idx_notes] or ""
        db.update_application_from_excel(job_id, status, str(notes))
        updated += 1
    return updated
