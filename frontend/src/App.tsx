import React, { useCallback, useEffect, useState } from 'react';
import {
  Compass,
  GraduationCap,
  Inbox,
  RefreshCw,
  Settings,
  X,
} from 'lucide-react';
import { api } from './api/client';
import { DiscoverView } from './components/DiscoverView';
import { PipelineView } from './components/PipelineView';
import { ProfessorDrawer } from './components/ProfessorDrawer';
import { ProfileSettingsView } from './components/ProfileSettingsView';
import type { SettingsData, USState } from './types';

type Tab = 'discover' | 'pipeline' | 'settings';

export default function App() {
  const [tab, setTab] = useState<Tab>('discover');
  const [states, setStates] = useState<USState[]>([]);
  const [settings, setSettings] = useState<SettingsData | null>(null);
  const [errorMsg, setErrorMsg] = useState('');
  const [syncingRoster, setSyncingRoster] = useState(false);
  const [rosterRefreshToken, setRosterRefreshToken] = useState(0);

  const [inspectedProfessorId, setInspectedProfessorId] = useState<number | null>(null);
  const [composerProfessorId, setComposerProfessorId] = useState<number | null>(null);
  const [composerPaperIds, setComposerPaperIds] = useState<number[]>([]);

  const loadSettings = useCallback(async () => {
    try {
      const s = await api.getSettings();
      setSettings(s);
    } catch {
      // ignore on boot
    }
  }, []);

  useEffect(() => {
    api
      .getStates()
      .then((res) => setStates(res.states))
      .catch(() => {});
    void loadSettings();
  }, [loadSettings]);

  const handleFirstRunSync = async () => {
    setSyncingRoster(true);
    setErrorMsg('');
    try {
      await api.syncCsRankings();
      await loadSettings();
      setRosterRefreshToken((n) => n + 1);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Failed to sync CSRankings roster');
    } finally {
      setSyncingRoster(false);
    }
  };

  const handleOpenComposer = (profId: number, paperIds: number[]) => {
    setInspectedProfessorId(null);
    setComposerProfessorId(profId);
    setComposerPaperIds(paperIds);
    setTab('pipeline');
  };

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="topbar-inner">
          <div className="brand">
            <div className="brand-mark">
              <GraduationCap size={19} />
            </div>
            <div>
              <div className="brand-title">ScholarBridge US</div>
              <div className="brand-sub">US CS & Tech Faculty Discovery · Scholarship Outreach</div>
            </div>
          </div>

          <nav className="nav-tabs" aria-label="Main navigation">
            <button
              type="button"
              className={`nav-tab ${tab === 'discover' ? 'active' : ''}`}
              onClick={() => setTab('discover')}
            >
              <Compass size={15} /> Discover
            </button>
            <button
              type="button"
              className={`nav-tab ${tab === 'pipeline' ? 'active' : ''}`}
              onClick={() => setTab('pipeline')}
            >
              <Inbox size={15} /> Outreach Pipeline
            </button>
            <button
              type="button"
              className={`nav-tab ${tab === 'settings' ? 'active' : ''}`}
              onClick={() => setTab('settings')}
            >
              <Settings size={15} /> Profile & Settings
            </button>
          </nav>
        </div>
      </header>

      <main className="main-container">
        {errorMsg && (
          <div className="banner error" role="alert">
            <span>{errorMsg}</span>
            <button
              type="button"
              className="btn btn-sm"
              onClick={() => setErrorMsg('')}
              aria-label="Dismiss error"
            >
              <X size={14} />
            </button>
          </div>
        )}

        {settings && settings.csrankings_faculty_count === 0 && (
          <div className="banner">
            <div>
              <strong>First-time setup:</strong> Download the free open-source CSRankings roster to
              unlock verified US CS professors, official homepages, Google Scholar IDs, and ORCIDs
              across major US universities.
            </div>
            <button
              type="button"
              className="btn btn-primary btn-sm"
              disabled={syncingRoster}
              onClick={() => void handleFirstRunSync()}
            >
              <RefreshCw size={14} />
              {syncingRoster ? 'Syncing Roster...' : 'Sync Verified US CS Faculty Roster'}
            </button>
          </div>
        )}

        {tab === 'discover' && (
          <DiscoverView
            states={states}
            onInspectProfessor={(id) => setInspectedProfessorId(id)}
            onError={setErrorMsg}
            rosterRefreshToken={rosterRefreshToken}
          />
        )}

        {tab === 'pipeline' && (
          <PipelineView
            initialProfessorId={composerProfessorId}
            initialPaperIds={composerPaperIds}
            onConsumedInitial={() => {
              setComposerProfessorId(null);
              setComposerPaperIds([]);
            }}
            hasGeminiKey={Boolean(settings?.has_gemini_key)}
            onError={setErrorMsg}
          />
        )}

        {tab === 'settings' && (
          <ProfileSettingsView
            settings={settings}
            onSettingsChanged={() => {
              void loadSettings();
              setRosterRefreshToken((n) => n + 1);
            }}
            onError={setErrorMsg}
          />
        )}
      </main>

      <ProfessorDrawer
        professorId={inspectedProfessorId}
        hasGeminiKey={Boolean(settings?.has_gemini_key)}
        onClose={() => setInspectedProfessorId(null)}
        onDraftEmail={handleOpenComposer}
        onError={setErrorMsg}
      />
    </div>
  );
}
