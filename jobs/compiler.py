"""Wrapper around latexmk to compile .tex -> .pdf."""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path


class LatexmkMissingError(RuntimeError):
    pass


class LatexCompileError(RuntimeError):
    pass


def ensure_latexmk() -> None:
    if shutil.which("latexmk") is None:
        raise LatexmkMissingError(
            "latexmk not found on PATH. Install MiKTeX (winget install MiKTeX.MiKTeX) "
            "and ensure latexmk.exe is on PATH."
        )


def compile_tex(tex_path: Path) -> Path:
    """Compile .tex with latexmk. Returns the resulting PDF path."""
    ensure_latexmk()
    workdir = tex_path.parent
    proc = subprocess.run(
        [
            "latexmk",
            "-pdf",
            "-interaction=nonstopmode",
            "-halt-on-error",
            "-file-line-error",
            str(tex_path.name),
        ],
        cwd=workdir,
        capture_output=True,
        text=True,
        timeout=180,
    )
    pdf = tex_path.with_suffix(".pdf")
    if proc.returncode != 0 or not pdf.exists():
        log_path = tex_path.with_suffix(".log")
        log_tail = log_path.read_text(encoding="utf-8", errors="ignore")[-3000:] if log_path.exists() else ""
        raise LatexCompileError(
            f"latexmk failed for {tex_path.name}\n"
            f"stderr: {proc.stderr[-1500:]}\n"
            f"log tail: {log_tail}"
        )
    # Clean aux files in-place.
    subprocess.run(["latexmk", "-c", str(tex_path.name)], cwd=workdir, capture_output=True)
    return pdf
