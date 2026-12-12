export type PipelineStatus =
  | 'new'
  | 'shortlisted'
  | 'drafted'
  | 'sent'
  | 'replied'
  | 'archived';

export type TemplateType =
  | 'funded_phd_ms'
  | 'research_assistantship'
  | 'fellowship_supervision'
  | 'follow_up';

export interface USState {
  code: string;
  name: string;
}

export interface University {
  id: number;
  openalex_id?: string | null;
  ror?: string | null;
  csrankings_name?: string | null;
  name: string;
  state?: string | null;
  city?: string | null;
  homepage_url?: string | null;
  works_count: number;
  has_verified_cs_roster: boolean;
  verified_faculty_count?: number;
}

export interface Paper {
  id: number;
  professor_id: number;
  openalex_work_id?: string | null;
  doi?: string | null;
  title: string;
  year?: number | null;
  venue?: string | null;
  cited_by_count: number;
  abstract: string;
  topics: string[];
  url?: string | null;
}

export interface FallbackSearchLinks {
  google_scholar: string;
  linkedin: string;
  university_directory: string;
}

export interface EmailDraft {
  id: number;
  professor_id: number;
  template_type: TemplateType | string;
  tone: string;
  paper_ids: number[];
  subject: string;
  body: string;
  generation_mode: string;
  gmail_url: string;
  mailto_url: string;
  created_at: string;
  updated_at: string;
}

export interface ProfessorSummary {
  id: number;
  source_type: string;
  openalex_id?: string | null;
  university_id?: number | null;
  university_name?: string | null;
  university_state?: string | null;
  name: string;
  department?: string | null;
  title?: string | null;
  orcid?: string | null;
  scholar_id?: string | null;
  scholar_url?: string | null;
  linkedin_url?: string | null;
  homepage_url?: string | null;
  email?: string | null;
  phone_office?: string | null;
  works_count: number;
  cited_by_count: number;
  topics: { name: string; count: number }[];
  interest_summary?: string | null;
  pipeline_status: PipelineStatus;
  notes: string;
  follow_up_date?: string | null;
  last_enriched_at?: string | null;
  updated_at?: string | null;
}

export interface ProfessorDetail extends ProfessorSummary {
  provenance: Record<string, { source: string; url?: string | null }>;
  papers: Paper[];
  drafts: EmailDraft[];
  fallback_links: FallbackSearchLinks;
  hydration_warning?: string | null;
}

export interface EnrichmentStep {
  step: string;
  status: 'ok' | 'skipped' | 'warning' | 'error';
  detail: string;
}

export interface EnrichmentResult {
  professor: ProfessorDetail;
  steps: EnrichmentStep[];
}

export interface StudentProfile {
  full_name: string;
  email: string;
  current_institution: string;
  current_degree: string;
  gpa: string;
  target_degree: string;
  target_term: string;
  research_interests: string;
  skills: string;
  projects_summary: string;
  cv_url: string;
  github_url: string;
  linkedin_url: string;
  portfolio_url: string;
  updated_at?: string | null;
}

export interface SettingsData {
  has_openalex_key: boolean;
  openalex_key_preview?: string | null;
  has_gemini_key: boolean;
  gemini_key_preview?: string | null;
  openalex_budget: {
    limit?: string;
    remaining?: string;
    credits_used?: string;
    reset?: string;
  };
  csrankings_universities_count: number;
  csrankings_faculty_count: number;
  csrankings_last_synced?: string | null;
  cache_stats: {
    total_entries: number;
    active_entries: number;
    expired_entries: number;
  };
}
