"""Index of base CVs available for tailoring.

Only the three main CDI bases are registered. Specialized variants
(new_CDI_DataIA, presales, freelance, role-specific employer ones)
are intentionally excluded — they are already-tailored derivatives.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from shared.config import settings


@dataclass(frozen=True)
class BaseCV:
    label: str
    filename: str
    headline: str  # short pitch shown to the matcher LLM
    keywords: tuple[str, ...]

    @property
    def path(self) -> Path:
        return settings.CV_BASE_DIR / self.filename

    def read(self) -> str:
        return self.path.read_text(encoding="utf-8")


REGISTRY: dict[str, BaseCV] = {
    "ai": BaseCV(
        label="ai",
        filename="new_CDI_AI.tex",
        headline=(
            "Ingénieur Machine Learning & IA Générative — conception, optimisation et mise "
            "en production d'architectures IA générative (LLMs, RAG) et de modèles prédictifs."
        ),
        keywords=(
            "machine learning", "deep learning", "ml", "ai", "ia", "llm", "rag",
            "generative ai", "nlp", "computer vision", "mlops", "pytorch", "tensorflow",
            "transformer", "modèle", "ingénieur ia", "ml engineer",
        ),
    ),
    "data_eng": BaseCV(
        label="data_eng",
        filename="new_CDI_DataEng.tex",
        headline=(
            "Data Engineer — pipelines de données, ingestion, transformation, orchestration "
            "et plateformes cloud."
        ),
        keywords=(
            "data engineer", "data engineering", "etl", "elt", "pipeline", "airflow",
            "spark", "databricks", "snowflake", "kafka", "dbt", "warehouse", "lakehouse",
            "ingestion", "azure data", "aws data", "gcp", "bigquery",
        ),
    ),
    "analytics": BaseCV(
        label="analytics",
        filename="new_CDI_Analytics.tex",
        headline=(
            "Data Analyst / Analytics Engineer — exploration, modélisation analytique, "
            "reporting et dashboards pour décisions métier."
        ),
        keywords=(
            "data analyst", "analytics", "business intelligence", "bi", "power bi",
            "tableau", "looker", "sql", "reporting", "dashboard", "kpi", "métier",
            "decisional", "decisionnel", "analyse de données",
        ),
    ),
}


def all_cvs() -> list[BaseCV]:
    return list(REGISTRY.values())


def get(label: str) -> BaseCV:
    return REGISTRY[label]


def missing_files() -> list[str]:
    """Return labels whose .tex file is not found on disk — pipeline check."""
    return [c.label for c in REGISTRY.values() if not c.path.exists()]
