import React, { useEffect, useState } from 'react';
import {
  Building2,
  CheckCircle2,
  Compass,
  ExternalLink,
  Mail,
  Search,
  Sparkles,
  Star,
} from 'lucide-react';
import { api } from '../api/client';
import type { ProfessorSummary, USState, University } from '../types';

interface DiscoverViewProps {
  states: USState[];
  onInspectProfessor: (professorId: number) => void;
  onError: (msg: string) => void;
  rosterRefreshToken: number;
}

export const DiscoverView: React.FC<DiscoverViewProps> = ({
  states,
  onInspectProfessor,
  onError,
  rosterRefreshToken,
}) => {
  const [mode, setMode] = useState<'university' | 'topic'>('university');

  // Mode A: University search
  const [univQuery, setUnivQuery] = useState('');
  const [univState, setUnivState] = useState('');
  const [universities, setUniversities] = useState<University[]>([]);
  const [remotePage, setRemotePage] = useState(0);
  const [selectedUniv, setSelectedUniv] = useState<University | null>(null);
  const [sourceMode, setSourceMode] = useState<'hybrid' | 'verified_only' | 'openalex_only'>('hybrid');
  const [univKeyword, setUnivKeyword] = useState('');
  const [likelyFacultyOnly, setLikelyFacultyOnly] = useState(true);

  // Mode B: Topic search
  const [topicQuery, setTopicQuery] = useState('');
  const [topicState, setTopicState] = useState('');
  const [verifiedOnly, setVerifiedOnly] = useState(false);

  // Results & Selection
  const [professors, setProfessors] = useState<ProfessorSummary[]>([]);
  const [breakdown, setBreakdown] = useState<{
    verified_cs_faculty: number;
    openalex_researchers: number;
  } | null>(null);
  const [loadingUnivs, setLoadingUnivs] = useState(false);
  const [loadingProfs, setLoadingProfs] = useState(false);
  const [enrichingId, setEnrichingId] = useState<number | null>(null);
  const [selectedIds, setSelectedIds] = useState<number[]>([]);
  const [batchLoading, setBatchLoading] = useState(false);

  const loadUniversities = async (
    q = univQuery,
    st = univState,
    opts?: { page?: number; fetchMore?: boolean }
  ) => {
    setLoadingUnivs(true);
    try {
      const nextPage = opts?.page ?? 1;
      const didRemote = Boolean(q.trim() || st || opts?.fetchMore);
      const res = await api.searchUniversities(q, st, {
        page: nextPage,
        fetchMore: opts?.fetchMore,
        limit: Math.max(500, nextPage * 100 + 300),
      });
      setUniversities(res.universities);
      setRemotePage(didRemote ? nextPage : 0);
    } catch (err) {
      onError(err instanceof Error ? err.message : 'Failed to search universities');
    } finally {
      setLoadingUnivs(false);
    }
  };

  useEffect(() => {
    void loadUniversities('', '');
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [rosterRefreshToken]);

  const loadUniversityFaculty = async (
    univ: University,
    sMode = sourceMode,
    kw = univKeyword,
    likely = likelyFacultyOnly
  ) => {
    setSelectedUniv(univ);
    setLoadingProfs(true);
    setSelectedIds([]);
    try {
      const res = await api.discoverByUniversity(univ.id, {
        sourceMode: sMode,
        keyword: kw,
        likelyFacultyOnly: likely,
      });
      setProfessors(res.professors);
      setBreakdown(res.source_breakdown);
    } catch (err) {
      onError(err instanceof Error ? err.message : 'Failed to load faculty');
    } finally {
      setLoadingProfs(false);
    }
  };

  const handleTopicSearch = async (e?: React.FormEvent) => {
    if (e) e.preventDefault();
    if (!topicQuery.trim()) return;
    setLoadingProfs(true);
    setSelectedIds([]);
    try {
      const res = await api.discoverByTopic({
        topic: topicQuery,
        state: topicState,
        verifiedOnly,
        likelyFacultyOnly,
      });
      setProfessors(res.professors);
      setBreakdown(res.source_breakdown);
    } catch (err) {
      onError(err instanceof Error ? err.message : 'Failed to search by research topic');
    } finally {
      setLoadingProfs(false);
    }
  };

  const handleQuickShortlist = async (prof: ProfessorSummary) => {
    const nextStatus = prof.pipeline_status === 'shortlisted' ? 'new' : 'shortlisted';
    try {
      const updated = await api.updateProfessor(prof.id, { pipeline_status: nextStatus });
      setProfessors((prev) =>
        prev.map((p) => (p.id === prof.id ? { ...p, pipeline_status: updated.pipeline_status } : p))
      );
    } catch (err) {
      onError(err instanceof Error ? err.message : 'Failed to update status');
    }
  };

  const handleQuickEnrich = async (profId: number) => {
    setEnrichingId(profId);
    try {
      const res = await api.enrichProfessor(profId);
      setProfessors((prev) => prev.map((p) => (p.id === profId ? { ...p, ...res.professor } : p)));
    } catch (err) {
      onError(err instanceof Error ? err.message : 'Enrichment failed');
    } finally {
      setEnrichingId(null);
    }
  };

  const toggleSelected = (id: number) => {
    setSelectedIds((prev) =>
      prev.includes(id) ? prev.filter((x) => x !== id) : prev.length < 20 ? [...prev, id] : prev
    );
  };

  const handleBatchEnrich = async () => {
    if (selectedIds.length === 0) return;
    setBatchLoading(true);
    try {
      const res = await api.batchEnrich(selectedIds);
      const updatedMap = new Map<number, ProfessorSummary>();
      for (const item of res.results) {
        if (item?.professor?.id) {
          updatedMap.set(item.professor.id, item.professor);
        }
      }
      setProfessors((prev) => prev.map((p) => updatedMap.get(p.id) || p));
      setSelectedIds([]);
    } catch (err) {
      onError(err instanceof Error ? err.message : 'Batch enrichment failed');
    } finally {
      setBatchLoading(false);
    }
  };

  return (
    <div>
      <div className="card discover-controls">
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '0.75rem' }}>
          <div className="mode-switch" role="tablist" aria-label="Discovery mode">
            <button
              type="button"
              className={mode === 'university' ? 'active' : ''}
              onClick={() => setMode('university')}
            >
              <Building2 size={15} style={{ verticalAlign: '-2px', marginRight: 6 }} />
              By University
            </button>
            <button
              type="button"
              className={mode === 'topic' ? 'active' : ''}
              onClick={() => setMode('topic')}
            >
              <Compass size={15} style={{ verticalAlign: '-2px', marginRight: 6 }} />
              By Research Topic
            </button>
          </div>

          <label className="checkbox-inline">
            <input
              type="checkbox"
              checked={likelyFacultyOnly}
              onChange={(e) => {
                const next = e.target.checked;
                setLikelyFacultyOnly(next);
                if (mode === 'university' && selectedUniv) {
                  void loadUniversityFaculty(selectedUniv, sourceMode, univKeyword, next);
                }
              }}
            />
            Likely Faculty Only (filters OpenAlex students/postdocs)
          </label>
        </div>

        {mode === 'university' ? (
          <form
            className="filter-grid"
            onSubmit={(e) => {
              e.preventDefault();
              void loadUniversities();
            }}
          >
            <div>
              <div className="field-label">US University Name</div>
              <input
                className="input"
                placeholder="e.g., MIT, Stanford, Carnegie Mellon, Georgia Tech..."
                value={univQuery}
                onChange={(e) => setUnivQuery(e.target.value)}
              />
            </div>
            <div>
              <div className="field-label">US State</div>
              <select
                className="select"
                value={univState}
                onChange={(e) => setUnivState(e.target.value)}
              >
                <option value="">All US States</option>
                {states.map((s) => (
                  <option key={s.code} value={s.code}>
                    {s.name} ({s.code})
                  </option>
                ))}
              </select>
            </div>
            <div>
              <div className="field-label">Faculty Source</div>
              <select
                className="select"
                value={sourceMode}
                onChange={(e) => {
                  const val = e.target.value as 'hybrid' | 'verified_only' | 'openalex_only';
                  setSourceMode(val);
                  if (selectedUniv) void loadUniversityFaculty(selectedUniv, val, univKeyword, likelyFacultyOnly);
                }}
              >
                <option value="hybrid">Hybrid (Verified CS + OpenAlex Tech)</option>
                <option value="verified_only">Verified CS Faculty Only</option>
                <option value="openalex_only">OpenAlex CS & Tech Only</option>
              </select>
            </div>
            <button type="submit" className="btn btn-primary" disabled={loadingUnivs}>
              <Search size={15} />
              {loadingUnivs ? 'Searching...' : 'Search Universities'}
            </button>
          </form>
        ) : (
          <form className="filter-grid" onSubmit={handleTopicSearch}>
            <div>
              <div className="field-label">CS / Tech Research Topic or Keyword</div>
              <input
                className="input"
                placeholder="e.g., computer vision, cybersecurity, distributed systems, LLM..."
                value={topicQuery}
                onChange={(e) => setTopicQuery(e.target.value)}
              />
            </div>
            <div>
              <div className="field-label">US State (Optional)</div>
              <select
                className="select"
                value={topicState}
                onChange={(e) => setTopicState(e.target.value)}
              >
                <option value="">All US States</option>
                {states.map((s) => (
                  <option key={s.code} value={s.code}>
                    {s.name} ({s.code})
                  </option>
                ))}
              </select>
            </div>
            <div style={{ paddingBottom: '0.45rem' }}>
              <label className="checkbox-inline">
                <input
                  type="checkbox"
                  checked={verifiedOnly}
                  onChange={(e) => setVerifiedOnly(e.target.checked)}
                />
                Verified CS Faculty Only
              </label>
            </div>
            <button type="submit" className="btn btn-primary" disabled={loadingProfs}>
              <Search size={15} />
              {loadingProfs ? 'Searching...' : 'Search Faculty'}
            </button>
          </form>
        )}
      </div>

      <div className={mode === 'university' ? 'discover-layout' : ''}>
        {mode === 'university' && (
          <div className="card">
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '0.75rem' }}>
              <h3>US Universities ({universities.length})</h3>
            </div>
            {universities.length === 0 ? (
              <p className="muted">
                Search for any US university above or sync the CSRankings roster to browse major CS departments immediately.
              </p>
            ) : (
              <div className="univ-list">
                {universities.map((u) => (
                  <button
                    key={u.id}
                    type="button"
                    className={`univ-item ${selectedUniv?.id === u.id ? 'selected' : ''}`}
                    onClick={() => void loadUniversityFaculty(u)}
                  >
                    <div style={{ fontWeight: 600 }}>{u.name}</div>
                    <div className="meta-line" style={{ marginTop: 2 }}>
                      {[u.city, u.state].filter(Boolean).join(', ') || 'United States'}
                    </div>
                    {u.has_verified_cs_roster && (
                      <div style={{ marginTop: 4 }}>
                        <span className="badge badge-verified">
                          <CheckCircle2 size={12} />
                          Verified CS Roster{u.verified_faculty_count ? ` (${u.verified_faculty_count})` : ''}
                        </span>
                      </div>
                    )}
                  </button>
                ))}
                <button
                  type="button"
                  className="btn btn-sm"
                  style={{ marginTop: '0.35rem' }}
                  disabled={loadingUnivs}
                  onClick={() =>
                    void loadUniversities(univQuery, univState, {
                      page: remotePage + 1,
                      fetchMore: true,
                    })
                  }
                >
                  {loadingUnivs ? 'Loading...' : 'Load More US Universities (OpenAlex +100)'}
                </button>
              </div>
            )}
          </div>
        )}

        <div>
          {mode === 'university' && selectedUniv && (
            <div className="card" style={{ marginBottom: '1rem', display: 'flex', gap: '0.75rem', alignItems: 'center', flexWrap: 'wrap', justifyContent: 'space-between' }}>
              <div>
                <h2 style={{ fontSize: '1.25rem' }}>{selectedUniv.name}</h2>
                {breakdown && (
                  <div className="meta-line">
                    {breakdown.verified_cs_faculty} Verified CS Faculty · {breakdown.openalex_researchers} OpenAlex Tech Researchers
                  </div>
                )}
              </div>
              <div style={{ display: 'flex', gap: '0.5rem', alignItems: 'center' }}>
                <input
                  className="input"
                  style={{ width: 230 }}
                  placeholder="Filter faculty by topic or name..."
                  value={univKeyword}
                  onChange={(e) => setUnivKeyword(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter') {
                      void loadUniversityFaculty(selectedUniv, sourceMode, univKeyword, likelyFacultyOnly);
                    }
                  }}
                />
                <button
                  type="button"
                  className="btn btn-sm"
                  onClick={() =>
                    void loadUniversityFaculty(selectedUniv, sourceMode, univKeyword, likelyFacultyOnly)
                  }
                >
                  Filter
                </button>
              </div>
            </div>
          )}

          {selectedIds.length > 0 && (
            <div className="banner" style={{ marginBottom: '1rem' }}>
              <span>
                <strong>{selectedIds.length}</strong> professor(s) selected for on-demand contact enrichment (max 20).
              </span>
              <div style={{ display: 'flex', gap: '0.5rem' }}>
                <button
                  type="button"
                  className="btn btn-primary btn-sm"
                  disabled={batchLoading}
                  onClick={() => void handleBatchEnrich()}
                >
                  <Sparkles size={14} />
                  {batchLoading ? 'Enriching batch...' : `Batch Enrich (${selectedIds.length})`}
                </button>
                <button
                  type="button"
                  className="btn btn-sm"
                  onClick={() => setSelectedIds([])}
                >
                  Clear
                </button>
              </div>
            </div>
          )}

          {loadingProfs ? (
            <div className="card">
              <p className="muted">Loading CS & tech faculty...</p>
            </div>
          ) : professors.length === 0 ? (
            <div className="card">
              <p className="muted">
                {mode === 'university'
                  ? 'Select a US university on the left to browse its Computer Science & tech faculty.'
                  : 'Enter a CS/tech research topic above (e.g., "computer vision", "ML systems", "cryptography") to find matching US professors.'}
              </p>
            </div>
          ) : (
            <div className="prof-grid">
              {professors.map((prof) => (
                <div key={prof.id} className="card prof-card">
                  <div>
                    <div className="prof-card-header">
                      <label className="checkbox-inline" style={{ alignItems: 'flex-start' }}>
                        <input
                          type="checkbox"
                          checked={selectedIds.includes(prof.id)}
                          onChange={() => toggleSelected(prof.id)}
                          style={{ marginTop: 4 }}
                        />
                        <div>
                          <div style={{ fontWeight: 700, fontSize: '1rem' }}>{prof.name}</div>
                          <div className="meta-line">
                            {prof.university_name || 'US University'}
                            {prof.department ? ` · ${prof.department}` : ''}
                          </div>
                        </div>
                      </label>
                      <span
                        className={`badge ${
                          prof.source_type === 'csrankings' ? 'badge-verified' : 'badge-openalex'
                        }`}
                      >
                        {prof.source_type === 'csrankings'
                          ? 'Verified CS Faculty'
                          : 'OpenAlex Researcher'}
                      </span>
                    </div>

                    {prof.topics && prof.topics.length > 0 && (
                      <div className="pill-row" style={{ marginTop: '0.65rem' }}>
                        {prof.topics.slice(0, 4).map((t) => (
                          <span key={t.name} className="topic-chip">
                            {t.name}
                          </span>
                        ))}
                      </div>
                    )}

                    <div className="pill-row" style={{ marginTop: '0.65rem' }}>
                      {prof.email && (
                        <span className="badge badge-verified">
                          <Mail size={11} /> Email
                        </span>
                      )}
                      {prof.orcid && <span className="badge badge-openalex">ORCID</span>}
                      {prof.scholar_id && <span className="badge badge-openalex">Scholar</span>}
                      {prof.linkedin_url && <span className="badge badge-openalex">LinkedIn</span>}
                      {prof.pipeline_status !== 'new' && (
                        <span className="badge badge-status">{prof.pipeline_status}</span>
                      )}
                    </div>
                  </div>

                  <div style={{ display: 'flex', gap: '0.45rem', flexWrap: 'wrap', paddingTop: '0.5rem', borderTop: '1px solid var(--border)' }}>
                    <button
                      type="button"
                      className="btn btn-primary btn-sm"
                      onClick={() => onInspectProfessor(prof.id)}
                    >
                      <ExternalLink size={13} /> Inspect
                    </button>
                    <button
                      type="button"
                      className="btn btn-sm"
                      onClick={() => void handleQuickShortlist(prof)}
                    >
                      <Star size={13} />
                      {prof.pipeline_status === 'shortlisted' ? 'Shortlisted' : 'Shortlist'}
                    </button>
                    <button
                      type="button"
                      className="btn btn-sm"
                      disabled={enrichingId === prof.id}
                      onClick={() => void handleQuickEnrich(prof.id)}
                    >
                      <Sparkles size={13} />
                      {enrichingId === prof.id ? 'Enriching...' : 'Enrich'}
                    </button>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
