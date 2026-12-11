# US CS/Tech University Faculty Discovery & Scholarship Outreach Tool Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a 100% free local web application (FastAPI + React/Vite + SQLite) that discovers US Computer Science & tech faculty via a hybrid CSRankings + OpenAlex pipeline, enriches contacts on demand from ORCID and public `.edu` pages, summarizes paper-derived research interests, drafts personalized scholarship outreach emails, and tracks outreach progress.

**Architecture:** Python 3.12 FastAPI backend handles SQLite persistence (`data/outreach.db`), CSRankings CSV ingestion, cached OpenAlex/ORCID/Semantic Scholar API calls, polite faculty-page HTML contact extraction, and deterministic + optional free-tier Gemini email drafting. A React + TypeScript frontend builds to `frontend/dist` and is served by FastAPI on a single local port (`http://localhost:8000`) via a one-click Windows launcher.

**Tech Stack:** Python 3.12, FastAPI, Uvicorn, Pydantic v2, `httpx`, `beautifulsoup4`, SQLite3 (`sqlite3`), Pytest; React 18, TypeScript, Vite, Vitest, React Testing Library.

**Spec:** `docs/superpowers/specs/2026-12-11-us-cs-scholarship-outreach-design.md`

## Global Constraints

- **Zero required cost & zero required keys:** Core discovery, enrichment, interest summaries, and email drafting must work with `$0` and no API keys configured; OpenAlex free API key and Google Gemini free-tier API key are strictly optional in Settings.
- **No fabricated contacts:** Every extracted email, phone/office, Scholar ID, or LinkedIn URL must record its provenance (`csrankings`, `verified_orcid`, `scraped_faculty_page`, `manual`); missing contacts must expose one-click search links instead of guessed addresses.
- **No auto-sending & no anti-bot evasion:** Never send emails via SMTP automatically; never bypass CAPTCHAs, LinkedIn login walls, or headless-browser protections.
- **Local Windows runtime:** Must run on Windows with Python 3.12 and Node.js, persisting all state to `data/outreach.db` and launching from a single command (`python run.py` or `start.bat`) on `http://localhost:8000`.
- **Quota protection:** All OpenAlex, ORCID, and Semantic Scholar responses must pass through SQLite `api_cache` with TTLs before making outbound requests.
- **Pipeline statuses (exact values):** `new`, `shortlisted`, `drafted`, `sent`, `replied`, `archived`.

## Review Focus

1. **CSRankings CSV drift & sentinel values:** Missing optional `orcid` column, `NOSCHOLARPAGE` sentinel, non-US institutions, and malformed rows must parse cleanly without failing sync (tested in Task 2).
2. **OpenAlex 429 rate-limit & missing abstracts:** HTTP 429 responses must return structured rate-limit metadata instead of unhandled 500s, cached entries must avoid network calls, and `abstract_inverted_index: None` must safely produce `""` (tested in Task 3).
3. **Obfuscated/noisy faculty pages & manual-edit preservation:** Contact extraction must de-obfuscate `user [at] cs [dot] edu`, skip false-positive asset/role emails (`icon@2x.png`, `webmaster@`), abort safely on non-HTML or timeouts, and never overwrite `manual` fields on re-enrich (tested in Task 5).
4. **Incomplete student profile or zero selected papers when drafting:** Draft generation must substitute readable `[Bracketed Placeholders]` and topic-level fallbacks without ever emitting `None`/`undefined`, and Gmail/`mailto:` links must percent-encode `&`, `?`, and newlines cleanly (tested in Task 6).
5. **US university name aliases across CSRankings and OpenAlex:** Common aliases (`MIT` ↔ `Massachusetts Institute of Technology`, `UC Berkeley` ↔ `University of California, Berkeley`) must normalize to a single `universities` row instead of duplicating universities or losing verified faculty (tested in Task 2 and Task 4).

---

## File Map

- `requirements.txt`, `.gitignore`, `run.py`, `start.bat`: Python deps, git hygiene, single-command Windows launcher.
- `backend/config.py`: Constants, file paths, API base URLs, cache TTLs, US state map.
- `backend/db.py`: SQLite schema initialization, connection management, typed repository helpers, and `api_cache` CRUD.
- `backend/models.py`: Pydantic v2 DTOs shared across services and routes.
- `backend/services/csrankings.py`: Download/parse `emeryberger/CSrankings` CSVs + US filtering + university alias normalization.
- `backend/services/openalex.py`: Cached OpenAlex HTTP client, rate-limit header tracking, institution/works/author queries, abstract reconstruction.
- `backend/services/discovery.py`: Hybrid Mode A (University/State) and Mode B (Topic) discovery with `Verified CS Faculty` prioritization and OpenAlex `Likely Faculty` filter.
- `backend/services/enrichment.py`: On-demand ORCID Public API v3 + Semantic Scholar abstract fallback + polite `.edu` faculty page HTML extractor + fallback search link builder.
- `backend/services/interests.py`: Paper-derived topic ranking and plain-English research interest synthesis (deterministic + optional free Gemini).
- `backend/services/drafting.py`: Paper-aware scholarship email templates + optional free Gemini rewrite + Gmail/`mailto:` URL builders.
- `backend/services/export.py`: RFC 5322 `.eml` draft builder and CSV pipeline export.
- `backend/api/app.py`, `routes_discover.py`, `routes_professors.py`, `routes_outreach.py`, `routes_settings.py`: FastAPI REST API + SPA static serving.
- `frontend/`: Vite + React + TypeScript SPA with 4 views (`DiscoverView`, `ProfessorDrawer`, `PipelineView`, `ProfileSettingsView`) and Vitest suite.

---

### Task 1: Project Scaffolding, SQLite Schema, & Cache Layer

