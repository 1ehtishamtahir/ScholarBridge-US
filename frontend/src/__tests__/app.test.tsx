import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { vi, describe, it, expect, beforeEach } from 'vitest';
import App from '../App';

const mockStates = {
  states: [
    { code: 'CA', name: 'California' },
    { code: 'MA', name: 'Massachusetts' },
  ],
};

const mockSettingsEmpty = {
  has_openalex_key: false,
  openalex_key_preview: null,
  has_gemini_key: false,
  gemini_key_preview: null,
  openalex_budget: {},
  csrankings_universities_count: 0,
  csrankings_faculty_count: 0,
  csrankings_last_synced: null,
  cache_stats: { total_entries: 0, active_entries: 0, expired_entries: 0 },
};

const mockProf = {
  id: 1,
  source_type: 'csrankings',
  openalex_id: 'A1',
  university_id: 10,
  university_name: 'Massachusetts Institute of Technology',
  university_state: 'MA',
  name: 'Regina Barzilay',
  department: 'Computer Science',
  title: 'Professor',
  orcid: '0000-0001-2345-6789',
  scholar_id: 'abc123XYZ',
  scholar_url: 'https://scholar.google.com/citations?user=abc123XYZ',
  linkedin_url: 'https://www.linkedin.com/in/regina-barzilay',
  homepage_url: 'https://people.csail.mit.edu/regina/',
  email: 'regina@csail.mit.edu',
  phone_office: 'Stata 32-G',
  works_count: 150,
  cited_by_count: 24000,
  topics: [{ name: 'Natural Language Processing', count: 12 }],
  interest_summary: 'NLP and AI for healthcare.',
  pipeline_status: 'shortlisted',
  notes: 'Great fit',
  follow_up_date: null,
  last_enriched_at: '2026-12-11T00:00:00Z',
  updated_at: '2026-12-11T00:00:00Z',
};

const mockProfDetail = {
  ...mockProf,
  provenance: { email: { source: 'scraped_faculty_page', url: 'https://people.csail.mit.edu/regina/' } },
  papers: [
    {
      id: 100,
      professor_id: 1,
      openalex_work_id: 'W100',
      doi: 'https://doi.org/10.1234/test',
      title: 'Molecular AI for Oncology',
      year: 2025,
      venue: 'NeurIPS',
      cited_by_count: 88,
      abstract: 'Deep learning models for early cancer detection.',
      topics: ['AI for Healthcare'],
      url: 'https://doi.org/10.1234/test',
    },
  ],
  drafts: [
    {
      id: 50,
      professor_id: 1,
      template_type: 'funded_phd_ms',
      tone: 'professional',
      paper_ids: [100],
      subject: 'Prospective MS Student — Molecular AI',
      body: 'Dear Prof. Barzilay,\n\nI loved Molecular AI for Oncology.',
      generation_mode: 'template',
      gmail_url: 'https://mail.google.com/mail/?view=cm&fs=1&to=regina%40csail.mit.edu',
      mailto_url: 'mailto:regina@csail.mit.edu?subject=Prospective',
      created_at: '2026-12-11T00:00:00Z',
      updated_at: '2026-12-11T00:00:00Z',
    },
  ],
  fallback_links: {
    google_scholar: 'https://scholar.google.com/scholar?q=Regina+Barzilay',
    linkedin: 'https://www.linkedin.com/search/results/people/?keywords=Regina+Barzilay',
    university_directory: 'https://duckduckgo.com/?q=mit+Regina+Barzilay',
  },
};

function setupFetchMock() {
  globalThis.fetch = vi.fn(async (input: RequestInfo | URL) => {
    const url = String(input);
    const ok = (data: unknown) =>
      new Response(JSON.stringify(data), {
        status: 200,
        headers: { 'Content-Type': 'application/json' },
      });

    if (url.includes('/api/states')) return ok(mockStates);
    if (url.includes('/api/settings')) return ok(mockSettingsEmpty);
    if (url.includes('/api/profile')) return ok({ full_name: 'Ehtisham', target_degree: 'MS' });
    if (url.includes('/api/universities')) {
      return ok({
        universities: [
          {
            id: 10,
            name: 'Massachusetts Institute of Technology',
            state: 'MA',
            city: 'Cambridge',
            has_verified_cs_roster: true,
            verified_faculty_count: 1,
            works_count: 300000,
          },
        ],
      });
    }
    if (url.includes('/api/discover/topic')) {
      return ok({
        topic: 'healthcare',
        professors: [mockProf],
        source_breakdown: { verified_cs_faculty: 1, openalex_researchers: 0 },
      });
    }
    if (url.includes('/api/pipeline')) {
      return ok({
        professors: [mockProf],
        counts: { new: 0, shortlisted: 1, drafted: 0, sent: 0, replied: 0, archived: 0 },
      });
    }
    if (url.includes('/api/professors/1')) return ok(mockProfDetail);
    return ok({});
  }) as unknown as typeof fetch;
}

