from __future__ import annotations

from typing import Any, Literal
from urllib.parse import urlparse
from pydantic import BaseModel, Field, field_validator

PipelineStatus = Literal["new", "shortlisted", "drafted", "sent", "replied", "archived"]
TemplateType = Literal[
    "funded_phd_ms",
    "research_assistantship",
    "fellowship_supervision",
    "follow_up",
]


class ProfessorManualUpdate(BaseModel):
    department: str | None = None
    title: str | None = None
    orcid: str | None = None
    scholar_id: str | None = None
    scholar_url: str | None = None
    linkedin_url: str | None = None
    homepage_url: str | None = None
    email: str | None = None
    phone_office: str | None = None
    interest_summary: str | None = None
    pipeline_status: PipelineStatus | None = None
    notes: str | None = None
    follow_up_date: str | None = None

    @field_validator("scholar_url", "linkedin_url", "homepage_url")
    @classmethod
    def validate_http_url(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            return ""
        parsed = urlparse(cleaned)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise ValueError("URL must start with http:// or https:// and include a hostname.")
        return cleaned


class BatchEnrichRequest(BaseModel):
    professor_ids: list[int]


class StudentProfile(BaseModel):
    full_name: str = ""
    email: str = ""
    current_institution: str = ""
    current_degree: str = ""
    gpa: str = ""
    target_degree: str = ""
    target_term: str = ""
    research_interests: str = ""
    skills: str = ""
    projects_summary: str = ""
    cv_url: str = ""
    github_url: str = ""
    linkedin_url: str = ""
    portfolio_url: str = ""
    updated_at: str | None = None


class DraftRequest(BaseModel):
    template_type: TemplateType = "funded_phd_ms"
    tone: Literal["professional", "concise", "enthusiastic"] = "professional"
    paper_ids: list[int] | None = None
    use_gemini: bool = False


class DraftUpdateRequest(BaseModel):
    subject: str
    body: str


class SettingsOut(BaseModel):
    has_openalex_key: bool = False
    openalex_key_preview: str | None = None
    has_gemini_key: bool = False
    gemini_key_preview: str | None = None
    openalex_budget: dict[str, Any] = Field(default_factory=dict)
    csrankings_universities_count: int = 0
    csrankings_faculty_count: int = 0
    csrankings_last_synced: str | None = None
    cache_stats: dict[str, int] = Field(default_factory=dict)


class SettingsUpdate(BaseModel):
    openalex_api_key: str | None = None
    gemini_api_key: str | None = None
