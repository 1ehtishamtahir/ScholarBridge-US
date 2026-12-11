# US CS/Tech University Faculty Discovery & Scholarship Outreach Tool — Design Document

**Date:** 2026-12-11
**Status:** Ready for User Approval
**Size:** Project (full-stack local web application)

---

## 1. Intent & Why

A prospective student wants to reach out to Computer Science and technology professors across US universities to inquire about scholarships and funded positions (such as funded MS/PhD admission, research assistantships, or research fellowships).

Doing this manually across US universities is slow and error-prone: finding relevant CS/tech faculty at each school, verifying their ORCID or Google Scholar profile, reading recent papers to understand what their lab actually works on right now, tracking down their official email or LinkedIn, drafting genuinely tailored emails that connect the student's background to specific papers, and remembering who has already been contacted.

This tool puts discovery, paper-based research-interest analysis, on-demand contact enrichment, personalized scholarship email drafting, and outreach tracking into one local web application that runs for **\$0**.

---

## 2. Goals, Non-Goals, and Anti-Goals

### Goals
- **US University & CS/Tech Faculty Discovery:** Search US colleges and universities by name or state, and search Computer Science / technology faculty either inside a chosen university or directly across US universities by research topic/keyword.
- **Rich Academic Profiles:** For each professor, display institution, department/role (when available), ORCID, Google Scholar ID/profile link, LinkedIn link, email, office/phone contact (when publicly listed), personal/lab homepage, recent papers (title, year, venue, citation count, abstract, DOI/link), and a plain-English summary of their research interests derived from their papers.
- **On-Demand Contact Enrichment:** Look up public emails, homepages, Google Scholar IDs, LinkedIn URLs, and department roles on demand (single professor or small shortlisted batch) using free public APIs and university faculty pages—never requiring a bulk crawl of all ~4,000 US schools.
- **Personalized Scholarship Email Drafting:** Store the student's own profile once (target degree, current background, skills, projects, research interests, CV link) and draft scholarship outreach emails that reference 1–2 specific recent papers from that professor.
- **Safe Outreach & Tracking:** Let the student edit drafts in-app, copy them, open them pre-filled in Gmail Web Compose or their default mail app (`mailto:`), or export `.eml` files—paired with a local pipeline tracker (`New → Shortlisted → Drafted → Sent → Replied → Archived`) and CSV export.
- **Zero-Cost Local Operation:** Run locally on Windows with **\$0 required cost** and **zero required API keys**, while optionally letting the student plug in free-tier keys (OpenAlex free API key, Google Gemini free-tier API key) in Settings for higher search throughput and AI-written summaries/drafts.

