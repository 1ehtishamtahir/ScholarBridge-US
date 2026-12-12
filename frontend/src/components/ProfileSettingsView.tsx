import React, { useEffect, useState } from 'react';
import { Database, KeyRound, RefreshCw, Save, Trash2 } from 'lucide-react';
import { api } from '../api/client';
import type { SettingsData, StudentProfile } from '../types';

interface ProfileSettingsViewProps {
  settings: SettingsData | null;
  onSettingsChanged: () => void;
  onError: (msg: string) => void;
}

const EMPTY_PROFILE: StudentProfile = {
  full_name: '',
  email: '',
  current_institution: '',
  current_degree: '',
  gpa: '',
  target_degree: 'MS',
  target_term: 'Fall 2027',
  research_interests: '',
  skills: '',
  projects_summary: '',
  cv_url: '',
  github_url: '',
  linkedin_url: '',
  portfolio_url: '',
};

export const ProfileSettingsView: React.FC<ProfileSettingsViewProps> = ({
  settings,
  onSettingsChanged,
  onError,
}) => {
  const [profile, setProfile] = useState<StudentProfile>(EMPTY_PROFILE);
  const [savingProfile, setSavingProfile] = useState(false);
  const [profileNotice, setProfileNotice] = useState('');

  const [oaKeyInput, setOaKeyInput] = useState('');
  const [geminiKeyInput, setGeminiKeyInput] = useState('');
  const [savingKeys, setSavingKeys] = useState(false);
  const [keyNotice, setKeyNotice] = useState('');
  const [syncing, setSyncing] = useState(false);

  useEffect(() => {
    api
      .getProfile()
      .then((p) =>
        setProfile({
          ...EMPTY_PROFILE,
          ...p,
          target_degree: p.target_degree || EMPTY_PROFILE.target_degree,
        })
      )
      .catch((err) => onError(err instanceof Error ? err.message : 'Failed to load profile'));
  }, [onError]);

  const handleSaveProfile = async (e: React.FormEvent) => {
    e.preventDefault();
    setSavingProfile(true);
    setProfileNotice('');
    try {
      const saved = await api.saveProfile(profile);
      setProfile({ ...EMPTY_PROFILE, ...saved });
      setProfileNotice('Student profile saved locally.');
    } catch (err) {
      onError(err instanceof Error ? err.message : 'Failed to save profile');
    } finally {
      setSavingProfile(false);
    }
  };

  const handleSaveKeys = async () => {
    setSavingKeys(true);
    setKeyNotice('');
    try {
      const payload: { openalex_api_key?: string | null; gemini_api_key?: string | null } = {};
      if (oaKeyInput.trim()) payload.openalex_api_key = oaKeyInput.trim();
      if (geminiKeyInput.trim()) payload.gemini_api_key = geminiKeyInput.trim();
      await api.saveSettings(payload);
      setOaKeyInput('');
      setGeminiKeyInput('');
      setKeyNotice('API keys updated locally.');
      onSettingsChanged();
    } catch (err) {
      onError(err instanceof Error ? err.message : 'Failed to update settings');
    } finally {
      setSavingKeys(false);
    }
  };

  const handleClearKey = async (which: 'openalex_api_key' | 'gemini_api_key') => {
    try {
      await api.saveSettings({ [which]: null });
      setKeyNotice('Key cleared.');
      onSettingsChanged();
    } catch (err) {
      onError(err instanceof Error ? err.message : 'Failed to clear key');
    }
  };

  const handleTestGemini = async () => {
    setKeyNotice('');
    try {
      const res = await api.testGeminiKey();
      setKeyNotice(res.message);
    } catch (err) {
      onError(err instanceof Error ? err.message : 'Gemini test failed');
    }
  };

  const handleSyncRoster = async () => {
    setSyncing(true);
    try {
      const res = await api.syncCsRankings();
      setKeyNotice(
        `Synced ${res.faculty_synced} verified US CS faculty across ${res.universities_synced} universities.`
      );
      onSettingsChanged();
    } catch (err) {
      onError(err instanceof Error ? err.message : 'CSRankings sync failed');
    } finally {
      setSyncing(false);
    }
  };

  const handleClearCache = async (all: boolean) => {
    try {
      const res = await api.clearCache(all);
      setKeyNotice(`Removed ${res.removed} cached API response(s).`);
      onSettingsChanged();
    } catch (err) {
      onError(err instanceof Error ? err.message : 'Failed to clear cache');
    }
  };

  return (
    <div className="settings-layout">
      <form className="card" onSubmit={handleSaveProfile}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '0.9rem' }}>
          <div>
            <h2>My Student Profile</h2>
            <div className="muted">
              Used to personalize every scholarship outreach email with your real background.
            </div>
          </div>
          <button type="submit" className="btn btn-primary" disabled={savingProfile}>
            <Save size={15} /> {savingProfile ? 'Saving...' : 'Save Profile'}
          </button>
        </div>

        {profileNotice && (
          <div className="banner" style={{ marginBottom: '0.9rem', padding: '0.6rem 0.9rem' }}>
            {profileNotice}
          </div>
        )}

        <div className="form-grid-2">
          <div>
            <div className="field-label">Full Name</div>
            <input
              className="input"
              value={profile.full_name}
              onChange={(e) => setProfile({ ...profile, full_name: e.target.value })}
            />
          </div>
          <div>
            <div className="field-label">Your Email</div>
            <input
              className="input"
              value={profile.email}
              onChange={(e) => setProfile({ ...profile, email: e.target.value })}
            />
          </div>
          <div>
            <div className="field-label">Current University / Institution</div>
            <input
              className="input"
              value={profile.current_institution}
              onChange={(e) => setProfile({ ...profile, current_institution: e.target.value })}
            />
          </div>
          <div>
            <div className="field-label">Current Degree & Major</div>
            <input
              className="input"
              placeholder="e.g., BS Computer Science"
              value={profile.current_degree}
              onChange={(e) => setProfile({ ...profile, current_degree: e.target.value })}
            />
          </div>
          <div>
            <div className="field-label">GPA / Standing</div>
            <input
              className="input"
              placeholder="e.g., 3.85 / 4.0"
              value={profile.gpa}
              onChange={(e) => setProfile({ ...profile, gpa: e.target.value })}
            />
          </div>
          <div>
            <div className="field-label">Target Degree / Program</div>
            <select
              className="select"
              value={profile.target_degree}
              onChange={(e) => setProfile({ ...profile, target_degree: e.target.value })}
            >
              <option value="PhD">PhD</option>
              <option value="MS">MS (Thesis / Research)</option>
              <option value="BS">BS / Undergraduate Scholarship</option>
              <option value="Research Internship">Research Internship</option>
            </select>
          </div>
          <div>
            <div className="field-label">Target Admission Term</div>
            <input
              className="input"
              placeholder="e.g., Fall 2027"
              value={profile.target_term}
              onChange={(e) => setProfile({ ...profile, target_term: e.target.value })}
            />
          </div>
          <div>
            <div className="field-label">Core Technical Skills</div>
            <input
              className="input"
              placeholder="e.g., Python, PyTorch, C++, Distributed Systems"
              value={profile.skills}
              onChange={(e) => setProfile({ ...profile, skills: e.target.value })}
            />
          </div>
        </div>

        <div style={{ marginTop: '0.85rem' }}>
          <div className="field-label">Research Interests</div>
          <input
            className="input"
            placeholder="e.g., Multimodal ML, Efficient LLMs, Robotics Perception"
            value={profile.research_interests}
            onChange={(e) => setProfile({ ...profile, research_interests: e.target.value })}
          />
        </div>

        <div style={{ marginTop: '0.85rem' }}>
          <div className="field-label">Key Projects / Publications Summary (1–2 sentences)</div>
          <textarea
            className="textarea"
            placeholder="e.g., I built a quantized vision-language retrieval pipeline that reduced inference latency by 40%..."
            value={profile.projects_summary}
            onChange={(e) => setProfile({ ...profile, projects_summary: e.target.value })}
          />
        </div>

        <div className="form-grid-2" style={{ marginTop: '0.85rem' }}>
          <div>
            <div className="field-label">CV / Resume URL</div>
            <input
              className="input"
              placeholder="https://..."
              value={profile.cv_url}
              onChange={(e) => setProfile({ ...profile, cv_url: e.target.value })}
            />
          </div>
          <div>
            <div className="field-label">GitHub URL</div>
            <input
              className="input"
              placeholder="https://github.com/..."
              value={profile.github_url}
              onChange={(e) => setProfile({ ...profile, github_url: e.target.value })}
            />
          </div>
          <div>
            <div className="field-label">LinkedIn URL</div>
            <input
              className="input"
              placeholder="https://linkedin.com/in/..."
              value={profile.linkedin_url}
              onChange={(e) => setProfile({ ...profile, linkedin_url: e.target.value })}
            />
          </div>
          <div>
            <div className="field-label">Portfolio / Website URL</div>
            <input
              className="input"
              placeholder="https://..."
              value={profile.portfolio_url}
              onChange={(e) => setProfile({ ...profile, portfolio_url: e.target.value })}
            />
          </div>
        </div>
      </form>

      <div style={{ display: 'flex', flexDirection: 'column', gap: '1.1rem' }}>
        {keyNotice && (
          <div className="banner" style={{ marginBottom: 0 }}>
            {keyNotice}
          </div>
        )}

        <div className="card">
          <h3 style={{ marginBottom: '0.5rem' }}>
            <Database size={16} style={{ verticalAlign: '-2px', marginRight: 6 }} />
            CSRankings Verified US CS Roster
          </h3>
          <p className="muted" style={{ marginTop: 0 }}>
            Free open-source roster of verified US Computer Science professors with official homepages, Google Scholar IDs, and ORCIDs.
          </p>
          <div className="meta-line" style={{ marginBottom: '0.75rem' }}>
            Loaded: <strong>{settings?.csrankings_faculty_count ?? 0}</strong> faculty across{' '}
            <strong>{settings?.csrankings_universities_count ?? 0}</strong> US universities
            {settings?.csrankings_last_synced
              ? ` (last synced ${new Date(settings.csrankings_last_synced).toLocaleString()})`
              : ''}
          </div>
          <button
            type="button"
            className="btn btn-primary btn-sm"
            disabled={syncing}
            onClick={() => void handleSyncRoster()}
          >
            <RefreshCw size={14} /> {syncing ? 'Syncing from GitHub...' : 'Sync / Refresh Roster'}
          </button>
        </div>

        <div className="card">
          <h3 style={{ marginBottom: '0.5rem' }}>
            <KeyRound size={16} style={{ verticalAlign: '-2px', marginRight: 6 }} />
            Optional Free-Tier API Keys
          </h3>
          <p className="muted" style={{ marginTop: 0 }}>
            Everything works with zero keys at $0. Adding free keys unlocks 10x OpenAlex daily search budget and AI-polished email drafts.
          </p>

          <div style={{ marginBottom: '0.85rem' }}>
            <div className="field-label">
              <span>OpenAlex Free API Key</span>
              {settings?.has_openalex_key && (
                <span className="badge badge-verified">Saved ({settings.openalex_key_preview})</span>
              )}
            </div>
            <input
              type="password"
              className="input"
              placeholder="Paste free OpenAlex API key (optional)"
              value={oaKeyInput}
              onChange={(e) => setOaKeyInput(e.target.value)}
            />
            {settings?.openalex_budget?.remaining && (
              <div className="meta-line" style={{ marginTop: 4 }}>
                Daily budget remaining: <strong>{settings.openalex_budget.remaining}</strong> /{' '}
                {settings.openalex_budget.limit || 'N/A'}
              </div>
            )}
            {settings?.has_openalex_key && (
              <button
                type="button"
                className="btn btn-sm"
                style={{ marginTop: 6 }}
                onClick={() => void handleClearKey('openalex_api_key')}
              >
                Remove OpenAlex Key
              </button>
            )}
          </div>

          <div style={{ marginBottom: '0.85rem' }}>
            <div className="field-label">
              <span>Google Gemini Free-Tier API Key</span>
              {settings?.has_gemini_key && (
                <span className="badge badge-verified">Saved ({settings.gemini_key_preview})</span>
              )}
            </div>
            <input
              type="password"
              className="input"
              placeholder="Paste free Gemini API key (optional)"
              value={geminiKeyInput}
              onChange={(e) => setGeminiKeyInput(e.target.value)}
            />
            <div style={{ display: 'flex', gap: '0.5rem', marginTop: 6 }}>
              {settings?.has_gemini_key && (
                <>
                  <button type="button" className="btn btn-sm" onClick={() => void handleTestGemini()}>
                    Test Gemini Key
                  </button>
                  <button
                    type="button"
                    className="btn btn-sm"
                    onClick={() => void handleClearKey('gemini_api_key')}
                  >
                    Remove Gemini Key
                  </button>
                </>
              )}
            </div>
          </div>

          <button
            type="button"
            className="btn btn-primary btn-sm"
            disabled={savingKeys || (!oaKeyInput.trim() && !geminiKeyInput.trim())}
            onClick={() => void handleSaveKeys()}
          >
            <Save size={14} /> {savingKeys ? 'Saving...' : 'Save Keys Locally'}
          </button>
        </div>

        <div className="card">
          <h3 style={{ marginBottom: '0.5rem' }}>Local API Cache</h3>
          <div className="meta-line" style={{ marginBottom: '0.75rem' }}>
            Active cached responses: <strong>{settings?.cache_stats?.active_entries ?? 0}</strong> ·
            Expired: <strong>{settings?.cache_stats?.expired_entries ?? 0}</strong>
          </div>
          <div style={{ display: 'flex', gap: '0.5rem' }}>
            <button type="button" className="btn btn-sm" onClick={() => void handleClearCache(false)}>
              <Trash2 size={13} /> Clear Expired
            </button>
            <button type="button" className="btn btn-sm" onClick={() => void handleClearCache(true)}>
              Clear All Cache
            </button>
          </div>
        </div>
      </div>
    </div>
  );
};