**Files:**
- Create: `.gitignore`, `requirements.txt`, `backend/__init__.py`, `backend/config.py`, `backend/db.py`, `backend/models.py`
- Test: `tests/conftest.py`, `tests/test_db.py`

**Interfaces:**
- Produces:
  - `backend/config.py`: `DATA_DIR: Path`, `DEFAULT_DB_PATH: Path`, `PIPELINE_STATUSES: tuple[str, ...]`, `US_STATES: dict[str, str]`, `OPENALEX_BASE_URL: str`, `ORCID_BASE_URL: str`, `SEMANTIC_SCHOLAR_BASE_URL: str`, `CSRANKINGS_BASE_URL: str`, `CACHE_TTL_DAYS: dict[str, int]`
  - `backend/db.py`: `Database(db_path: Path)` with methods `init_schema()`, `get_cache(key: str) -> dict | None`, `set_cache(key: str, payload: dict, ttl_seconds: int) -> None`, `clear_expired_cache() -> int`, `cache_stats() -> dict`, `get_setting(key: str, default: str | None = None) -> str | None`, `set_setting(key: str, value: str | None) -> None`, `get_student_profile() -> dict`, `save_student_profile(data: dict) -> dict`
  - `backend/models.py`: Pydantic models `UniversityOut`, `PaperOut`, `ProfessorSummary`, `ProfessorDetail`, `ProfessorManualUpdate`, `EnrichmentResult`, `StudentProfile`, `DraftRequest`, `DraftOut`, `SettingsOut`, `SettingsUpdate`

- [ ] **Step 1: Initialize git repo, `.gitignore`, and `requirements.txt`**

Initialize git (`git init`) if not already a repo. Create `.gitignore` ignoring `.venv/`, `__pycache__/`, `*.pyc`, `data/*.db`, `frontend/node_modules/`, `frontend/dist/`, `.pytest_cache/`. Create `requirements.txt` with `fastapi`, `uvicorn[standard]`, `httpx`, `beautifulsoup4`, `pydantic>=2.0`, `pytest`, `pytest-asyncio`. Create a local venv or install into Python 3.12 (`python -m venv .venv` and `.venv\Scripts\pip install -r requirements.txt`).

- [ ] **Step 2: Write the failing DB and cache tests in `tests/conftest.py` and `tests/test_db.py`**

```python
def test_schema_creates_all_required_tables(db):
    tables = db.list_tables()
    for name in ("universities", "professors", "papers", "student_profile", "email_drafts", "api_cache", "app_settings"):
        assert name in tables

def test_cache_roundtrip_and_expiry(db):
    db.set_cache("openalex:test", {"ok": True}, ttl_seconds=60)
    assert db.get_cache("openalex:test") == {"ok": True}
    db.set_cache("openalex:expired", {"old": True}, ttl_seconds=-1)
    assert db.get_cache("openalex:expired") is None
    assert db.clear_expired_cache() >= 1

def test_student_profile_and_settings_persist(db):
    saved = db.save_student_profile({"full_name": "Ali Khan", "target_degree": "PhD", "skills": "PyTorch, CUDA"})
    assert saved["full_name"] == "Ali Khan"
    assert db.get_student_profile()["target_degree"] == "PhD"
    db.set_setting("openalex_api_key", "test-key")
    assert db.get_setting("openalex_api_key") == "test-key"
```

- [ ] **Step 3: Run tests to verify failure**

Run: `.venv\Scripts\pytest tests/test_db.py -v`
Expected: FAIL (`ModuleNotFoundError: No module named 'backend'`)

- [ ] **Step 4: Implement `backend/config.py`, `backend/db.py`, and `backend/models.py`**

Create `backend/db.py` using stdlib `sqlite3` with WAL mode and foreign keys enabled. Schema tables:
- `universities(id INTEGER PK, openalex_id TEXT UNIQUE, ror TEXT, csrankings_name TEXT, name TEXT NOT NULL, normalized_name TEXT NOT NULL, state TEXT, city TEXT, homepage_url TEXT, works_count INTEGER DEFAULT 0, has_verified_cs_roster INTEGER DEFAULT 0)`
- `professors(id INTEGER PK, source_type TEXT NOT NULL, openalex_id TEXT UNIQUE, university_id INTEGER REFERENCES universities(id), name TEXT NOT NULL, normalized_name TEXT NOT NULL, department TEXT, title TEXT, orcid TEXT, scholar_id TEXT, scholar_url TEXT, linkedin_url TEXT, homepage_url TEXT, email TEXT, phone_office TEXT, provenance_json TEXT DEFAULT '{}', works_count INTEGER DEFAULT 0, cited_by_count INTEGER DEFAULT 0, topics_json TEXT DEFAULT '[]', interest_summary TEXT, pipeline_status TEXT DEFAULT 'new', notes TEXT DEFAULT '', follow_up_date TEXT, last_enriched_at TEXT, updated_at TEXT)`
- `papers(id INTEGER PK, professor_id INTEGER NOT NULL REFERENCES professors(id) ON DELETE CASCADE, openalex_work_id TEXT, doi TEXT, title TEXT NOT NULL, year INTEGER, venue TEXT, cited_by_count INTEGER DEFAULT 0, abstract TEXT DEFAULT '', topics_json TEXT DEFAULT '[]', url TEXT, UNIQUE(professor_id, openalex_work_id))`
- `student_profile(id INTEGER PK CHECK (id = 1), full_name TEXT, email TEXT, current_institution TEXT, current_degree TEXT, gpa TEXT, target_degree TEXT, target_term TEXT, research_interests TEXT, skills TEXT, projects_summary TEXT, cv_url TEXT, github_url TEXT, linkedin_url TEXT, portfolio_url TEXT, updated_at TEXT)`
- `email_drafts(id INTEGER PK, professor_id INTEGER NOT NULL REFERENCES professors(id) ON DELETE CASCADE, template_type TEXT NOT NULL, tone TEXT DEFAULT 'professional', paper_ids_json TEXT DEFAULT '[]', subject TEXT NOT NULL, body TEXT NOT NULL, generation_mode TEXT DEFAULT 'template', created_at TEXT, updated_at TEXT)`
- `api_cache(cache_key TEXT PK, payload_json TEXT NOT NULL, expires_at REAL NOT NULL, created_at REAL NOT NULL)`
- `app_settings(key TEXT PK, value TEXT)`