### Non-Goals
- Pre-scraping all ~4,000 US universities and tens of thousands of faculty pages upfront.
- Automated bulk email sending (no unattended SMTP blasts or auto-follow-ups).
- Bypassing LinkedIn login walls, CAPTCHAs, or anti-bot protections.
- Multi-user authentication, cloud hosting, or SaaS deployment.
- Replacing Gmail/Outlook as a full inbox client (sending and reply reading stay in the student's own email client).

### Anti-Goals (Failure Modes to Avoid)
- **Generic spam emails:** Drafts that ignore the professor's actual papers or the student's real profile.
- **Fabricated contact data:** Guessing email addresses (`first.last@univ.edu`) or inventing LinkedIn/Scholar URLs without clearly marking them as unverified or sourced. Every saved email/link must show its provenance (`ORCID`, `Faculty Page`, or `Manual`), and missing items must provide one-click search links instead of guesses.
- **Quota burn:** Re-fetching the same OpenAlex/ORCID records on every page load. Local SQLite caching must protect free-tier daily budgets.
- **Friction-heavy startup:** Requiring multiple terminals or manual dev commands every time the user opens the tool on Windows.

---

## 3. Constraints

- **Budget:** Strictly \$0 required. Only free public APIs and local storage.
- **Runtime Environment:** Windows desktop with Python 3.12 and Node.js/npm already installed.
- **Free Data Source Realities:**
  - **CSRankings Open Dataset (`emeryberger/CSrankings` on GitHub):** Community-maintained, 100% free CSV roster of verified Computer Science faculty (Name, Affiliation, Homepage URL, Google Scholar ID, and ORCID where listed) plus institution country metadata. Covers major US research universities' CS departments with high faculty precision, while excluding smaller non-R1 colleges and non-CS tech departments.
  - **OpenAlex API:** Covers all ~4,000 US colleges and universities and all tech disciplines (CS, ECE, IT, Data Science, Cybersecurity, Robotics). Anonymous (keyless) access works out of the box with a \$0.10/day budget (10 req/s); registering a free OpenAlex API key raises the budget 10× to \$1.01/day (30 req/s) and unlocks deeper cursor pagination. Because OpenAlex indexes all publishing authors (students, postdocs, and alumni alongside faculty), OpenAlex-only results must be clearly badged and offer an adjustable "Likely Faculty" filter. Responses must be cached locally in SQLite, and the UI should surface rate-limit status and an optional free-key setting.
  - **ORCID Public API v3 (`https://pub.orcid.org/v3.0/`):** Free without authentication (25,000 reads/day per IP, 12 req/s). Returns public emails, researcher URLs (often including Google Scholar, LinkedIn, and personal/lab websites), biography, and employment/department titles when publicly shared.
  - **Semantic Scholar Graph API (public tier):** Optional free fallback to fetch paper abstracts/TLDRs or author homepage links when OpenAlex lacks an abstract.
  - **University Faculty Pages & Public Web Lookup:** Polite, rate-limited HTTP fetching of public `.edu` faculty/lab pages (standard timeouts, no CAPTCHA bypass, no headless-browser evasion) to extract `.edu` emails (including simple text obfuscations like `name [at] dept [dot] edu`), phone/office contact strings, Google Scholar IDs (`citations?user=...`), and LinkedIn URLs (`linkedin.com/in/...`).
  - **LinkedIn & Google Scholar:** Neither offers a free scraping-friendly API; LinkedIn actively blocks automated scraping. Google Scholar IDs are populated directly from CSRankings when available, or extracted from ORCID and faculty/lab pages; LinkedIn URLs are extracted from ORCID and faculty/lab pages when present. Whenever either is missing, the UI always provides verified one-click search links (`Google Scholar`, `LinkedIn`, `University Site Search`) plus manual edit fields so the student can paste what they find.

---

## 4. Approaches Considered

| Approach | Summary | Trade-offs | Decision |
|---|---|---|---|
| **1. Local Web App (Python FastAPI + React UI + SQLite)** | Dedicated single-user web app served locally on one port. Python FastAPI handles academic APIs, polite HTML parsing, caching, and SQLite; React UI handles discovery, professor inspection, side-by-side email drafting, and outreach tracking. | Slightly more code than a single-script dashboard, but delivers a fast, responsive workflow built specifically for inspecting papers, tailoring emails, and tracking dozens of scholarship applications. | **Selected by user** |
| **2. All-Python Dashboard (Streamlit + SQLite)** | Single Python codebase with sidebar filters, professor tables, and expandable paper/draft panels. | Simpler stack with no JS build step, but full-page reruns on clicks make interactive drafting and pipeline tracking clunky. | Rejected |
| **3. Python CLI + CSV / `.eml` Export** | Command-line queries exporting Excel/CSV sheets and `.eml` draft files. | Strong for bulk spreadsheet users, but lacks an interactive UI for reading papers, refining drafts, and managing outreach status in one place. | Rejected |

---

## 5. Decisions Made

### Decided by the User
- **Identifier:** ORCID (not NASA OSDR) alongside Google Scholar ID/link.
- **Purpose:** Scholarship / funded-position outreach to US CS & tech professors.
- **Target Scope:** US universities, Computer Science and tech departments.
- **Requested Data:** Contact info, email, LinkedIn, ORCID, Google Scholar ID, research papers, research interests inferred from papers.
- **Budget:** 100% free setup.
- **Application Shape:** Local Web App (Python FastAPI + React UI + SQLite).
- **Faculty Discovery Strategy:** Hybrid — anchor CS faculty discovery with the free open-source **CSRankings** verified US CS professor roster (providing verified professors, official homepages, Google Scholar IDs, and ORCIDs), and fall back seamlessly to **OpenAlex** (with an adjustable "Likely Faculty" filter) for US universities not covered by CSRankings and for non-CS tech departments (ECE, IT, Data Science, Cybersecurity, Robotics).

### Proposed by Assistant (Calls Made Unless User Overrides)
- **Dual Discovery Mode:** Support both *University-first* browsing (search/filter US universities by name or state → inspect their CS/tech faculty) and *Topic-first* discovery (enter CS/tech research keywords like "computer vision", "cybersecurity", "LLM systems" → find matching faculty across US universities, optionally filtered by state).
- **CS/Tech Department Scope:** Filter academic authors/works using OpenAlex CS & tech domains/fields/subfields (Computer Science, Artificial Intelligence, Computer Networks, Information Systems, Software Engineering, Cybersecurity, Robotics, Computer Engineering / ECE, Data Science) plus optional department-name matching from ORCID/faculty pages.
- **On-Demand Enrichment:** Run heavy contact enrichment (ORCID lookup + university homepage discovery & scraping) when the user opens a professor's detail view or triggers "Enrich" on a single professor or small shortlisted batch (capped per batch, e.g., up to 20 at a time, with progress feedback) rather than scraping every search result automatically.
- **Email Drafting Engine (Zero-Key + Optional Free AI):**
  - *Default (zero keys):* Deterministic paper-aware templates tailored to scholarship outreach (Funded PhD/MS Inquiry, Research Assistantship, Fellowship/Scholarship Supervision, Polite Follow-Up) that interpolate the student's profile, the professor's inferred research themes, and 1–2 user-selected recent papers (title, year, key topic/abstract snippet).
  - *Optional free upgrade:* If the user adds a free-tier Google Gemini API key in Settings, they can click "Polish / Generate with AI" to synthesize a concise research-interest paragraph and write a natural, bespoke scholarship email grounded strictly in the professor's actual papers and the student's saved profile.
- **Safe Email Handoff (No Auto-Send):** Every draft supports in-app editing, Copy Subject/Body, **Open in Gmail** (pre-filled Gmail web compose URL), **Open in Mail App** (`mailto:`), and **Download `.eml`**.
- **Outreach Pipeline & CSV Export:** Track each saved professor through `New → Shortlisted → Drafted → Sent → Replied → Archived`, with free-text notes, follow-up reminder date, and one-click CSV export of shortlisted/tracked professors.
- **Single-Command Windows Startup:** FastAPI serves both `/api/*` and the built React production bundle on `http://localhost:8000` (with a `start.bat` / `run.py` launcher that opens the browser automatically).

---

## 6. User Workflows & Views

### View 1: Discover (Universities & CS/Tech Faculty)
- **Mode A — Search by University:** Search US universities by name or filter by US state (all 50 states + DC). Selecting a university loads its **Verified CS Faculty** from the local CSRankings roster first (when available for that school), with a toggle/tab to also browse or fall back to **OpenAlex CS & Tech Researchers** (covering smaller US colleges and non-CS tech departments like ECE, IT, Data Science, and Cybersecurity, with an optional "Likely Faculty" filter toggle based on recent/senior authorship).
- **Mode B — Search by Research Topic:** Enter a topic or keyword (e.g., "federated learning", "formal verification", "human-computer interaction") with optional US state, university, or **"Verified CS Faculty Only" vs "All US Tech Researchers"** filter to discover matching professors across the US.
- **Professor Result Card:** Name, source badge (`Verified CS Faculty` vs `OpenAlex Researcher`), university, department/role (if known), top 3–5 inferred research topics, paper count & citations (hydrated on demand or from OpenAlex), ORCID & Google Scholar badges, contact availability indicators (Email / Homepage / Scholar / LinkedIn), and quick actions: **Inspect**, **Shortlist**, **Enrich**.

### View 2: Professor Profile & Paper Inspector
- **Header & Contact Card:** Name, university, department/title, pipeline status dropdown, and contact fields:
  - Email(s) with source badge (`ORCID`, `Faculty Page`, `Manual`) + inline edit
  - Phone / office location (when found) + inline edit
  - Personal / Lab homepage link
  - ORCID ID (linked to `orcid.org/{id}`)
  - Google Scholar ID & profile link (or one-click Scholar search link if not found)
  - LinkedIn URL (or one-click LinkedIn search link if not found)
  - **"Enrich Contact Info"** button showing step-by-step enrichment results (ORCID → Homepage Lookup → Page Extraction) and timestamps.
- **Research Interests (Paper-Derived):** Ranked research topics/subfields with paper counts plus a concise plain-English summary derived from their recent papers (refreshed optionally via free Gemini AI if configured).
- **Recent Research Papers:** List of recent and notable papers (title, year, venue, citations, expandable abstract, DOI/open-access link) with checkboxes to pick 1–2 papers to highlight in the scholarship email, and a **"Draft Scholarship Email"** button.

### View 3: Outreach Pipeline & Email Composer
- **Pipeline List:** Filter by status (`All`, `Shortlisted`, `Drafted`, `Sent`, `Replied`, `Archived`), university, or search query; displays professor, university, email, status badge, last updated, follow-up date, and **Export CSV** button.
- **Split-Pane Email Composer:**
  - *Left panel:* Professor quick context (interests summary, selected papers with titles/years/abstract snippets, contact links, notes, status & follow-up date).
  - *Right panel:* Draft controls (Template type, Tone, selected papers, "Generate Draft", optional "Enhance with Free Gemini AI"), editable `To`, `Subject`, and `Body` fields, draft history/auto-save, and action buttons (**Copy Email**, **Open in Gmail**, **Open in Mail App**, **Download `.eml`**, **Mark as Sent**).

### View 4: My Profile & Settings
- **Student Profile (saved locally):** Full name, email, current degree & university, GPA/academic standing, target degree (`BS`, `MS`, `PhD`, `Research Internship`), target admission term (e.g., Fall 2027), research interests, technical skills, key projects/publications summary, and links (CV/Resume URL, GitHub, LinkedIn, Portfolio).
- **Optional Free API Keys, Roster Sync & Cache Settings:**
  - CSRankings Verified US CS Faculty Roster status (count of loaded universities/faculty + "Sync / Refresh Roster" button).
  - OpenAlex Free API Key (optional, with instructions linking to free signup + live remaining daily budget readout when available).
  - Google Gemini Free-Tier API Key (optional, for AI research summaries and email drafting, with "Test Key" button).
  - Cache controls (view cached entries count, clear stale cache).

---

## 7. Data Pipeline & Local Storage

### Enrichment Pipeline (On-Demand)
1. **Verified CS Faculty Roster (CSRankings Sync):** On first launch (and refreshable from Settings), download and cache the public `emeryberger/CSrankings` CSV + country mapping into SQLite, filtered to US institutions. Each imported faculty record immediately supplies verified name, affiliation, homepage URL, Google Scholar ID (when not `NOSCHOLARPAGE`), and ORCID (when present), and is mapped lazily to its OpenAlex institution/author ID on inspect or enrich.
2. **Academic Core (OpenAlex):** Resolve US universities (`institutions`), CS/tech authors (`authors` — for non-CSRankings schools, non-CS tech departments, topic-first discovery, and hydrating CSRankings faculty with papers/metrics), and recent papers (`works`, reconstructing abstracts from `abstract_inverted_index`). Cache responses in SQLite with a TTL (e.g., 7 days for university/author metadata, 3 days for works) so repeat views make zero network calls. For OpenAlex-only discovery, expose an optional "Likely Faculty" filter (e.g., multi-year active publishing or last-author activity) without hiding new Assistant Professors when toggled off.
3. **Abstract Fallback (Semantic Scholar, optional on-demand):** If selected papers lack abstracts in OpenAlex, look up by DOI/title on Semantic Scholar's free public API.
4. **ORCID Enrichment (`pub.orcid.org/v3.0/{orcid}`):** Using the ORCID from CSRankings or OpenAlex (or an unambiguous name + institution ORCID search if missing), pull public emails, researcher URLs (identifying Google Scholar ID via `user=` query param, LinkedIn via `linkedin.com/in/`, and personal/lab homepage), biography, and latest employment department/title.
5. **University Faculty Page Lookup & Extraction:**
   - Start from the homepage URL already known from CSRankings or ORCID (if any); otherwise run a polite free web lookup scoped to the university's domain (from OpenAlex institution `homepage_url`) + professor's name.
   - Fetch up to 2 high-confidence candidate pages (e.g., personal lab page + department faculty bio) with strict timeouts (e.g., 8s) and respectful User-Agent.
   - Parse HTML safely to extract `.edu`/academic emails (handling common de-obfuscation patterns like `[at]` / `(at)` and `[dot]`), office/phone text near contact headings, Google Scholar links/IDs, and LinkedIn links.
   - Record the exact `source_url` for any extracted detail; never overwrite user-entered manual values unless explicitly requested.
6. **Graceful Degradation:** If web search or a university site rate-limits, times out, or hides contact details behind JS/forms, return partial results cleanly with a clear status note and working fallback search links (University Directory, Google Scholar, LinkedIn).

### Local Persistence (SQLite)
Stored in `data/outreach.db` (single file, zero external DB setup):
- `universities` — cached US institutions (OpenAlex ID, ROR, CSRankings affiliation name alias, name, state, city, homepage URL, works count, has_verified_cs_roster flag).
- `professors` — discovered/saved faculty (source type `csrankings` | `openalex`, OpenAlex ID, university FK, name, department/title, ORCID, Google Scholar ID & URL, LinkedIn URL, homepage URL, email, contact details, source provenance metadata, inferred topics JSON, interest summary, pipeline status, notes, follow-up date, last enriched timestamp).
- `papers` — cached papers per professor (OpenAlex Work ID, DOI, title, year, venue, cited_by_count, abstract, topics JSON, URL).
- `student_profile` — single-row student profile used to personalize drafts.
- `email_drafts` — saved drafts per professor (template type, cited paper IDs, subject, body, generation mode, timestamps).
- `api_cache` — keyed HTTP response cache with expiry timestamps to protect free API limits.
- `app_settings` — local optional free API keys, CSRankings last-synced timestamp, and UI preferences.

---

## 8. What's Left to the Builder

The builder is free to settle these implementation details cleanly:
- Exact backend package choices (e.g., FastAPI + `httpx` + `beautifulsoup4` + `aiosqlite` or SQLAlchemy/sqlite3, Pydantic v2 models).
- Exact frontend stack & styling (React + Vite + TypeScript + Tailwind or clean CSS, component layout, responsive behavior, visual polish).
- Exact OpenAlex filter queries for CS/tech fields/topics, pagination handling (gracefully handling keyless page-1 vs keyed cursor pagination), and backoff/retry logic.
- Exact free web-search fallback mechanism (e.g., DuckDuckGo HTML endpoint + university homepage link traversal) and HTML contact-extraction heuristics.
- Exact scholarship email template copy and Gemini prompt engineering (keeping drafts concise, respectful, specific to cited papers, and free of hype).
- Automated test coverage (unit tests for contact extraction, abstract reconstruction, research-interest synthesis, email template generation, caching, and API endpoints with mocked HTTP responses).