describe('ScholarBridge US App', () => {
  beforeEach(() => {
    setupFetchMock();
  });

  it('renders navigation tabs and first-run CSRankings roster banner', async () => {
    render(<App />);
    expect(screen.getByRole('button', { name: /Discover/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Outreach Pipeline/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Profile & Settings/i })).toBeInTheDocument();

    await waitFor(() => {
      expect(screen.getByText(/Sync Verified US CS Faculty Roster/i)).toBeInTheDocument();
    });
  });

  it('discovers professors by research topic and opens inspector drawer', async () => {
    render(<App />);

    fireEvent.click(screen.getByRole('button', { name: /By Research Topic/i }));
    const input = screen.getByPlaceholderText(/e\.g\., computer vision/i);
    fireEvent.change(input, { target: { value: 'healthcare' } });
    fireEvent.click(screen.getByRole('button', { name: /Search Faculty/i }));

    await waitFor(() => {
      expect(screen.getByText('Regina Barzilay')).toBeInTheDocument();
      expect(screen.getByText('Verified CS Faculty')).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole('button', { name: /Inspect/i }));
    await waitFor(() => {
      expect(screen.getByText(/Molecular AI for Oncology/i)).toBeInTheDocument();
    });
  });

  it('opens split-pane composer in Outreach Pipeline with Gmail, Mailto, and .eml actions', async () => {
    render(<App />);

    fireEvent.click(screen.getByRole('button', { name: /Outreach Pipeline/i }));
    await waitFor(() => {
      expect(screen.getByText('Regina Barzilay')).toBeInTheDocument();
    });

    fireEvent.click(screen.getByText('Regina Barzilay'));
    await waitFor(() => {
      expect(screen.getByRole('button', { name: /Copy Email/i })).toBeInTheDocument();
      expect(screen.getByRole('link', { name: /Open in Gmail/i })).toBeInTheDocument();
      expect(screen.getByRole('link', { name: /Open in Mail App/i })).toBeInTheDocument();
      expect(screen.getByRole('button', { name: /Download \.eml/i })).toBeInTheDocument();
    });

    // Review I5: editing subject updates Gmail link live before clicking Save
    const subjectInput = screen.getByDisplayValue('Prospective MS Student — Molecular AI');
    fireEvent.change(subjectInput, { target: { value: 'Live Edited Subject' } });
    const gmailLink = screen.getByRole('link', { name: /Open in Gmail/i });
    expect(gmailLink.getAttribute('href')).toContain('Live%20Edited%20Subject');
  });

  it('defaults empty target_degree to MS in Profile & Settings instead of saving empty string', async () => {
    // Audit #7
    const origFetch = globalThis.fetch;
    let savedBody: Record<string, unknown> | null = null;
    globalThis.fetch = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.includes('/api/profile') && init?.method === 'PUT') {
        savedBody = JSON.parse(String(init.body));
        return new Response(JSON.stringify(savedBody), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (url.includes('/api/profile')) {
        return new Response(
          JSON.stringify({ full_name: 'Student A', target_degree: '' }),
          { status: 200, headers: { 'Content-Type': 'application/json' } }
        );
      }
      return origFetch(input, init);
    }) as unknown as typeof fetch;

    render(<App />);
    fireEvent.click(screen.getByRole('button', { name: /Profile & Settings/i }));

    await waitFor(() => {
      expect(screen.getByDisplayValue('Student A')).toBeInTheDocument();
    });
    fireEvent.click(screen.getByRole('button', { name: /Save Profile/i }));
    await waitFor(() => {
      expect(savedBody).not.toBeNull();
      expect(savedBody?.target_degree).toBe('MS');
    });
  });

  it('formats FastAPI 422 validation detail arrays cleanly instead of [object Object]', async () => {
    const origFetch = globalThis.fetch;
    globalThis.fetch = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.includes('/api/universities')) {
        return new Response(
          JSON.stringify({
            detail: [
              {
                loc: ['query', 'limit'],
                msg: 'Input should be less than or equal to 100',
              },
            ],
          }),
          { status: 422, headers: { 'Content-Type': 'application/json' } }
        );
      }
      return origFetch(input, init);
    }) as unknown as typeof fetch;

    render(<App />);
    await waitFor(() => {
      const alert = screen.getByRole('alert');
      expect(alert.textContent).not.toContain('[object Object]');
      expect(alert.textContent).toContain('Input should be less than or equal to 100');
    });
  });
});
