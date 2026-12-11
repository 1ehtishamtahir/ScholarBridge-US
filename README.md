# ScholarBridge US — US CS & Tech Faculty Discovery & Scholarship Outreach Tool

A **100% free** local web application for finding Computer Science and technology professors across US universities, reviewing their ORCID, Google Scholar, LinkedIn, recent papers, and paper-derived research interests, drafting personalized scholarship outreach emails, and tracking outreach progress in SQLite.

## Quick Start (Windows)

Double-click `start.bat` or run:

```powershell
.\start.bat
```

This launches the local server on **http://127.0.0.1:8000** and opens your browser automatically.

## First-Time Setup Inside the App

1. **Sync Verified US CS Faculty Roster (one click):** Click **Sync Verified US CS Faculty Roster** on the banner (or in **Profile & Settings**) to load the free open-source [CSRankings](https://github.com/emeryberger/CSrankings) US CS professor roster—giving verified CS faculty, official homepages, Google Scholar IDs, and ORCIDs immediately.
2. **Fill in My Student Profile:** Go to **Profile & Settings** and add your target degree (MS/PhD/BS), admission term, skills, projects, and CV link so every generated email connects your background to each professor's actual papers.
3. **Optional Free-Tier API Keys (\$0):**
   - **OpenAlex Free API Key:** Works out of the box without a key (\$0.10/day budget, heavily cached in SQLite); adding a free OpenAlex account key raises your budget 10× to \$1.01/day.
   - **Google Gemini Free-Tier API Key:** Works out of the box with paper-aware templates; adding a free Gemini key unlocks AI-refined research summaries and AI-written scholarship drafts.

## Running Tests

```powershell
.\.venv\Scripts\pytest -v
npm.cmd --prefix frontend test -- --run
npm.cmd --prefix frontend run build
```
