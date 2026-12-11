from __future__ import annotations

from typing import Any, Literal
from pydantic import BaseModel, Field

PipelineStatus = Literal["new", "shortlisted", "drafted", "sent", "replied", "archived"]
TemplateType = Literal[
    "funded_phd_ms",
    "research_assistantship",
    "fellowship_supervision",
    "follow_up",
]


class UniversityOut(BaseModel):
    id: int
    openalex_id: str | None = None
    ror: str | None = None
    csrankings_name: str | None = None
    name: str
    state: str | None = None
    city: str | None = None
    homepage_url: str | None = None
    works_count: int = 0
    has_verified_cs_roster: bool = False
    verified_faculty_count: int = 0


class PaperOut(BaseModel):
    id: int
    professor_id: int
    openalex_work_id: str | None = None
    doi: str | None = None
    title: str
    year: int | None = None
    venue: str | None = None
    cited_by_count: int = 0
    abstract: str = ""
    topics: list[str] = Field(default_factory=list)
    url: str | None = None


class FallbackSearchLinks(BaseModel):
    google_scholar: str
    linkedin: str
    university_directory: str


class DraftOut(BaseModel):
    id: int
    professor_id: int
    template_type: str
    tone: str = "professional"
    paper_ids: list[int] = Field(default_factory=list)
    subject: str
    body: str
    generation_mode: str = "template"
    gmail_url: str = ""
    mailto_url: str = ""
    created_at: str
    updated_at: str


class ProfessorSummary(BaseModel):
    id: int
    source_type: str
    openalex_id: str | None = None
    university_id: int | None = None
    university_name: str | None = None
    university_state: str | None = None
    name: str
    department: str | None = None
    title: str | None = None
    orcid: str | None = None
    scholar_id: str | None = None
    scholar_url: str | None = None
    linkedin_url: str | None = None
    homepage_url: str | None = None
    email: str | None = None
    phone_office: str | None = None
    works_count: int = 0
    cited_by_count: int = 0
    topics: list[dict[str, Any]] = Field(default_factory=list)
    interest_summary: str | None = None
    pipeline_status: PipelineStatus = "new"
    notes: str = ""
    follow_up_date: str | None = None
    last_enriched_at: str | None = None
    updated_at: str | None = None


class ProfessorDetail(ProfessorSummary):
    provenance: dict[str, Any] = Field(default_factory=dict)
    papers: list[PaperOut] = Field(default_factory=list)
    drafts: list[DraftOut] = Field(default_factory=list)
    fallback_links: FallbackSearchLinks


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


class EnrichmentStep(BaseModel):
    step: str
    status: Literal["ok", "skipped", "warning", "error"]
    detail: str


class EnrichmentResult(BaseModel):
    professor: ProfessorDetail
    steps: list[EnrichmentStep] = Field(default_factory=list)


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
    paper_ids: list[int] = Field(default_factory=list)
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