Define all Pydantic v2 schemas in `backend/models.py` matching the fields above.

- [ ] **Step 5: Run tests to verify pass**

Run: `.venv\Scripts\pytest tests/test_db.py -v`
Expected: PASS (3 passed)

- [ ] **Step 6: Commit**

```bash
git add .gitignore requirements.txt backend/ tests/ docs/
git commit -m "feat: scaffold backend, SQLite schema, models, and cache layer"
```

---

### Task 2: CSRankings US Verified CS Faculty Sync & University Alias Matching

**Files:**
- Create: `backend/services/__init__.py`, `backend/services/csrankings.py`
- Test: `tests/test_csrankings.py`

**Interfaces:**
- Consumes: `Database` (`backend/db.py`), `CSRANKINGS_BASE_URL` (`backend/config.py`)
- Produces:
  - `normalize_university_name(name: str) -> str`
  - `parse_country_info_csv(csv_text: str) -> set[str]` (returns set of US institution names where `countryabbrv.lower() == "us"`)
  - `parse_csrankings_csv(csv_text: str, us_institutions: set[str]) -> list[dict]` (keys: `name`, `affiliation`, `homepage_url`, `scholar_id`, `orcid`)
  - `async def sync_csrankings(db: Database, client: httpx.AsyncClient | None = None) -> dict` (returns `{"universities_synced": int, "faculty_synced": int, "synced_at": str}`)

