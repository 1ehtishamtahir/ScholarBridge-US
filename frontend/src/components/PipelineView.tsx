import React, { useEffect, useState } from 'react';
import {
  Check,
  Copy,
  Download,
  ExternalLink,
  Mail,
  Save,
  Sparkles,
} from 'lucide-react';
import { api } from '../api/client';
import type {
  EmailDraft,
  PipelineStatus,
  ProfessorDetail,
  ProfessorSummary,
  TemplateType,
} from '../types';

interface PipelineViewProps {
  initialProfessorId: number | null;
  initialPaperIds: number[];
  onConsumedInitial?: () => void;
  hasGeminiKey: boolean;
  onError: (msg: string) => void;
}

const FILTER_STATUSES: ('all' | PipelineStatus)[] = [
  'all',
  'shortlisted',
  'drafted',
  'sent',
  'replied',
  'archived',
];

export const PipelineView: React.FC<PipelineViewProps> = ({
  initialProfessorId,
  initialPaperIds,
  onConsumedInitial,
  hasGeminiKey,
  onError,
}) => {
  const [statusFilter, setStatusFilter] = useState<'all' | PipelineStatus>('all');
  const [searchQ, setSearchQ] = useState('');
  const [professors, setProfessors] = useState<ProfessorSummary[]>([]);
  const [counts, setCounts] = useState<Record<PipelineStatus, number>>({
    new: 0,
    shortlisted: 0,
    drafted: 0,
    sent: 0,
    replied: 0,
    archived: 0,
  });

  const [selectedDetail, setSelectedDetail] = useState<ProfessorDetail | null>(null);
  const [selectedPaperIds, setSelectedPaperIds] = useState<number[]>(initialPaperIds);
  const [templateType, setTemplateType] = useState<TemplateType>('funded_phd_ms');
  const [tone, setTone] = useState<'professional' | 'concise' | 'enthusiastic'>('professional');
  const [activeDraft, setActiveDraft] = useState<EmailDraft | null>(null);
  const [subject, setSubject] = useState('');
  const [body, setBody] = useState('');
  const [notes, setNotes] = useState('');
  const [followUpDate, setFollowUpDate] = useState('');
  const [generating, setGenerating] = useState(false);
  const [copied, setCopied] = useState(false);

  const loadPipeline = async (st = statusFilter, q = searchQ) => {
    try {
      const res = await api.getPipeline(st, q);
      setProfessors(res.professors);
      setCounts(res.counts);
    } catch (err) {
      onError(err instanceof Error ? err.message : 'Failed to load pipeline');
    }
  };

  useEffect(() => {
    void loadPipeline();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [statusFilter]);

  const selectProfessor = async (profId: number, overridePaperIds?: number[]) => {
    try {
      const detail = await api.getProfessor(profId);
      setSelectedDetail(detail);
      setNotes(detail.notes || '');
      setFollowUpDate(detail.follow_up_date || '');
      setSelectedPaperIds(
        overridePaperIds && overridePaperIds.length > 0
          ? overridePaperIds
          : detail.papers.slice(0, 2).map((p) => p.id)
      );
      if (detail.drafts.length > 0) {
        const latest = detail.drafts[0];
        setActiveDraft(latest);
        setSubject(latest.subject);
        setBody(latest.body);
      } else {
        setActiveDraft(null);
        setSubject('');
        setBody('');
      }
    } catch (err) {
      onError(err instanceof Error ? err.message : 'Failed to load professor composer');
    }
  };

  useEffect(() => {
    if (initialProfessorId !== null) {
      void selectProfessor(initialProfessorId, initialPaperIds);
      onConsumedInitial?.();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [initialProfessorId]);

  const handleGenerate = async (useGemini: boolean) => {
    if (!selectedDetail) return;
    setGenerating(true);
    try {
      const draft = await api.generateDraft(selectedDetail.id, {
        template_type: templateType,
        tone,
        paper_ids: selectedPaperIds,
        use_gemini: useGemini,
      });
      setActiveDraft(draft);
      setSubject(draft.subject);
      setBody(draft.body);
      void loadPipeline();
    } catch (err) {
      onError(err instanceof Error ? err.message : 'Failed to generate email draft');
    } finally {
      setGenerating(false);
    }
  };

  const handleSaveDraftEdits = async () => {
    if (!activeDraft) return;
    try {
      const updated = await api.updateDraft(activeDraft.id, subject, body);
      setActiveDraft(updated);
    } catch (err) {
      onError(err instanceof Error ? err.message : 'Failed to save draft');
    }
  };

  const handleUpdateTracking = async (newStatus?: PipelineStatus) => {
    if (!selectedDetail) return;
    try {
      const updated = await api.updateProfessor(selectedDetail.id, {
        pipeline_status: newStatus || selectedDetail.pipeline_status,
        notes,
        follow_up_date: followUpDate || null,
      });
      setSelectedDetail(updated);
      void loadPipeline();
    } catch (err) {
      onError(err instanceof Error ? err.message : 'Failed to update outreach status');
    }
  };

  const handleCopy = async () => {
    const text = `Subject: ${subject}\n\n${body}`;
    if (!navigator.clipboard?.writeText) {
      onError('Clipboard access is unavailable in this browser context. Please copy manually.');
      return;
    }
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    } catch {
      onError('Could not copy to clipboard. Please select and copy the text manually.');
    }
  };

  const handleDownloadEml = async () => {
    if (!activeDraft) return;
    let draftId = activeDraft.id;
    if (subject !== activeDraft.subject || body !== activeDraft.body) {
      try {
        const updated = await api.updateDraft(activeDraft.id, subject, body);
        setActiveDraft(updated);
        draftId = updated.id;
      } catch (err) {
        onError(err instanceof Error ? err.message : 'Failed to save draft before .eml export');
        return;
      }
    }
    const link = document.createElement('a');
    link.href = `/api/drafts/${draftId}/eml`;
    link.download = '';
    document.body.appendChild(link);
    link.click();
    link.remove();
  };

  const toAddr = (selectedDetail?.email || '').trim();
  const gmailUrl = `https://mail.google.com/mail/?view=cm&fs=1&to=${encodeURIComponent(
    toAddr
  )}&su=${encodeURIComponent(subject)}&body=${encodeURIComponent(body)}`;
  const safeMailtoBody = body.length <= 1500 ? body : `${body.slice(0, 1490)}\n...`;
  const mailtoUrl = `mailto:${encodeURIComponent(toAddr)}?subject=${encodeURIComponent(
    subject
  )}&body=${encodeURIComponent(safeMailtoBody)}`;

  return (
    <div>
      <div className="card" style={{ marginBottom: '1.1rem', display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '0.75rem', flexWrap: 'wrap' }}>
        <div className="pill-row">
          {FILTER_STATUSES.map((st) => (
            <button
              key={st}
              type="button"
              className={`btn btn-sm ${statusFilter === st ? 'btn-primary' : ''}`}
              onClick={() => setStatusFilter(st)}
            >
              {st === 'all' ? 'All Tracked' : st}
              {st !== 'all' ? ` (${counts[st] || 0})` : ''}
            </button>
          ))}
        </div>
        <div style={{ display: 'flex', gap: '0.5rem', alignItems: 'center' }}>
          <input
            className="input"
            style={{ width: 220 }}
            placeholder="Search tracked faculty..."
            value={searchQ}
            onChange={(e) => setSearchQ(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter') void loadPipeline(statusFilter, searchQ);
            }}
          />
          <a
            className="btn btn-sm"
            href={`/api/export/csv${statusFilter !== 'all' ? `?status=${statusFilter}` : ''}`}
          >
            <Download size={14} /> Export CSV
          </a>
        </div>
      </div>

      <div className="pipeline-layout">
        <div className="card">
          <h3 style={{ marginBottom: '0.75rem' }}>Tracked Professors ({professors.length})</h3>
          {professors.length === 0 ? (
            <p className="muted">
              No professors tracked in this view yet. Shortlist professors from Discover or click "Draft Scholarship Email" inside a professor's profile.
            </p>
          ) : (
            <div className="univ-list">
              {professors.map((prof) => (
                <button
                  key={prof.id}
                  type="button"
                  className={`univ-item ${selectedDetail?.id === prof.id ? 'selected' : ''}`}
                  onClick={() => void selectProfessor(prof.id)}
                >
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                    <strong>{prof.name}</strong>
                    <span className="badge badge-status">{prof.pipeline_status}</span>
                  </div>
                  <div className="meta-line">{prof.university_name}</div>
                  <div className="meta-line">{prof.email || 'No email saved yet'}</div>
                </button>
              ))}
            </div>
          )}
        </div>

        <div>
          {!selectedDetail ? (
            <div className="card">
              <p className="muted">
                Select a professor on the left to review their papers, compose a scholarship outreach email, or update outreach status.
              </p>
            </div>
          ) : (
            <div className="card composer-split">
              <div style={{ display: 'flex', flexDirection: 'column', gap: '0.85rem' }}>
                <div>
                  <h2 style={{ fontSize: '1.3rem' }}>{selectedDetail.name}</h2>
                  <div className="meta-line">{selectedDetail.university_name}</div>
                  <div className="meta-line" style={{ marginTop: 4 }}>
                    <strong>To:</strong> {selectedDetail.email || 'Missing — enrich or edit in Discover'}
                  </div>
                </div>

                <div>
                  <div className="field-label">Research Interests</div>
                  <p className="muted" style={{ margin: 0 }}>
                    {selectedDetail.interest_summary || 'No summary yet.'}
                  </p>
                </div>

                <div>
                  <div className="field-label">Papers to Cite ({selectedPaperIds.length})</div>
                  {selectedDetail.papers.slice(0, 5).map((paper) => (
                    <label
                      key={paper.id}
                      className="checkbox-inline"
                      style={{ alignItems: 'flex-start', marginBottom: 6 }}
                    >
                      <input
                        type="checkbox"
                        checked={selectedPaperIds.includes(paper.id)}
                        onChange={() =>
                          setSelectedPaperIds((prev) =>
                            prev.includes(paper.id)
                              ? prev.filter((x) => x !== paper.id)
                              : [...prev, paper.id]
                          )
                        }
                        style={{ marginTop: 3 }}
                      />
                      <span style={{ fontSize: '0.8rem' }}>
                        {paper.title} {paper.year ? `(${paper.year})` : ''}
                      </span>
                    </label>
                  ))}
                </div>

                <div>
                  <div className="field-label">Outreach Status</div>
                  <select
                    className="select"
                    value={selectedDetail.pipeline_status}
                    onChange={(e) => void handleUpdateTracking(e.target.value as PipelineStatus)}
                  >
                    {(['new', 'shortlisted', 'drafted', 'sent', 'replied', 'archived'] as PipelineStatus[]).map(
                      (st) => (
                        <option key={st} value={st}>
                          {st}
                        </option>
                      )
                    )}
                  </select>
                </div>

                <div>
                  <div className="field-label">Follow-Up Date</div>
                  <input
                    type="date"
                    className="input"
                    value={followUpDate}
                    onChange={(e) => setFollowUpDate(e.target.value)}
                  />
                </div>

                <div>
                  <div className="field-label">Notes</div>
                  <textarea
                    className="textarea"
                    style={{ minHeight: 72 }}
                    value={notes}
                    onChange={(e) => setNotes(e.target.value)}
                    placeholder="Deadlines, lab fit notes, reply summary..."
                  />
                </div>

                <button
                  type="button"
                  className="btn btn-sm"
                  onClick={() => void handleUpdateTracking()}
                >
                  <Save size={13} /> Save Notes & Reminder
                </button>
              </div>

              <div style={{ display: 'flex', flexDirection: 'column', gap: '0.75rem' }}>
                <div className="form-grid-2">
                  <div>
                    <div className="field-label">Scholarship Template</div>
                    <select
                      className="select"
                      value={templateType}
                      onChange={(e) => setTemplateType(e.target.value as TemplateType)}
                    >
                      <option value="funded_phd_ms">Funded PhD / MS Admission Inquiry</option>
                      <option value="research_assistantship">Research Assistantship (RA) Inquiry</option>
                      <option value="fellowship_supervision">Fellowship / Scholarship Supervision</option>
                      <option value="follow_up">Polite Follow-Up</option>
                    </select>
                  </div>
                  <div>
                    <div className="field-label">Tone</div>
                    <select
                      className="select"
                      value={tone}
                      onChange={(e) =>
                        setTone(e.target.value as 'professional' | 'concise' | 'enthusiastic')
                      }
                    >
                      <option value="professional">Professional</option>
                      <option value="concise">Concise</option>
                      <option value="enthusiastic">Warm & Enthusiastic</option>
                    </select>
                  </div>
                </div>

                <div style={{ display: 'flex', gap: '0.5rem', flexWrap: 'wrap' }}>
                  <button
                    type="button"
                    className="btn btn-primary btn-sm"
                    disabled={generating}
                    onClick={() => void handleGenerate(false)}
                  >
                    <Mail size={14} /> {generating ? 'Generating...' : 'Generate Draft'}
                  </button>
                  {hasGeminiKey && (
                    <button
                      type="button"
                      className="btn btn-sm"
                      disabled={generating}
                      onClick={() => void handleGenerate(true)}
                    >
                      <Sparkles size={14} /> Generate with Free Gemini AI
                    </button>
                  )}
                  {activeDraft && (
                    <button
                      type="button"
                      className="btn btn-sm"
                      onClick={() => void handleSaveDraftEdits()}
                    >
                      <Save size={14} /> Save Draft Edits
                    </button>
                  )}
                </div>

                <div>
                  <div className="field-label">Subject</div>
                  <input
                    className="input"
                    value={subject}
                    onChange={(e) => setSubject(e.target.value)}
                    placeholder="Click 'Generate Draft' to draft a paper-aware scholarship email..."
                  />
                </div>

                <div>
                  <div className="field-label">Email Body</div>
                  <textarea
                    className="textarea"
                    style={{ minHeight: 280 }}
                    value={body}
                    onChange={(e) => setBody(e.target.value)}
                  />
                </div>

                <div style={{ display: 'flex', gap: '0.5rem', flexWrap: 'wrap', alignItems: 'center' }}>
                  <button
                    type="button"
                    className="btn btn-sm"
                    disabled={!body}
                    onClick={() => void handleCopy()}
                  >
                    {copied ? <Check size={14} /> : <Copy size={14} />}
                    {copied ? 'Copied!' : 'Copy Email'}
                  </button>
                  {(activeDraft || body) && (
                    <>
                      <a
                        className="btn btn-primary btn-sm"
                        href={gmailUrl}
                        target="_blank"
                        rel="noreferrer"
                      >
                        <ExternalLink size={14} /> Open in Gmail
                      </a>
                      <a className="btn btn-sm" href={mailtoUrl}>
                        <Mail size={14} /> Open in Mail App
                      </a>
                      {activeDraft && (
                        <button
                          type="button"
                          className="btn btn-sm"
                          onClick={() => void handleDownloadEml()}
                        >
                          <Download size={14} /> Download .eml
                        </button>
                      )}
                    </>
                  )}
                  <button
                    type="button"
                    className="btn btn-emerald btn-sm"
                    onClick={() => void handleUpdateTracking('sent')}
                  >
                    <Check size={14} /> Mark as Sent
                  </button>
                </div>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
