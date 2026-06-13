"""Pick the best base CV for a given JD."""
from __future__ import annotations

from shared import llm
from shared.models import JobPosting

from . import cv_registry


def _heuristic_score(job: JobPosting) -> dict[str, int]:
    """Cheap keyword overlap score — used as a tiebreaker / fallback."""
    text = " ".join([job.role, job.jd_summary, job.jd_text]).lower()
    scores = {}
    for cv in cv_registry.all_cvs():
        scores[cv.label] = sum(1 for kw in cv.keywords if kw in text)
    return scores


def pick_base_cv(job: JobPosting) -> tuple[str, str]:
    """Return (label, rationale) of the best base CV for this job."""
    cvs = cv_registry.all_cvs()
    options_block = "\n".join(f"- {cv.label}: {cv.headline}" for cv in cvs)
    user = (
        f"Choisis le CV de base le plus adapté à cette offre.\n\n"
        f"OPTIONS:\n{options_block}\n\n"
        f"OFFRE:\nIntitulé: {job.role}\n"
        f"Entreprise: {job.company}\n"
        f"Résumé: {job.jd_summary}\n\n"
        f"Description:\n{job.jd_text[:2500]}\n\n"
        f"Réponds en JSON: {{\"label\": \"ai|data_eng|analytics\", \"rationale\": \"...\"}}"
    )
    try:
        data = llm.chat_json(
            [
                {"role": "system", "content": "Tu sélectionnes le CV le plus pertinent pour une offre. Réponds en JSON strict."},
                {"role": "user", "content": user},
            ],
            task=llm.TASK_DISCOVER,
            max_tokens=500,
        )
        label = str(data.get("label", "")).strip().lower()
        if label in cv_registry.REGISTRY:
            return label, str(data.get("rationale", "")).strip()
    except Exception as e:
        print(f"[matcher] LLM failed, falling back to heuristic: {e}")

    scores = _heuristic_score(job)
    label = max(scores, key=scores.get)
    return label, f"heuristic fallback, keyword scores: {scores}"
