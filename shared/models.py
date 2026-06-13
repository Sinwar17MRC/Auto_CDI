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
    discovered = "discovered"           # just scraped
    approved = "approved"               # shortlist OK'd; tailor stage will pick up
    ready = "ready"                     # CV + cover compiled
    awaiting_confirmation = "awaiting_confirmation"   # sent to Telegram for review
    email_drafted = "email_drafted"     # Gmail draft created; user needs to send
    submitted = "submitted"             # user sent the email / clicked apply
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
    confirmation_msg_id: Optional[int] = None
    recruiter_email: str = ""
    email_subject: str = ""
    email_body: str = ""
    gmail_draft_id: str = ""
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
