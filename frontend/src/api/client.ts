import type {
  EmailDraft,
  EnrichmentResult,
  PipelineStatus,
  ProfessorDetail,
  ProfessorSummary,
  SettingsData,
  StudentProfile,
  TemplateType,
  USState,
  University,
} from '../types';

async function request<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, {
    headers: {
      'Content-Type': 'application/json',
      ...(init?.headers || {}),
    },
    ...init,
  });
  if (!res.ok) {
    let msg = `Request failed (${res.status})`;
    try {
      const err = await res.json();
      if (typeof err?.detail === 'string') {
        msg = err.detail;
      } else if (Array.isArray(err?.detail)) {
        msg = err.detail
          .map((item: { loc?: unknown[]; msg?: string }) => {
            const field = Array.isArray(item?.loc) ? String(item.loc[item.loc.length - 1] ?? '') : '';
            return field && item?.msg ? `${field}: ${item.msg}` : item?.msg || JSON.stringify(item);
          })
          .join('; ');
      } else if (err?.detail) {
        msg = JSON.stringify(err.detail);
      }
    } catch {
      // keep default message
    }
    throw new Error(msg);
  }
  return res.json() as Promise<T>;
}

export const api = {
  getStates: () => request<{ states: USState[] }>('/api/states'),

  searchUniversities: (q: string, state: string, opts?: { page?: number; fetchMore?: boolean; limit?: number }) => {
    const params = new URLSearchParams();
    if (q.trim()) params.set('q', q.trim());
    if (state) params.set('state', state);
    params.set('limit', String(opts?.limit ?? 500));
    if (opts?.page && opts.page > 1) params.set('page', String(opts.page));
    if (opts?.fetchMore) params.set('fetch_more', 'true');
    return request<{ universities: University[] }>(`/api/universities?${params.toString()}`);
  },

  discoverByUniversity: (
    universityId: number,
    opts: { sourceMode: string; keyword: string; likelyFacultyOnly: boolean }
  ) => {
    const params = new URLSearchParams({
      source_mode: opts.sourceMode,
      likely_faculty_only: String(opts.likelyFacultyOnly),
      limit: '50',
    });
    if (opts.keyword.trim()) params.set('keyword', opts.keyword.trim());
    return request<{
      university: University;
      professors: ProfessorSummary[];
      source_breakdown: { verified_cs_faculty: number; openalex_researchers: number };
    }>(`/api/discover/university/${universityId}?${params.toString()}`);
  },

  discoverByTopic: (opts: {
    topic: string;
    state: string;
    verifiedOnly: boolean;
    likelyFacultyOnly: boolean;
  }) => {
    const params = new URLSearchParams({
      topic: opts.topic.trim(),
      verified_only: String(opts.verifiedOnly),
      likely_faculty_only: String(opts.likelyFacultyOnly),
      limit: '50',
    });
    if (opts.state) params.set('state', opts.state);
    return request<{
      topic: string;
      professors: ProfessorSummary[];
      source_breakdown: { verified_cs_faculty: number; openalex_researchers: number };
    }>(`/api/discover/topic?${params.toString()}`);
  },

  syncCsRankings: () =>
    request<{ universities_synced: number; faculty_synced: number; synced_at: string }>(
      '/api/sync/csrankings',
      { method: 'POST' }
    ),

  getProfessor: (id: number) => request<ProfessorDetail>(`/api/professors/${id}`),

  updateProfessor: (id: number, payload: Record<string, unknown>) =>
    request<ProfessorDetail>(`/api/professors/${id}`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    }),

  enrichProfessor: (id: number) =>
    request<EnrichmentResult>(`/api/professors/${id}/enrich`, { method: 'POST' }),

  batchEnrich: (professorIds: number[]) =>
    request<{ results: EnrichmentResult[]; count: number }>('/api/professors/batch-enrich', {
      method: 'POST',
      body: JSON.stringify({ professor_ids: professorIds }),
    }),

  summarizeInterests: (id: number) =>
    request<{ interest_summary: string; mode: string }>(
      `/api/professors/${id}/summarize-interests`,
      { method: 'POST' }
    ),

  getPipeline: (status?: string, q?: string) => {
    const params = new URLSearchParams();
    if (status && status !== 'all') params.set('status', status);
    if (q && q.trim()) params.set('q', q.trim());
    return request<{
      professors: ProfessorSummary[];
      counts: Record<PipelineStatus, number>;
    }>(`/api/pipeline?${params.toString()}`);
  },

  generateDraft: (
    professorId: number,
    payload: {
      template_type: TemplateType;
      tone: 'professional' | 'concise' | 'enthusiastic';
      paper_ids: number[];
      use_gemini: boolean;
    }
  ) =>
    request<EmailDraft>(`/api/professors/${professorId}/drafts/generate`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  updateDraft: (draftId: number, subject: string, body: string) =>
    request<EmailDraft>(`/api/drafts/${draftId}`, {
      method: 'PUT',
      body: JSON.stringify({ subject, body }),
    }),

  getProfile: () => request<StudentProfile>('/api/profile'),

  saveProfile: (profile: Partial<StudentProfile>) =>
    request<StudentProfile>('/api/profile', {
      method: 'PUT',
      body: JSON.stringify(profile),
    }),

  getSettings: () => request<SettingsData>('/api/settings'),

  saveSettings: (payload: { openalex_api_key?: string | null; gemini_api_key?: string | null }) =>
    request<SettingsData>('/api/settings', {
      method: 'PUT',
      body: JSON.stringify(payload),
    }),

  testGeminiKey: () =>
    request<{ ok: boolean; message: string }>('/api/settings/test-gemini', {
      method: 'POST',
    }),

  clearCache: (allEntries: boolean) =>
    request<{ removed: number; cache_stats: SettingsData['cache_stats'] }>(
      `/api/cache?all_entries=${String(allEntries)}`,
      { method: 'DELETE' }
    ),
};
