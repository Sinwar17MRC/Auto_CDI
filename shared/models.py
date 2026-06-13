from __future__ import annotations

from datetime import date, datetime
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field


class JobPosting(BaseModel):
    """Normalized job posting extracted from a source detail page."""

    source: str
    external_id: str
    url: str
    company: str = ""
    role: str = ""
    location: str = ""
    contract_type: str = ""  # CDI, CDD, Stage, Freelance, ...
    seniority: str = ""  # junior, mid, senior, ...
    salary: str = ""
    language: str = "fr"
    jd_text: str = ""
    jd_summary: str = ""
    apply_url: str = ""
    closes_at: Optional[date] = None
    fit_score: int = 0       # 1..5; 0 = unscored
    fit_reason: str = ""
    discovered_at: datetime = Field(default_factory=datetime.utcnow)


class ApplicationStatus(str, Enum):
    discovered = "discovered"
    approved = "approved"          # user has green-lit; tailor stage will pick up
    ready = "ready"
    submitted = "submitted"
    interviewing = "interviewing"
    rejected = "rejected"
    offer = "offer"
    passed = "passed"


class Application(BaseModel):
    job_id: int
    base_cv: str = ""
    tailored_cv_path: str = ""
    cover_letter_path: str = ""
    outbox_dir: str = ""
    status: ApplicationStatus = ApplicationStatus.discovered
    applied_at: Optional[datetime] = None
    follow_up_at: Optional[date] = None
    response_at: Optional[datetime] = None
    notes: str = ""


class CVProfile(BaseModel):
    """One indexed base CV."""

    filename: str
    path: str
    role_label: str  # "ai", "data_eng", "analytics"
    language: str = "fr"
    summary: str = ""  # 1-paragraph role pitch derived from the .tex
