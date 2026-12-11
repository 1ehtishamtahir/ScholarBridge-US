from __future__ import annotations

import json
import sqlite3
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from backend.config import DEFAULT_DB_PATH


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS universities (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    openalex_id TEXT UNIQUE,
    ror TEXT,
    csrankings_name TEXT,
    name TEXT NOT NULL,
    normalized_name TEXT NOT NULL,
    state TEXT,
    city TEXT,
    homepage_url TEXT,
    works_count INTEGER DEFAULT 0,
    has_verified_cs_roster INTEGER DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_universities_norm_name ON universities(normalized_name);
CREATE INDEX IF NOT EXISTS idx_universities_state ON universities(state);

CREATE TABLE IF NOT EXISTS professors (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_type TEXT NOT NULL DEFAULT 'openalex',
    openalex_id TEXT UNIQUE,
    university_id INTEGER REFERENCES universities(id),
    name TEXT NOT NULL,
    normalized_name TEXT NOT NULL,
    department TEXT,
    title TEXT,
    orcid TEXT,
    scholar_id TEXT,
    scholar_url TEXT,
    linkedin_url TEXT,
    homepage_url TEXT,
    email TEXT,
    phone_office TEXT,
    provenance_json TEXT NOT NULL DEFAULT '{}',
    works_count INTEGER DEFAULT 0,
    cited_by_count INTEGER DEFAULT 0,
    topics_json TEXT NOT NULL DEFAULT '[]',
    interest_summary TEXT,
    pipeline_status TEXT NOT NULL DEFAULT 'new',
    notes TEXT NOT NULL DEFAULT '',
    follow_up_date TEXT,
    last_enriched_at TEXT,
    updated_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_professors_univ ON professors(university_id);
CREATE INDEX IF NOT EXISTS idx_professors_norm_name ON professors(normalized_name);
CREATE INDEX IF NOT EXISTS idx_professors_status ON professors(pipeline_status);
CREATE INDEX IF NOT EXISTS idx_professors_orcid ON professors(orcid);

CREATE TABLE IF NOT EXISTS papers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    professor_id INTEGER NOT NULL REFERENCES professors(id) ON DELETE CASCADE,
    openalex_work_id TEXT,
    doi TEXT,
    title TEXT NOT NULL,
    year INTEGER,
    venue TEXT,
    cited_by_count INTEGER DEFAULT 0,
    abstract TEXT NOT NULL DEFAULT '',
    topics_json TEXT NOT NULL DEFAULT '[]',
    url TEXT,
    UNIQUE(professor_id, openalex_work_id)
);
CREATE INDEX IF NOT EXISTS idx_papers_prof ON papers(professor_id);

CREATE TABLE IF NOT EXISTS student_profile (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    full_name TEXT DEFAULT '',
    email TEXT DEFAULT '',
    current_institution TEXT DEFAULT '',
    current_degree TEXT DEFAULT '',
    gpa TEXT DEFAULT '',
    target_degree TEXT DEFAULT '',
    target_term TEXT DEFAULT '',
    research_interests TEXT DEFAULT '',
    skills TEXT DEFAULT '',
    projects_summary TEXT DEFAULT '',
    cv_url TEXT DEFAULT '',
    github_url TEXT DEFAULT '',
    linkedin_url TEXT DEFAULT '',
    portfolio_url TEXT DEFAULT '',
    updated_at TEXT
);

CREATE TABLE IF NOT EXISTS email_drafts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    professor_id INTEGER NOT NULL REFERENCES professors(id) ON DELETE CASCADE,
    template_type TEXT NOT NULL,
    tone TEXT NOT NULL DEFAULT 'professional',
    paper_ids_json TEXT NOT NULL DEFAULT '[]',
    subject TEXT NOT NULL,
    body TEXT NOT NULL,
    generation_mode TEXT NOT NULL DEFAULT 'template',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_drafts_prof ON email_drafts(professor_id);

CREATE TABLE IF NOT EXISTS api_cache (
    cache_key TEXT PRIMARY KEY,
    payload_json TEXT NOT NULL,
    expires_at REAL NOT NULL,
    created_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS app_settings (
    key TEXT PRIMARY KEY,
    value TEXT
);
"""

PROFILE_FIELDS = (
    "full_name",
    "email",
    "current_institution",
    "current_degree",
    "gpa",
    "target_degree",
    "target_term",
    "research_interests",
    "skills",
    "projects_summary",
    "cv_url",
    "github_url",
    "linkedin_url",
    "portfolio_url",
)


class Database:
    def __init__(self, db_path: Path | str | None = None) -> None:
        self.db_path = Path(db_path) if db_path is not None else DEFAULT_DB_PATH
        self.db_path.parent.mkdir(parents=True, exist_ok=True)

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path, timeout=30.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute("PRAGMA journal_mode = WAL;")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def init_schema(self) -> None:
        with self.connect() as conn:
            conn.executescript(SCHEMA_SQL)

    def list_tables(self) -> set[str]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
            return {row["name"] for row in rows}

    # --- Cache ---

    def get_cache(self, key: str) -> dict[str, Any] | None:
        now = time.time()
        with self.connect() as conn:
            row = conn.execute(
                "SELECT payload_json, expires_at FROM api_cache WHERE cache_key = ?",
                (key,),
            ).fetchone()
            if row is None:
                return None
            if row["expires_at"] <= now:
                return None
            return json.loads(row["payload_json"])

    def set_cache(self, key: str, payload: dict[str, Any], ttl_seconds: int) -> None:
        now = time.time()
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO api_cache (cache_key, payload_json, expires_at, created_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(cache_key) DO UPDATE SET
                    payload_json = excluded.payload_json,
                    expires_at = excluded.expires_at,
                    created_at = excluded.created_at
                """,
                (key, json.dumps(payload), now + ttl_seconds, now),
            )

    def clear_expired_cache(self) -> int:
        now = time.time()
        with self.connect() as conn:
            cur = conn.execute("DELETE FROM api_cache WHERE expires_at <= ?", (now,))
            return cur.rowcount

    def clear_all_cache(self) -> int:
        with self.connect() as conn:
            cur = conn.execute("DELETE FROM api_cache")
            return cur.rowcount

    def cache_stats(self) -> dict[str, int]:
        now = time.time()
        with self.connect() as conn:
            total = conn.execute("SELECT COUNT(*) AS c FROM api_cache").fetchone()["c"]
            active = conn.execute(
                "SELECT COUNT(*) AS c FROM api_cache WHERE expires_at > ?", (now,)
            ).fetchone()["c"]
            return {
                "total_entries": total,
                "active_entries": active,
                "expired_entries": total - active,
            }

    # --- Settings ---

    def get_setting(self, key: str, default: str | None = None) -> str | None:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT value FROM app_settings WHERE key = ?", (key,)
            ).fetchone()
            if row is None or row["value"] is None:
                return default
            return row["value"]

    def set_setting(self, key: str, value: str | None) -> None:
        with self.connect() as conn:
            if value is None or value == "":
                conn.execute("DELETE FROM app_settings WHERE key = ?", (key,))
            else:
                conn.execute(
                    """
                    INSERT INTO app_settings (key, value) VALUES (?, ?)
                    ON CONFLICT(key) DO UPDATE SET value = excluded.value
                    """,
                    (key, value),
                )

    # --- Student Profile ---

    def get_student_profile(self) -> dict[str, Any]:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM student_profile WHERE id = 1").fetchone()
            if row is None:
                return {field: "" for field in PROFILE_FIELDS} | {"updated_at": None}
            return {k: (row[k] or "") for k in PROFILE_FIELDS} | {
                "updated_at": row["updated_at"]
            }

    def save_student_profile(self, data: dict[str, Any]) -> dict[str, Any]:
        current = self.get_student_profile()
        merged = {
            field: (data[field] if field in data and data[field] is not None else current[field])
            for field in PROFILE_FIELDS
        }
        now = utc_now_iso()
        cols = ", ".join(PROFILE_FIELDS)
        placeholders = ", ".join("?" for _ in PROFILE_FIELDS)
        updates = ", ".join(f"{f} = excluded.{f}" for f in PROFILE_FIELDS)
        values = [merged[f] for f in PROFILE_FIELDS] + [now]
        with self.connect() as conn:
            conn.execute(
                f"""
                INSERT INTO student_profile (id, {cols}, updated_at)
                VALUES (1, {placeholders}, ?)
                ON CONFLICT(id) DO UPDATE SET {updates}, updated_at = excluded.updated_at
                """,
                values,
            )
        return self.get_student_profile()

    # --- Universities & Professors Helpers ---

    def get_university(self, university_id: int) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM universities WHERE id = ?", (university_id,)
            ).fetchone()
            return dict(row) if row else None

    def get_professor_row(self, professor_id: int) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute(
                """
                SELECT p.*, u.name AS university_name, u.state AS university_state,
                       u.homepage_url AS university_homepage_url, u.openalex_id AS university_openalex_id
                FROM professors p
                LEFT JOIN universities u ON u.id = p.university_id
                WHERE p.id = ?
                """,
                (professor_id,),
            ).fetchone()
            return dict(row) if row else None

    def get_professor_papers(self, professor_id: int) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM papers
                WHERE professor_id = ?
                ORDER BY COALESCE(year, 0) DESC, cited_by_count DESC
                """,
                (professor_id,),
            ).fetchall()
            result = []
            for row in rows:
                item = dict(row)
                item["topics"] = json.loads(item.pop("topics_json") or "[]")
                result.append(item)
            return result

    def get_professor_drafts(self, professor_id: int) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM email_drafts
                WHERE professor_id = ?
                ORDER BY updated_at DESC, id DESC
                """,
                (professor_id,),
            ).fetchall()
            result = []
            for row in rows:
                item = dict(row)
                item["paper_ids"] = json.loads(item.pop("paper_ids_json") or "[]")
                result.append(item)
            return result

    def get_roster_stats(self) -> dict[str, Any]:
        with self.connect() as conn:
            univ_count = conn.execute(
                "SELECT COUNT(*) AS c FROM universities WHERE has_verified_cs_roster = 1"
            ).fetchone()["c"]
            fac_count = conn.execute(
                "SELECT COUNT(*) AS c FROM professors WHERE source_type = 'csrankings'"
            ).fetchone()["c"]
            return {
                "csrankings_universities_count": univ_count,
                "csrankings_faculty_count": fac_count,
                "csrankings_last_synced": self.get_setting("csrankings_last_synced"),
            }