- [ ] **Step 1: Write failing tests in `tests/test_csrankings.py` (including Review Focus #1 & #5)**

```python
def test_parse_handles_optional_orcid_sentinel_and_non_us():
    country_csv = "institution,region,countryabbrv\nMIT,northamerica,us\nETH Zurich,europe,ch\n"
    faculty_csv = (
        "name,affiliation,homepage,scholarid\n"
        "Regina Barzilay,MIT,https://people.csail.mit.edu/regina/,abc123XYZ\n"
        "New Prof,MIT,https://mit.edu/~new,NOSCHOLARPAGE\n"
        "Euro Prof,ETH Zurich,https://ethz.ch/~e,xyz999\n"
        "Bad Row Only One Column\n"
    )
    us = parse_country_info_csv(country_csv)
    rows = parse_csrankings_csv(faculty_csv, us)
    assert len(rows) == 2
    assert rows[0]["scholar_id"] == "abc123XYZ"
    assert rows[1]["scholar_id"] is None
    assert rows[0]["orcid"] is None

def test_parse_reads_optional_orcid_column_when_present():
    country_csv = "institution,region,countryabbrv\nStanford University,northamerica,US\n"
    faculty_csv = "name,affiliation,homepage,scholarid,orcid\nFei-Fei Li,Stanford University,https://profiles.stanford.edu/fei-fei-li,rDfyQnIAAAAJ,0000-0001-2345-6789\n"
    rows = parse_csrankings_csv(faculty_csv, parse_country_info_csv(country_csv))
    assert rows[0]["orcid"] == "0000-0001-2345-6789"

def test_university_alias_normalization_deduplicates_mit_and_uc_berkeley(db):
    assert normalize_university_name("MIT") == normalize_university_name("Massachusetts Institute of Technology")
    assert normalize_university_name("UC Berkeley") == normalize_university_name("University of California, Berkeley")
    # Syncing CSRankings after an OpenAlex university row exists updates the existing row instead of duplicating it
```

- [ ] **Step 2: Run tests to verify failure**

Run: `.venv\Scripts\pytest tests/test_csrankings.py -v`
Expected: FAIL (`ModuleNotFoundError`)

- [ ] **Step 3: Implement `backend/services/csrankings.py`**

Fetch `country-info.csv` and `csrankings.csv` from `https://raw.githubusercontent.com/emeryberger/CSrankings/gh-pages/` via `httpx.AsyncClient` (accepting injected client for mocked tests). Include a curated canonical alias map for major US CS abbreviations (`MIT`, `CMU`, `UC Berkeley`, `UCLA`, `UCSD`, `UCSB`, `UCI`, `UCD`, `UCSC`, `UCR`, `UMass Amherst`, `UT Austin`, `UIUC`, `UNC Chapel Hill`, `UW Madison`, `Georgia Tech`, `Caltech`, `NYU`, `USC`, `UPenn`, `UChicago`, `UMich`, `UW`, `UVA`, `OSU`, `PSU`, `ASU`, `NCSU`, `VT`, `RIT`, `RPI`, `WPI`, `Northeastern`, etc.) plus punctuation/case folding in `normalize_university_name()`. Upsert into `universities` (`has_verified_cs_roster=1`, matching by `normalized_name`) and `professors` (`source_type='csrankings'`, provenance marking `homepage_url`/`scholar_id`/`orcid` as `csrankings`, preserving any existing `manual` edits and pipeline status). Record `csrankings_last_synced` in `app_settings`.

- [ ] **Step 4: Run tests to verify pass**

Run: `.venv\Scripts\pytest tests/test_csrankings.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add backend/services/ tests/test_csrankings.py
git commit -m "feat: add CSRankings US faculty roster sync and university alias matching"
```

---

### Task 3: Cached OpenAlex Client & Abstract Reconstruction

**Files:**
- Create: `backend/services/openalex.py`
- Test: `tests/test_openalex.py`

**Interfaces:**
- Consumes: `Database` (`backend/db.py`), `OPENALEX_BASE_URL`, `CACHE_TTL_DAYS` (`backend/config.py`)
- Produces:
  - `class OpenAlexRateLimitError(Exception)` with attributes `remaining: str | None`, `reset: str | None`, `message: str`
  - `reconstruct_abstract(inverted_index: dict[str, list[int]] | None) -> str`
  - `class OpenAlexClient(db: Database, http_client: httpx.AsyncClient | None = None)`:
    - `async def search_us_universities(query: str = "", state: str | None = None, per_page: int = 25) -> list[dict]`
    - `async def resolve_institution(name: str) -> dict | None`
    - `async def search_cs_works(institution_id: str | None = None, topic_query: str | None = None, state: str | None = None, since_year: int = 2020, per_page: int = 50) -> list[dict]`
    - `async def get_author_by_orcid_or_name(name: str, institution_id: str | None = None, orcid: str | None = None) -> dict | None`
    - `async def get_author_works(author_openalex_id: str, per_page: int = 15) -> list[dict]`
    - `def get_budget_status() -> dict` (last observed `X-RateLimit-*` headers stored in `app_settings`)

- [ ] **Step 1: Write failing tests in `tests/test_openalex.py` (including Review Focus #2)**

```python
def test_reconstruct_abstract_handles_positions_and_none():
    assert reconstruct_abstract({"Neural": [0], "networks": [1], "scale.": [2]}) == "Neural networks scale."
    assert reconstruct_abstract(None) == ""
    assert reconstruct_abstract({}) == ""

@pytest.mark.asyncio
async def test_openalex_uses_cache_and_handles_429(db):
    # First call hits mocked transport returning 200 + X-RateLimit-Remaining header; second identical call makes 0 HTTP requests
    # A separate uncached call receiving HTTP 429 raises OpenAlexRateLimitError with reset header captured
```

- [ ] **Step 2: Run tests to verify failure**

Run: `.venv\Scripts\pytest tests/test_openalex.py -v`
Expected: FAIL

- [ ] **Step 3: Implement `backend/services/openalex.py`**

Check `db.get_cache(cache_key)` before every GET. Attach optional `api_key` query param if `db.get_setting("openalex_api_key")` is set, plus a polite `User-Agent` header. Persist `X-RateLimit-Limit`, `X-RateLimit-Remaining`, `X-RateLimit-Credits-Used`, and `X-RateLimit-Reset` headers whenever returned. On `429`, raise `OpenAlexRateLimitError` cleanly. Filter CS/tech works via `topics.field.id:17|22` (Computer Science & Engineering) and `authorships.institutions.country_code:US`.

- [ ] **Step 4: Run tests to verify pass**

Run: `.venv\Scripts\pytest tests/test_openalex.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add backend/services/openalex.py tests/test_openalex.py
git commit -m "feat: add cached OpenAlex client with rate-limit tracking and abstract reconstruction"
```

---

### Task 4: Hybrid University & Topic Discovery Service

**Files:**
- Create: `backend/services/discovery.py`
- Test: `tests/test_discovery.py`

**Interfaces:**
- Consumes: `Database`, `OpenAlexClient`, `normalize_university_name`
- Produces:
  - `class DiscoveryService(db: Database, openalex: OpenAlexClient)`:
    - `async def search_universities(query: str = "", state: str | None = None, limit: int = 30) -> list[dict]`
    - `async def discover_by_university(university_id: int, source_mode: str = "hybrid", keyword: str = "", likely_faculty_only: bool = True, limit: int = 40) -> dict` (`source_mode` in `{"hybrid", "verified_only", "openalex_only"}`; returns `{"university": dict, "professors": list[dict], "source_breakdown": dict}`)
    - `async def discover_by_topic(topic: str, state: str | None = None, university_id: int | None = None, verified_only: bool = False, likely_faculty_only: bool = True, limit: int = 40) -> dict`
    - `async def hydrate_professor_academics(professor_id: int) -> dict` (lazily links a CSRankings professor to OpenAlex author ID, fetches & caches recent papers, updates `works_count`, `cited_by_count`, `topics_json`)

- [ ] **Step 1: Write failing tests in `tests/test_discovery.py` (including Review Focus #5)**

```python
@pytest.mark.asyncio
async def test_university_discovery_prioritizes_verified_cs_faculty_and_links_alias(db, mock_openalex):
    # Seed MIT via CSRankings; search "Massachusetts Institute of Technology" -> returns verified CS faculty with source_type="csrankings"

@pytest.mark.asyncio
async def test_openalex_discovery_likely_faculty_filter_uses_last_author_signal(db, mock_openalex):
    # Mock OpenAlex works where Prof A is last author on 3 papers and Student B is first author on 1 paper
    # likely_faculty_only=True returns Prof A and filters Student B; likely_faculty_only=False returns both
```

- [ ] **Step 2: Run tests to verify failure**

Run: `.venv\Scripts\pytest tests/test_discovery.py -v`
Expected: FAIL

- [ ] **Step 3: Implement `backend/services/discovery.py`**

Implement:
- `search_universities`: query local SQLite `universities` first (matching name, normalized alias, and state), augment with `openalex.search_us_universities()` and upsert merged rows by `normalized_name` so CSRankings universities gain OpenAlex IDs/states/cities/homepages without duplicates.
- `discover_by_university`: return local `csrankings` verified faculty first when present; when `source_mode != "verified_only"` (or the university has no verified CS roster), query `openalex.search_cs_works(institution_id=...)`, aggregate authors with `last_author_count` and `recent_paper_count`, apply `likely_faculty_only` (`last_author_count >= 1` OR `recent_paper_count >= 2`), deduplicate against already-listed verified faculty by `normalized_name`/ORCID, and upsert into `professors`.
- `discover_by_topic`: search OpenAlex US CS/tech works for `topic` (filtered by state/university if provided), cross-match discovered authors against local `csrankings` rows (preserving `source_type='csrankings'` when matched), filter by `verified_only` and `likely_faculty_only`, upsert & return ranked results.
- `hydrate_professor_academics`: resolve OpenAlex author ID (by ORCID first, then name + institution), fetch top recent + top cited papers into `papers`, and store ranked topic list in `topics_json`.

- [ ] **Step 4: Run tests to verify pass**

Run: `.venv\Scripts\pytest tests/test_discovery.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add backend/services/discovery.py tests/test_discovery.py
git commit -m "feat: add hybrid CSRankings + OpenAlex university and topic discovery"
```

---

### Task 5: On-Demand Contact Enrichment & Research Interest Synthesis

**Files:**
- Create: `backend/services/enrichment.py`, `backend/services/interests.py`
- Test: `tests/test_enrichment.py`

**Interfaces:**
- Consumes: `Database`, `OpenAlexClient`, `DiscoveryService`
- Produces:
  - `backend/services/enrichment.py`:
    - `extract_contacts_from_html(html: str, page_url: str) -> dict` (returns `emails`, `phone_office`, `scholar_id`, `scholar_url`, `linkedin_url`)
    - `build_fallback_search_links(name: str, university_name: str, university_domain: str | None = None) -> dict` (keys: `google_scholar`, `linkedin`, `university_directory`)
    - `class EnrichmentService(db: Database, discovery: DiscoveryService, http_client: httpx.AsyncClient | None = None)`:
      - `async def enrich_professor(professor_id: int) -> dict` (returns updated professor detail + `steps: list[dict]` status log)
      - `async def batch_enrich(professor_ids: list[int]) -> list[dict]` (enforces max 20 IDs per batch)
  - `backend/services/interests.py`:
    - `synthesize_interests_deterministic(topics: list[dict], papers: list[dict]) -> str`
    - `async def synthesize_interests_with_gemini(professor_name: str, topics: list[dict], papers: list[dict], api_key: str, http_client: httpx.AsyncClient | None = None) -> str`

- [ ] **Step 1: Write failing tests in `tests/test_enrichment.py` (including Review Focus #3)**

```python
def test_extract_contacts_deobfuscates_email_and_filters_noise():
    html = """
    <html><body>
      <img src="icon@2x.png">
      <p>Contact: jdoe [at] cs [dot] stanford [dot] edu | Office: Gates 412 | Phone: (650) 555-0199</p>
      <a href="mailto:webmaster@stanford.edu">Webmaster</a>
      <a href="https://scholar.google.com/citations?user=AbCd1234&hl=en">Scholar</a>
      <a href="https://www.linkedin.com/in/jane-doe-prof/">LinkedIn</a>
    </body></html>
    """
    result = extract_contacts_from_html(html, "https://cs.stanford.edu/~jdoe")
    assert result["emails"] == ["jdoe@cs.stanford.edu"]
    assert result["scholar_id"] == "AbCd1234"
    assert result["linkedin_url"] == "https://www.linkedin.com/in/jane-doe-prof"
    assert "Gates 412" in (result["phone_office"] or "")

@pytest.mark.asyncio
async def test_enrichment_preserves_manual_edits_and_survives_timeout(db, mock_enrichment_env):
    # Manual email stored with provenance "manual" is NOT overwritten when homepage returns a different email
    # Non-HTML (application/pdf) or timeout on homepage returns graceful step warning with fallback_links populated

def test_batch_enrich_rejects_over_20_professors(enrichment_service):
    with pytest.raises(ValueError, match="20"):
        asyncio.run(enrichment_service.batch_enrich(list(range(1, 22))))

def test_synthesize_interests_deterministic_uses_topics_and_recent_papers():
    summary = synthesize_interests_deterministic(
        [{"name": "Computer Vision", "count": 6}, {"name": "Medical Imaging", "count": 4}],
        [{"title": "3D Tumor Segmentation with Transformers", "year": 2025, "abstract": "We study volumetric MRI segmentation."}],
    )
    assert "Computer Vision" in summary
    assert "2025" in summary or "Segmentation" in summary
```

- [ ] **Step 2: Run tests to verify failure**

Run: `.venv\Scripts\pytest tests/test_enrichment.py -v`
Expected: FAIL

- [ ] **Step 3: Implement `backend/services/enrichment.py` and `backend/services/interests.py`**

In `enrichment.py`:
1. Hydrate OpenAlex papers/topics via `discovery.hydrate_professor_academics(professor_id)`.
2. Query Semantic Scholar (`https://api.semanticscholar.org/graph/v1/paper/DOI:{doi}?fields=abstract,tldr`) only for top 3 papers missing abstracts (cached in `api_cache`).
3. Query ORCID Public API v3 (`https://pub.orcid.org/v3.0/{orcid}` with `Accept: application/json`, cached) for public emails, researcher URLs (detecting `scholar.google.com/citations?user=...`, `linkedin.com/in/...`, and homepage), and latest employment department/title. If professor has no ORCID, try unambiguous ORCID search (`expanded-search/?q=...`) matching name + institution.
4. Determine up to 2 candidate homepage URLs: existing `homepage_url` from CSRankings/ORCID first; if absent, run a polite DuckDuckGo HTML lookup (`https://html.duckduckgo.com/html/` with `site:<university_domain> "<name>"`, graceful catch on any HTTP/rate-limit error).
5. Fetch candidate pages with 8s timeout, reject non-`text/html` responses and bodies > 2 MB, extract contacts via `extract_contacts_from_html()`, skip generic role/asset emails (`webmaster@`, `noreply@`, `info@`, `admin@`, `support@`, `*.png`/`*.jpg`), and merge into `professors` **without overwriting any field whose `provenance_json` source is `"manual"`**. Record `source_url` + provenance (`verified_orcid` or `scraped_faculty_page`) and update `interest_summary` via `synthesize_interests_deterministic()`.

- [ ] **Step 4: Run tests to verify pass**

Run: `.venv\Scripts\pytest tests/test_enrichment.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add backend/services/enrichment.py backend/services/interests.py tests/test_enrichment.py
git commit -m "feat: add on-demand ORCID/faculty enrichment and paper-based interest synthesis"
```

---

### Task 6: Scholarship Email Drafting, Optional Free Gemini AI, `.eml` & CSV Export

**Files:**
- Create: `backend/services/drafting.py`, `backend/services/export.py`
- Test: `tests/test_drafting_and_export.py`

**Interfaces:**
- Consumes: `Database` (`backend/db.py`)
- Produces:
  - `backend/services/drafting.py`:
    - `TEMPLATE_TYPES = ("funded_phd_ms", "research_assistantship", "fellowship_supervision", "follow_up")`
    - `generate_template_draft(professor: dict, papers: list[dict], student: dict, template_type: str = "funded_phd_ms", tone: str = "professional") -> dict` (returns `{"subject": str, "body": str, "generation_mode": "template"}`)
    - `async def generate_gemini_draft(professor: dict, papers: list[dict], student: dict, template_type: str, tone: str, api_key: str, http_client: httpx.AsyncClient | None = None) -> dict`
    - `build_gmail_compose_url(to_email: str | None, subject: str, body: str) -> str`
    - `build_mailto_url(to_email: str | None, subject: str, body: str) -> str`
  - `backend/services/export.py`:
    - `build_eml_bytes(to_email: str | None, from_email: str | None, subject: str, body: str) -> bytes`
    - `export_pipeline_csv(rows: list[dict]) -> str`

- [ ] **Step 1: Write failing tests in `tests/test_drafting_and_export.py` (including Review Focus #4)**

```python
def test_template_draft_cites_selected_papers_and_student_profile():
    draft = generate_template_draft(
        professor={"name": "Dr. Fei-Fei Li", "university_name": "Stanford University", "interest_summary": "Visual intelligence and robotics."},
        papers=[{"title": "SpatialVLM: Endowing Vision-Language Models with Spatial Reasoning", "year": 2024, "abstract": "We train VLMs on 3D spatial tasks."}],
        student={"full_name": "Ehtisham", "target_degree": "MS", "target_term": "Fall 2027", "skills": "PyTorch, Python", "projects_summary": "Built a 3D object detector.", "cv_url": "https://example.com/cv.pdf"},
        template_type="funded_phd_ms",
    )
    assert "SpatialVLM" in draft["body"]
    assert "Fall 2027" in draft["body"]
    assert "https://example.com/cv.pdf" in draft["body"]
    assert "None" not in draft["body"]

def test_template_draft_handles_empty_student_profile_and_no_papers():
    draft = generate_template_draft(
        professor={"name": "Jane Doe", "university_name": "MIT", "interest_summary": "Distributed systems."},
        papers=[],
        student={},
        template_type="research_assistantship",
    )
    assert "[" in draft["body"]  # clean bracketed placeholder for missing student details
    assert "None" not in draft["body"] and "undefined" not in draft["body"]
    assert "Distributed systems" in draft["body"]

def test_gmail_mailto_and_eml_encode_special_characters():
    url = build_gmail_compose_url("prof@mit.edu", "MS/PhD Inquiry: AI & Systems?", "Line 1\nLine 2 & more")
    assert "mail.google.com/mail/" in url
    assert "AI+%26+Systems%3F" in url or "AI%20%26%20Systems%3F" in url
    eml = build_eml_bytes("prof@mit.edu", "student@example.com", "Test Subject", "Hello\nWorld")
    assert b"To: prof@mit.edu" in eml and b"Subject: Test Subject" in eml
```

- [ ] **Step 2: Run tests to verify failure**

Run: `.venv\Scripts\pytest tests/test_drafting_and_export.py -v`
Expected: FAIL

- [ ] **Step 3: Implement `backend/services/drafting.py` and `backend/services/export.py`**

Implement all 4 scholarship templates (`funded_phd_ms`, `research_assistantship`, `fellowship_supervision`, `follow_up`) with concise, respectful academic prose (150–230 words, referencing 1–2 selected papers specifically or falling back cleanly to `interest_summary` if no papers selected, using `[Your Name]` / `[Your Target Term]` placeholders only when student fields are blank). Implement optional Gemini free-tier REST call (`https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent`) instructing the model to cite only the provided papers and return JSON `{"subject": "...", "body": "..."}`. Implement RFC 5322 `.eml` using Python `email.message.EmailMessage` and CSV export using `csv.DictWriter` with UTF-8 BOM for clean Excel opening on Windows.

- [ ] **Step 4: Run tests to verify pass**

Run: `.venv\Scripts\pytest tests/test_drafting_and_export.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add backend/services/drafting.py backend/services/export.py tests/test_drafting_and_export.py
git commit -m "feat: add scholarship email drafting, optional Gemini AI, .eml and CSV export"
```

---

### Task 7: FastAPI REST API Routes & Single-Port Server

**Files:**
- Create: `backend/api/__init__.py`, `backend/api/app.py`, `backend/api/routes_discover.py`, `backend/api/routes_professors.py`, `backend/api/routes_outreach.py`, `backend/api/routes_settings.py`
- Test: `tests/test_api.py`

**Interfaces:**
- Consumes: `Database`, `OpenAlexClient`, `DiscoveryService`, `EnrichmentService`, `sync_csrankings`, `drafting`, `export`
- Produces:
  - `create_app(db_path: Path | None = None, static_dir: Path | None = None) -> FastAPI`
  - Endpoints:
    - `GET /api/health`
    - `GET /api/universities?q=&state=&limit=`
    - `GET /api/discover/university/{university_id}?source_mode=hybrid&keyword=&likely_faculty_only=true`
    - `GET /api/discover/topic?topic=&state=&university_id=&verified_only=false&likely_faculty_only=true`
    - `POST /api/sync/csrankings`
    - `GET /api/professors/{professor_id}` (auto-hydrates papers if empty; returns `ProfessorDetail` including `papers`, saved `drafts`, `provenance`, and `fallback_links`)
    - `PATCH /api/professors/{professor_id}` (manual edits to email, phone_office, scholar_id, scholar_url, linkedin_url, homepage_url, department, title, pipeline_status, notes, follow_up_date; tags edited contact fields as `"manual"` in `provenance_json`)
    - `POST /api/professors/{professor_id}/enrich`
    - `POST /api/professors/batch-enrich` (body: `{"professor_ids": [...]}`; 400 if > 20)
    - `POST /api/professors/{professor_id}/summarize-interests` (optional Gemini refresh)
    - `GET /api/pipeline?status=&q=&university_id=`
    - `POST /api/professors/{professor_id}/drafts/generate` (body: `DraftRequest`; returns `DraftOut` with `gmail_url` and `mailto_url`)
    - `PUT /api/drafts/{draft_id}` (save manual edits to subject/body)
    - `GET /api/drafts/{draft_id}/eml` (downloads `.eml`)
    - `GET /api/export/csv?status=` (downloads `.csv`)
    - `GET /api/profile`, `PUT /api/profile`
    - `GET /api/settings`, `PUT /api/settings`, `POST /api/settings/test-gemini`, `DELETE /api/cache`

- [ ] **Step 1: Write failing API integration tests in `tests/test_api.py`**

```python
def test_health_profile_and_settings_endpoints(client):
    assert client.get("/api/health").status_code == 200
    resp = client.put("/api/profile", json={"full_name": "Ehtisham", "target_degree": "MS"})
    assert resp.status_code == 200 and resp.json()["full_name"] == "Ehtisham"

def test_manual_professor_patch_draft_generation_and_exports(client, seeded_professor_id):
    patch = client.patch(f"/api/professors/{seeded_professor_id}", json={"email": "prof@mit.edu", "pipeline_status": "shortlisted"})
    assert patch.status_code == 200 and patch.json()["provenance"]["email"]["source"] == "manual"
    draft = client.post(f"/api/professors/{seeded_professor_id}/drafts/generate", json={"template_type": "funded_phd_ms", "paper_ids": []})
    assert draft.status_code == 200 and "gmail_url" in draft.json()
    draft_id = draft.json()["id"]
    assert client.get(f"/api/drafts/{draft_id}/eml").status_code == 200
    csv_resp = client.get("/api/export/csv")
    assert csv_resp.status_code == 200 and "prof@mit.edu" in csv_resp.text

def test_invalid_pipeline_status_returns_422_and_batch_over_20_returns_400(client, seeded_professor_id):
    assert client.patch(f"/api/professors/{seeded_professor_id}", json={"pipeline_status": "bogus"}).status_code == 422
    assert client.post("/api/professors/batch-enrich", json={"professor_ids": list(range(25))}).status_code == 400
```

- [ ] **Step 2: Run tests to verify failure**

Run: `.venv\Scripts\pytest tests/test_api.py -v`
Expected: FAIL

- [ ] **Step 3: Implement FastAPI app and all 4 route modules**

Mount all `/api/*` routers cleanly, map `OpenAlexRateLimitError` to HTTP 429 JSON (`{"detail": ..., "remaining": ..., "reset": ...}`), validate `pipeline_status` against `PIPELINE_STATUSES`, mask saved API keys on `GET /api/settings` (return `has_openalex_key`, `has_gemini_key`, masked previews), and when `static_dir` (`frontend/dist`) exists, mount static assets and serve `index.html` for non-API routes.

- [ ] **Step 4: Run tests to verify pass**

Run: `.venv\Scripts\pytest tests/test_api.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add backend/api/ tests/test_api.py
git commit -m "feat: add FastAPI REST endpoints for discovery, enrichment, drafting, and settings"
```

---

### Task 8: React + TypeScript Frontend SPA

**Files:**
- Create: `frontend/package.json`, `frontend/tsconfig.json`, `frontend/vite.config.ts`, `frontend/index.html`, `frontend/src/main.tsx`, `frontend/src/types.ts`, `frontend/src/api/client.ts`, `frontend/src/styles.css`, `frontend/src/App.tsx`, `frontend/src/components/DiscoverView.tsx`, `frontend/src/components/ProfessorDrawer.tsx`, `frontend/src/components/PipelineView.tsx`, `frontend/src/components/ProfileSettingsView.tsx`
- Test: `frontend/src/__tests__/app.test.tsx`

**Interfaces:**
- Consumes: All REST endpoints from Task 7 (`/api/*`)
- Produces: Production static build in `frontend/dist/` served by FastAPI on `http://localhost:8000`

- [ ] **Step 1: Scaffold Vite + React + TypeScript + Vitest in `frontend/`**

Initialize `frontend/package.json` with `react`, `react-dom`, `lucide-react` and devDependencies `vite`, `@vitejs/plugin-react`, `typescript`, `vitest`, `jsdom`, `@testing-library/react`, `@testing-library/jest-dom`. Configure `vite.config.ts` to proxy `/api` to `http://127.0.0.1:8000` in dev mode and output to `dist/`. Run `npm install` inside `frontend/`.

- [ ] **Step 2: Write failing frontend tests in `frontend/src/__tests__/app.test.tsx`**

Test that:
1. App renders navigation tabs (`Discover`, `Outreach Pipeline`, `My Profile & Settings`) and displays a first-run CSRankings roster sync banner when `csrankings_faculty_count === 0`.
2. Switching between `By University` and `By Research Topic` updates the discovery form, renders professor cards with `Verified CS Faculty` vs `OpenAlex Researcher` badges, and opens `ProfessorDrawer` on click.
3. In `PipelineView`, selecting a professor opens the split-pane composer with `Copy Email`, `Open in Gmail`, `Open in Mail App`, and `Download .eml` actions.

- [ ] **Step 3: Run frontend tests to verify failure**

Run: `npm --prefix frontend test -- --run`
Expected: FAIL

- [ ] **Step 4: Implement `types.ts`, `api/client.ts`, `styles.css`, `App.tsx`, and the 4 view components**

Build a crisp, calm academic-editorial light UI (warm paper background, deep ink typography, subtle slate/indigo accents, generous spacing, clear provenance & verified-faculty badges):
- `DiscoverView`: Mode A (`Search by University` + US State dropdown + `Hybrid / Verified CS Only / OpenAlex Only` selector + keyword filter + `Likely Faculty` toggle) and Mode B (`Search by Research Topic` + State filter + `Verified CS Faculty Only` / `Likely Faculty` toggles); batch-select checkboxes + `Batch Enrich (max 20)` button; professor cards showing badges, inferred topics, contact indicators, and `Inspect` / `Shortlist` / `Enrich` buttons.
- `ProfessorDrawer`: Slide-over detail panel with editable contact fields (`Email`, `Phone/Office`, `Homepage`, `ORCID`, `Google Scholar ID`, `LinkedIn`), provenance badges (`CSRankings`, `ORCID`, `Faculty Page`, `Manual`), one-click fallback search links whenever Email/Scholar/LinkedIn is missing, `Enrich Contact Info` button with live step log, paper-derived `Research Interests` card (with optional `Refine with Gemini AI` button when key configured), selectable `Recent Papers` list with expandable abstracts + DOI links, and `Draft Scholarship Email` CTA.
- `PipelineView`: Status filter pills (`All`, `Shortlisted`, `Drafted`, `Sent`, `Replied`, `Archived`), search box, `Export CSV` button, tracked professor list, and split-pane **Email Composer** (left: professor interests, selected papers, status dropdown, notes, follow-up date; right: template selector, tone selector, `Generate Draft`, optional `Enhance with Free Gemini AI`, editable `To`/`Subject`/`Body`, `Copy`, `Open in Gmail`, `Open in Mail App`, `Download .eml`, `Mark as Sent`).
- `ProfileSettingsView`: Student Profile form (Full Name, Email, Current Institution & Degree, GPA, Target Degree, Target Term, Research Interests, Skills, Projects/Papers, CV/GitHub/LinkedIn/Portfolio links) + CSRankings Roster sync panel + Optional Free API Keys (OpenAlex free key with live daily budget status, Google Gemini free-tier key with `Test Key` button) + Cache stats & clear button.

- [ ] **Step 5: Run frontend tests and production build**

Run: `npm --prefix frontend test -- --run` and `npm --prefix frontend run build`
Expected: All tests PASS and `frontend/dist/index.html` generated cleanly with zero TypeScript errors.

- [ ] **Step 6: Commit**

```bash
git add frontend/
git commit -m "feat: add React + TypeScript frontend for discovery, enrichment, drafting, and pipeline"
```

---

### Task 9: Single-Command Windows Launcher & End-to-End Verification

**Files:**
- Create: `run.py`, `start.bat`, `README.md`

**Interfaces:**
- Consumes: `create_app` (`backend/api/app.py`), built `frontend/dist/`

- [ ] **Step 1: Create `run.py`, `start.bat`, and concise `README.md`**

- `run.py`: Ensures `data/` exists, checks that `frontend/dist/index.html` exists (printing a clear hint if missing), opens `http://127.0.0.1:8000` in the default browser after server startup (unless `--no-browser` is passed), and starts `uvicorn` serving `create_app()`.
- `start.bat`: Activates `.venv` (if present) and runs `python run.py` so the user can double-click or run `.\start.bat` on Windows.
- `README.md`: Short setup & usage guide explaining first-run CSRankings sync, optional free OpenAlex/Gemini keys, and how to run tests.

- [ ] **Step 2: Run full automated test suites**

Run:
- `.venv\Scripts\pytest -v`
- `npm --prefix frontend test -- --run`
- `npm --prefix frontend run build`
Expected: Every backend and frontend test passes with zero errors.

- [ ] **Step 3: Live smoke test of single-port server**

Start `python run.py --no-browser` briefly, verify `GET http://127.0.0.1:8000/api/health` returns `200` and `GET http://127.0.0.1:8000/` serves the React app HTML, then stop the process cleanly.

- [ ] **Step 4: Final commit**

```bash
git add run.py start.bat README.md
git commit -m "feat: add single-command Windows launcher and usage README"
```
