import React, { useEffect, useState } from 'react';
import {
  BookOpen,
  ExternalLink,
  Mail,
  Save,
  Sparkles,
  X,
} from 'lucide-react';
import { api } from '../api/client';
import type { EnrichmentStep, PipelineStatus, ProfessorDetail } from '../types';

interface ProfessorDrawerProps {
  professorId: number | null;
  hasGeminiKey: boolean;
  onClose: () => void;
  onDraftEmail: (professorId: number, selectedPaperIds: number[]) => void;
  onError: (msg: string) => void;
}

const STATUS_OPTIONS: PipelineStatus[] = [
  'new',
  'shortlisted',
  'drafted',
  'sent',
  'replied',
  'archived',
];

function safeHttpUrl(url?: string | null): string | null {
  if (!url) return null;
  try {
    const parsed = new URL(url.trim());
    return parsed.protocol === 'http:' || parsed.protocol === 'https:' ? parsed.href : null;
  } catch {
    return null;
  }
}

export const ProfessorDrawer: React.FC<ProfessorDrawerProps> = ({
  professorId,
  hasGeminiKey,
  onClose,
  onDraftEmail,
  onError,
}) => {
  const [detail, setDetail] = useState<ProfessorDetail | null>(null);
  const [loading, setLoading] = useState(false);
  const [enriching, setEnriching] = useState(false);
  const [saving, setSaving] = useState(false);
  const [summarizing, setSummarizing] = useState(false);
  const [steps, setSteps] = useState<EnrichmentStep[]>([]);
  const [selectedPaperIds, setSelectedPaperIds] = useState<number[]>([]);
  const [expandedPaperId, setExpandedPaperId] = useState<number | null>(null);

  const [form, setForm] = useState({
    email: '',
    phone_office: '',
    homepage_url: '',
    orcid: '',
    scholar_id: '',
    linkedin_url: '',
    department: '',
    title: '',
    pipeline_status: 'new' as PipelineStatus,
    notes: '',
  });

  useEffect(() => {
    if (professorId === null) return;
    setLoading(true);
    setSteps([]);
    api
      .getProfessor(professorId)
      .then((d) => {
        setDetail(d);
        setSelectedPaperIds(d.papers.slice(0, 2).map((p) => p.id));
        setForm({
          email: d.email || '',
          phone_office: d.phone_office || '',
          homepage_url: d.homepage_url || '',
          orcid: d.orcid || '',
          scholar_id: d.scholar_id || '',
          linkedin_url: d.linkedin_url || '',
          department: d.department || '',
          title: d.title || '',
          pipeline_status: d.pipeline_status,
          notes: d.notes || '',
        });
      })
      .catch((err) => onError(err instanceof Error ? err.message : 'Failed to load professor'))
      .finally(() => setLoading(false));
  }, [professorId, onError]);

  if (professorId === null) return null;

  const handleSave = async () => {
    if (!detail) return;
    setSaving(true);
    try {
      const diff: Record<string, unknown> = {};
      const initial: Record<string, string> = {
        email: detail.email || '',
        phone_office: detail.phone_office || '',
        homepage_url: detail.homepage_url || '',
        orcid: detail.orcid || '',
        scholar_id: detail.scholar_id || '',
        linkedin_url: detail.linkedin_url || '',
        department: detail.department || '',
        title: detail.title || '',
        pipeline_status: detail.pipeline_status,
        notes: detail.notes || '',
      };
      for (const [k, v] of Object.entries(form)) {
        if (v !== initial[k]) {
          diff[k] = v;
        }
      }
      const updated =
        Object.keys(diff).length > 0
          ? await api.updateProfessor(professorId, diff)
          : detail;
      setDetail(updated);
    } catch (err) {
      onError(err instanceof Error ? err.message : 'Failed to save edits');
    } finally {
      setSaving(false);
    }
  };

  const handleEnrich = async () => {
    setEnriching(true);
    try {
      const res = await api.enrichProfessor(professorId);
      setDetail(res.professor);
      setSteps(res.steps);
      setSelectedPaperIds((prev) =>
        prev.length ? prev : res.professor.papers.slice(0, 2).map((p) => p.id)
      );
      setForm({
        email: res.professor.email || '',
        phone_office: res.professor.phone_office || '',
        homepage_url: res.professor.homepage_url || '',
        orcid: res.professor.orcid || '',
        scholar_id: res.professor.scholar_id || '',
        linkedin_url: res.professor.linkedin_url || '',
        department: res.professor.department || '',
        title: res.professor.title || '',
        pipeline_status: res.professor.pipeline_status,
        notes: res.professor.notes || '',
      });
    } catch (err) {
      onError(err instanceof Error ? err.message : 'Enrichment failed');
    } finally {
      setEnriching(false);
    }
  };

  const handleRefreshSummary = async () => {
    setSummarizing(true);
    try {
      const res = await api.summarizeInterests(professorId);
      setDetail((prev) => (prev ? { ...prev, interest_summary: res.interest_summary } : prev));
    } catch (err) {
      onError(err instanceof Error ? err.message : 'Failed to summarize interests');
    } finally {
      setSummarizing(false);
    }
  };

  const provenanceBadge = (field: string) => {
    const src = detail?.provenance?.[field]?.source;
    if (!src) return null;
    const labelMap: Record<string, string> = {
      csrankings: 'CSRankings',
      verified_orcid: 'ORCID',
      scraped_faculty_page: 'Faculty Page',
      openalex: 'OpenAlex',
      manual: 'Manual',
    };
    return <span className="badge badge-openalex">{labelMap[src] || src}</span>;
  };

  const togglePaper = (pid: number) => {
    setSelectedPaperIds((prev) =>
      prev.includes(pid) ? prev.filter((x) => x !== pid) : [...prev, pid]
    );
  };

  return (
    <div className="drawer-backdrop" onClick={onClose}>
      <div className="drawer-panel" onClick={(e) => e.stopPropagation()}>
        {loading || !detail ? (
          <div className="card">Loading professor details...</div>
        ) : (
          <>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: '1rem' }}>
              <div>
                <div style={{ display: 'flex', gap: '0.5rem', alignItems: 'center', flexWrap: 'wrap' }}>
                  <h2 style={{ fontSize: '1.5rem' }}>{detail.name}</h2>
                  <span
                    className={`badge ${
                      detail.source_type === 'csrankings' ? 'badge-verified' : 'badge-openalex'
                    }`}
                  >
                    {detail.source_type === 'csrankings'
                      ? 'Verified CS Faculty'
                      : 'OpenAlex Researcher'}
                  </span>
                </div>
                <div className="meta-line" style={{ marginTop: 4 }}>
                  {detail.university_name}
                  {detail.title ? ` · ${detail.title}` : ''}
                  {detail.department ? ` · ${detail.department}` : ''}
                </div>
              </div>
              <button type="button" className="btn btn-sm" onClick={onClose} aria-label="Close drawer">
                <X size={16} />
              </button>
            </div>

            <div style={{ display: 'flex', gap: '0.6rem', flexWrap: 'wrap' }}>
              <button
                type="button"
                className="btn btn-primary"
                onClick={() => void handleEnrich()}
                disabled={enriching}
              >
                <Sparkles size={15} />
                {enriching ? 'Enriching (ORCID + Faculty Page)...' : 'Enrich Contact Info'}
              </button>
              <button
                type="button"
                className="btn btn-emerald"
                onClick={() => onDraftEmail(detail.id, selectedPaperIds)}
              >
                <Mail size={15} />
                Draft Scholarship Email ({selectedPaperIds.length} paper{selectedPaperIds.length === 1 ? '' : 's'})
              </button>
            </div>

            {detail.hydration_warning && (
              <div className="banner" style={{ marginBottom: 0 }}>
                <span>{detail.hydration_warning}</span>
              </div>
            )}

            {steps.length > 0 && (
              <div className="card" style={{ padding: '0.8rem 1rem' }}>
                <div className="field-label" style={{ marginBottom: '0.4rem' }}>
                  Enrichment Log
                </div>
                {steps.map((s) => (
                  <div key={s.step} style={{ fontSize: '0.82rem', marginBottom: 4 }}>
                    <span
                      className={`badge ${
                        s.status === 'ok'
                          ? 'badge-verified'
                          : s.status === 'warning'
                          ? 'badge-warn'
                          : 'badge-openalex'
                      }`}
                      style={{ marginRight: 6 }}
                    >
                      {s.step}
                    </span>
                    {s.detail}
                  </div>
                ))}
              </div>
            )}

            <div className="card">
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '0.75rem' }}>
                <h3>Contact, IDs & Pipeline Status</h3>
                <button type="button" className="btn btn-sm" onClick={() => void handleSave()} disabled={saving}>
                  <Save size={14} /> {saving ? 'Saving...' : 'Save Manual Edits'}
                </button>
              </div>

              <div className="contact-grid">
                <div>
                  <div className="field-label">
                    <span>Email</span>
                    {provenanceBadge('email')}
                  </div>
                  <input
                    className="input"
                    value={form.email}
                    placeholder="professor@university.edu"
                    onChange={(e) => setForm({ ...form, email: e.target.value })}
                  />
                </div>
                <div>
                  <div className="field-label">
                    <span>Phone / Office</span>
                    {provenanceBadge('phone_office')}
                  </div>
                  <input
                    className="input"
                    value={form.phone_office}
                    placeholder="Office room or phone"
                    onChange={(e) => setForm({ ...form, phone_office: e.target.value })}
                  />
                </div>
                <div>
                  <div className="field-label">
                    <span>ORCID ID</span>
                    {provenanceBadge('orcid')}
                  </div>
                  <input
                    className="input"
                    value={form.orcid}
                    placeholder="0000-0001-2345-6789"
                    onChange={(e) => setForm({ ...form, orcid: e.target.value })}
                  />
                </div>
                <div>
                  <div className="field-label">
                    <span>Google Scholar ID</span>
                    {provenanceBadge('scholar_id')}
                  </div>
                  <input
                    className="input"
                    value={form.scholar_id}
                    placeholder="Scholar user ID"
                    onChange={(e) => setForm({ ...form, scholar_id: e.target.value })}
                  />
                </div>
                <div>
                  <div className="field-label">
                    <span>LinkedIn URL</span>
                    {provenanceBadge('linkedin_url')}
                  </div>
                  <input
                    className="input"
                    value={form.linkedin_url}
                    placeholder="https://www.linkedin.com/in/..."
                    onChange={(e) => setForm({ ...form, linkedin_url: e.target.value })}
                  />
                </div>
                <div>
                  <div className="field-label">
                    <span>Homepage / Lab URL</span>
                    {provenanceBadge('homepage_url')}
                  </div>
                  <input
                    className="input"
                    value={form.homepage_url}
                    placeholder="https://..."
                    onChange={(e) => setForm({ ...form, homepage_url: e.target.value })}
                  />
                </div>
                <div>
                  <div className="field-label">Department</div>
                  <input
                    className="input"
                    value={form.department}
                    onChange={(e) => setForm({ ...form, department: e.target.value })}
                  />
                </div>
                <div>
                  <div className="field-label">Pipeline Status</div>
                  <select
                    className="select"
                    value={form.pipeline_status}
                    onChange={(e) =>
                      setForm({ ...form, pipeline_status: e.target.value as PipelineStatus })
                    }
                  >
                    {STATUS_OPTIONS.map((st) => (
                      <option key={st} value={st}>
                        {st}
                      </option>
                    ))}
                  </select>
                </div>
              </div>

              <div className="pill-row" style={{ marginTop: '0.85rem' }}>
                {detail.orcid && (
                  <a
                    className="btn btn-sm"
                    href={`https://orcid.org/${encodeURIComponent(detail.orcid)}`}
                    target="_blank"
                    rel="noreferrer"
                  >
                    <ExternalLink size={12} /> ORCID Profile
                  </a>
                )}
                {safeHttpUrl(detail.scholar_url) ? (
                  <a className="btn btn-sm" href={safeHttpUrl(detail.scholar_url)!} target="_blank" rel="noreferrer">
                    <ExternalLink size={12} /> Google Scholar
                  </a>
                ) : (
                  <a
                    className="btn btn-sm"
                    href={detail.fallback_links.google_scholar}
                    target="_blank"
                    rel="noreferrer"
                  >
                    <ExternalLink size={12} /> Find on Scholar
                  </a>
                )}
                {safeHttpUrl(detail.linkedin_url) ? (
                  <a className="btn btn-sm" href={safeHttpUrl(detail.linkedin_url)!} target="_blank" rel="noreferrer">
                    <ExternalLink size={12} /> LinkedIn Profile
                  </a>
                ) : (
                  <a
                    className="btn btn-sm"
                    href={detail.fallback_links.linkedin}
                    target="_blank"
                    rel="noreferrer"
                  >
                    <ExternalLink size={12} /> Find on LinkedIn
                  </a>
                )}
                {safeHttpUrl(detail.homepage_url) ? (
                  <a className="btn btn-sm" href={safeHttpUrl(detail.homepage_url)!} target="_blank" rel="noreferrer">
                    <ExternalLink size={12} /> Lab / Homepage
                  </a>
                ) : (
                  <a
                    className="btn btn-sm"
                    href={detail.fallback_links.university_directory}
                    target="_blank"
                    rel="noreferrer"
                  >
                    <ExternalLink size={12} /> University Directory Search
                  </a>
                )}
              </div>
            </div>

            <div className="card">
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '0.5rem' }}>
                <h3>Research Interests (Paper-Derived)</h3>
                {hasGeminiKey && (
                  <button
                    type="button"
                    className="btn btn-sm"
                    disabled={summarizing}
                    onClick={() => void handleRefreshSummary()}
                  >
                    <Sparkles size={13} /> {summarizing ? 'Refining...' : 'Refine with Free Gemini AI'}
                  </button>
                )}
              </div>
              <p style={{ margin: '0.35rem 0 0.65rem' }}>
                {detail.interest_summary ||
                  'Click "Enrich Contact Info" to hydrate papers and synthesize research interests.'}
              </p>
              {detail.topics.length > 0 && (
                <div className="pill-row">
                  {detail.topics.map((t) => (
                    <span key={t.name} className="topic-chip">
                      {t.name} ({t.count})
                    </span>
                  ))}
                </div>
              )}
            </div>

            <div className="card">
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '0.75rem' }}>
                <h3>
                  <BookOpen size={16} style={{ verticalAlign: '-2px', marginRight: 6 }} />
                  Recent Research Papers ({detail.papers.length})
                </h3>
                <span className="muted">Check 1–2 papers to cite in your email</span>
              </div>

              {detail.papers.length === 0 ? (
                <p className="muted">No papers loaded yet. Click "Enrich Contact Info" to fetch from OpenAlex.</p>
              ) : (
                <div style={{ display: 'flex', flexDirection: 'column', gap: '0.6rem' }}>
                  {detail.papers.map((paper) => (
                    <div key={paper.id} className="paper-item">
                      <label className="checkbox-inline" style={{ alignItems: 'flex-start' }}>
                        <input
                          type="checkbox"
                          checked={selectedPaperIds.includes(paper.id)}
                          onChange={() => togglePaper(paper.id)}
                          style={{ marginTop: 4 }}
                        />
                        <div>
                          <div style={{ fontWeight: 600 }}>{paper.title}</div>
                          <div className="meta-line">
                            {[paper.year, paper.venue, `${paper.cited_by_count} citations`]
                              .filter(Boolean)
                              .join(' · ')}
                          </div>
                        </div>
                      </label>
                      <div style={{ display: 'flex', gap: '0.6rem', marginLeft: '1.45rem', alignItems: 'center' }}>
                        {paper.abstract && (
                          <button
                            type="button"
                            className="btn btn-sm"
                            onClick={() =>
                              setExpandedPaperId(expandedPaperId === paper.id ? null : paper.id)
                            }
                          >
                            {expandedPaperId === paper.id ? 'Hide Abstract' : 'Read Abstract'}
                          </button>
                        )}
                        {safeHttpUrl(paper.url) && (
                          <a href={safeHttpUrl(paper.url)!} target="_blank" rel="noreferrer" style={{ fontSize: '0.82rem' }}>
                            Open Paper <ExternalLink size={11} />
                          </a>
                        )}
                      </div>
                      {expandedPaperId === paper.id && paper.abstract && (
                        <p className="muted" style={{ margin: '0.35rem 0 0 1.45rem' }}>
                          {paper.abstract}
                        </p>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </div>
          </>
        )}
      </div>
    </div>
  );
};
