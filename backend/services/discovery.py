from __future__ import annotations

import json
from collections import Counter
from typing import Any

from backend.db import Database, utc_now_iso
from backend.services.csrankings import normalize_person_name, normalize_university_name
from backend.services.openalex import OpenAlexClient, short_openalex_id


def format_professor_summary(row: dict[str, Any]) -> dict[str, Any]:
    topics = row.get("topics")
    if topics is None:
        try:
            topics = json.loads(row.get("topics_json") or "[]")
        except (TypeError, json.JSONDecodeError):
            topics = []
    return {
        "id": row["id"],
        "source_type": row["source_type"],
        "openalex_id": row.get("openalex_id"),
        "university_id": row.get("university_id"),
        "university_name": row.get("university_name"),
        "university_state": row.get("university_state"),
        "name": row["name"],
        "department": row.get("department"),
        "title": row.get("title"),
        "orcid": row.get("orcid"),
        "scholar_id": row.get("scholar_id"),
        "scholar_url": row.get("scholar_url"),
        "linkedin_url": row.get("linkedin_url"),
        "homepage_url": row.get("homepage_url"),
        "email": row.get("email"),
        "phone_office": row.get("phone_office"),
        "works_count": int(row.get("works_count") or 0),
        "cited_by_count": int(row.get("cited_by_count") or 0),
        "topics": topics,
        "interest_summary": row.get("interest_summary"),
        "pipeline_status": row.get("pipeline_status") or "new",
        "notes": row.get("notes") or "",
        "follow_up_date": row.get("follow_up_date"),
        "last_enriched_at": row.get("last_enriched_at"),
        "updated_at": row.get("updated_at"),
    }


def _aggregate_topics(works: list[dict[str, Any]]) -> list[dict[str, Any]]:
    counts: Counter[str] = Counter()
    for work in works:
        for topic in work.get("topics") or []:
            if isinstance(topic, str) and topic.strip():
                counts[topic.strip()] += 1
    return [{"name": name, "count": count} for name, count in counts.most_common(8)]


class DiscoveryService:
    def __init__(self, db: Database, openalex: OpenAlexClient) -> None:
        self.db = db
        self.openalex = openalex

    def _upsert_university(self, item: dict[str, Any], conn=None) -> int:
        name = (item.get("name") or "").strip()
        norm = normalize_university_name(name)
        oa_id = short_openalex_id(item.get("openalex_id"))

        def _do(c) -> int:
            existing = None
            if oa_id:
                existing = c.execute(
                    "SELECT * FROM universities WHERE openalex_id = ?", (oa_id,)
                ).fetchone()
            if existing is None and norm:
                existing = c.execute(
                    "SELECT * FROM universities WHERE normalized_name = ?", (norm,)
                ).fetchone()
            if existing:
                c.execute(
                    """
                    UPDATE universities SET
                        openalex_id = COALESCE(?, openalex_id),
                        ror = COALESCE(?, ror),
                        name = CASE WHEN length(?) > length(name) THEN ? ELSE name END,
                        state = COALESCE(?, state),
                        city = COALESCE(?, city),
                        homepage_url = COALESCE(?, homepage_url),
                        works_count = CASE WHEN ? > works_count THEN ? ELSE works_count END
                    WHERE id = ?
                    """,
                    (
                        oa_id,
                        item.get("ror"),
                        name,
                        name,
                        item.get("state"),
                        item.get("city"),
                        item.get("homepage_url"),
                        int(item.get("works_count") or 0),
                        int(item.get("works_count") or 0),
                        existing["id"],
                    ),
                )
                return existing["id"]
            cur = c.execute(
                """
                INSERT INTO universities (
                    openalex_id, ror, name, normalized_name, state, city, homepage_url, works_count
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    oa_id,
                    item.get("ror"),
                    name,
                    norm,
                    item.get("state"),
                    item.get("city"),
                    item.get("homepage_url"),
                    int(item.get("works_count") or 0),
                ),
            )
            return cur.lastrowid

        if conn is not None:
            return _do(conn)
        with self.db.connect() as c:
            return _do(c)

    async def search_universities(
        self,
        query: str = "",
        state: str | None = None,
        limit: int = 500,
        page: int = 1,
        fetch_more: bool = False,
    ) -> list[dict[str, Any]]:
        # Augment local DB from OpenAlex when querying, filtering by state, or paging for more US schools
        if query.strip() or state or fetch_more:
            remote = await self.openalex.search_us_universities(
                query=query, state=state, per_page=100, page=page
            )
            if remote:
                with self.db.connect() as conn:
                    for item in remote:
                        if item.get("name"):
                            self._upsert_university(item, conn=conn)

        norm_q = normalize_university_name(query) if query.strip() else ""
        sql = """
            SELECT u.*,
                   (SELECT COUNT(*) FROM professors p WHERE p.university_id = u.id AND p.source_type = 'csrankings') AS verified_faculty_count
            FROM universities u
            WHERE 1=1
        """
        params: list[Any] = []
        if query.strip():
            like_raw = f"%{query.strip().lower()}%"
            like_norm = f"%{norm_q}%"
            sql += " AND (LOWER(u.name) LIKE ? OR LOWER(COALESCE(u.csrankings_name, '')) LIKE ? OR u.normalized_name LIKE ?)"
            params.extend([like_raw, like_raw, like_norm])
        if state:
            sql += " AND UPPER(COALESCE(u.state, '')) = ?"
            params.append(state.strip().upper())

        sql += " ORDER BY u.has_verified_cs_roster DESC, verified_faculty_count DESC, u.works_count DESC, u.name ASC LIMIT ?"
        params.append(limit)

        with self.db.connect() as conn:
            rows = conn.execute(sql, params).fetchall()

        return [
            {
                "id": r["id"],
                "openalex_id": r["openalex_id"],
                "ror": r["ror"],
                "csrankings_name": r["csrankings_name"],
                "name": r["name"],
                "state": r["state"],
                "city": r["city"],
                "homepage_url": r["homepage_url"],
                "works_count": int(r["works_count"] or 0),
                "has_verified_cs_roster": bool(r["has_verified_cs_roster"]),
                "verified_faculty_count": int(r["verified_faculty_count"] or 0),
            }
            for r in rows
        ]

    def _upsert_openalex_author(
        self,
        author_id: str,
        name: str,
        university_id: int | None,
        orcid: str | None,
        topics: list[dict[str, Any]],
        works_count: int = 0,
        cited_by_count: int = 0,
        conn=None,
    ) -> int:
        short_aid = short_openalex_id(author_id)
        clean_orcid = (
            orcid.replace("https://orcid.org/", "").replace("http://orcid.org/", "").strip("/")
            if orcid
            else None
        )
        norm_name = normalize_person_name(name)
        now = utc_now_iso()

        def _do(c) -> int:
            existing = None
            if short_aid:
                existing = c.execute(
                    "SELECT * FROM professors WHERE openalex_id = ?", (short_aid,)
                ).fetchone()
            if existing is None and clean_orcid:
                existing = c.execute(
                    "SELECT * FROM professors WHERE orcid = ?", (clean_orcid,)
                ).fetchone()
            if existing is None and university_id is not None:
                existing = c.execute(
                    "SELECT * FROM professors WHERE university_id = ? AND normalized_name = ?",
                    (university_id, norm_name),
                ).fetchone()

            if existing:
                existing_topics = json.loads(existing["topics_json"] or "[]")
                merged_topics = existing_topics if existing_topics else topics
                c.execute(
                    """
                    UPDATE professors SET
                        openalex_id = COALESCE(openalex_id, ?),
                        university_id = COALESCE(university_id, ?),
                        orcid = COALESCE(orcid, ?),
                        topics_json = ?,
                        works_count = CASE WHEN ? > works_count THEN ? ELSE works_count END,
                        cited_by_count = CASE WHEN ? > cited_by_count THEN ? ELSE cited_by_count END,
                        updated_at = ?
                    WHERE id = ?
                    """,
                    (
                        short_aid,
                        university_id,
                        clean_orcid,
                        json.dumps(merged_topics),
                        works_count,
                        works_count,
                        cited_by_count,
                        cited_by_count,
                        now,
                        existing["id"],
                    ),
                )
                return existing["id"]

            prov: dict[str, Any] = {}
            if clean_orcid:
                prov["orcid"] = {"source": "openalex", "url": f"https://openalex.org/{short_aid}"}
            cur = c.execute(
                """
                INSERT INTO professors (
                    source_type, openalex_id, university_id, name, normalized_name,
                    department, orcid, provenance_json, works_count, cited_by_count,
                    topics_json, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    "openalex",
                    short_aid,
                    university_id,
                    name,
                    norm_name,
                    "Computer Science & Tech",
                    clean_orcid,
                    json.dumps(prov),
                    works_count,
                    cited_by_count,
                    json.dumps(topics),
                    now,
                ),
            )
            return cur.lastrowid

        if conn is not None:
            return _do(conn)
        with self.db.connect() as c:
            return _do(c)

    def _extract_authors_from_works(
        self,
        works: list[dict[str, Any]],
        target_institution_id: str | None = None,
        allowed_institution_ids: set[str] | None = None,
        likely_faculty_only: bool = True,
    ) -> list[dict[str, Any]]:
        authors: dict[str, dict[str, Any]] = {}
        target_short = short_openalex_id(target_institution_id) if target_institution_id else None
        allowed_short = {short_openalex_id(i) for i in allowed_institution_ids if i} if allowed_institution_ids else None

        for work in works:
            work_topics = work.get("topics") or []
            citations = int(work.get("cited_by_count") or 0)
            for auth in work.get("authorships") or []:
                author_info = auth.get("author") or {}
                aid = short_openalex_id(author_info.get("id"))
                display_name = (author_info.get("display_name") or "").strip()
                if not aid or not display_name:
                    continue

                insts = auth.get("institutions") or []
                matched_inst = None
                for inst in insts:
                    inst_id = short_openalex_id(inst.get("id"))
                    if target_short:
                        if inst_id == target_short:
                            matched_inst = inst
                            break
                    elif allowed_short is not None:
                        if inst_id in allowed_short:
                            matched_inst = inst
                            break
                    elif (inst.get("country_code") or "").upper() == "US":
                        matched_inst = inst
                        break
                if matched_inst is None:
                    continue

                entry = authors.setdefault(
                    aid,
                    {
                        "openalex_id": aid,
                        "name": display_name,
                        "orcid": author_info.get("orcid"),
                        "institution": matched_inst,
                        "last_author_count": 0,
                        "paper_count": 0,
                        "cited_sum": 0,
                        "topics": Counter(),
                    },
                )
                entry["paper_count"] += 1
                entry["cited_sum"] += citations
                if auth.get("author_position") == "last":
                    entry["last_author_count"] += 1
                for t in work_topics:
                    entry["topics"][t] += 1

        ranked = []
        for entry in authors.values():
            if likely_faculty_only and not (
                entry["last_author_count"] >= 1 or entry["paper_count"] >= 2
            ):
                continue
            entry["top_topics"] = [
                {"name": name, "count": count}
                for name, count in entry["topics"].most_common(6)
            ]
            ranked.append(entry)

        ranked.sort(
            key=lambda x: (x["last_author_count"], x["paper_count"], x["cited_sum"]),
            reverse=True,
        )
        return ranked

    async def discover_by_university(
        self,
        university_id: int,
        source_mode: str = "hybrid",
        keyword: str = "",
        likely_faculty_only: bool = True,
        limit: int = 40,
    ) -> dict[str, Any]:
        univ = self.db.get_university(university_id)
        if not univ:
            raise ValueError(f"University {university_id} not found")

        results_by_id: dict[int, dict[str, Any]] = {}
        ordered_ids: list[int] = []
        seen_names: set[str] = set()

        # 1. Verified CSRankings CS faculty first
        if source_mode in ("hybrid", "verified_only"):
            sql = """
                SELECT p.*, u.name AS university_name, u.state AS university_state
                FROM professors p
                JOIN universities u ON u.id = p.university_id
                WHERE p.university_id = ? AND p.source_type = 'csrankings'
            """
            params: list[Any] = [university_id]
            if keyword.strip():
                like = f"%{keyword.strip().lower()}%"
                sql += " AND (LOWER(p.name) LIKE ? OR LOWER(p.topics_json) LIKE ? OR LOWER(COALESCE(p.interest_summary, '')) LIKE ?)"
                params.extend([like, like, like])
            sql += " ORDER BY p.cited_by_count DESC, p.name ASC LIMIT ?"
            params.append(limit)
            with self.db.connect() as conn:
                for row in conn.execute(sql, params).fetchall():
                    d = format_professor_summary(dict(row))
                    results_by_id[d["id"]] = d
                    ordered_ids.append(d["id"])
                    seen_names.add(normalize_person_name(d["name"]))

        # 2. OpenAlex CS & tech researchers
        if source_mode in ("hybrid", "openalex_only") and len(ordered_ids) < limit:
            oa_inst_id = univ.get("openalex_id")
            if not oa_inst_id:
                resolved = await self.openalex.resolve_institution(univ["name"])
                if resolved and resolved.get("openalex_id"):
                    self._upsert_university(resolved)
                    univ = self.db.get_university(university_id) or univ
                    oa_inst_id = univ.get("openalex_id")

            if oa_inst_id:
                works = await self.openalex.search_cs_works(
                    institution_id=oa_inst_id,
                    topic_query=keyword.strip() or None,
                    per_page=50,
                )
                oa_authors = self._extract_authors_from_works(
                    works,
                    target_institution_id=oa_inst_id,
                    likely_faculty_only=likely_faculty_only,
                )
                for author in oa_authors:
                    if len(ordered_ids) >= limit:
                        break
                    norm_a = normalize_person_name(author["name"])
                    if norm_a in seen_names and source_mode == "hybrid":
                        continue
                    pid = self._upsert_openalex_author(
                        author_id=author["openalex_id"],
                        name=author["name"],
                        university_id=university_id,
                        orcid=author["orcid"],
                        topics=author["top_topics"],
                        works_count=author["paper_count"],
                        cited_by_count=author["cited_sum"],
                    )
                    if pid not in results_by_id:
                        row = self.db.get_professor_row(pid)
                        if row:
                            results_by_id[pid] = format_professor_summary(row)
                            ordered_ids.append(pid)
                            seen_names.add(norm_a)

        profs = [results_by_id[pid] for pid in ordered_ids]
        verified_count = sum(1 for p in profs if p["source_type"] == "csrankings")
        openalex_count = sum(1 for p in profs if p["source_type"] != "csrankings")
        return {
            "university": {
                "id": univ["id"],
                "openalex_id": univ.get("openalex_id"),
                "ror": univ.get("ror"),
                "csrankings_name": univ.get("csrankings_name"),
                "name": univ["name"],
                "state": univ.get("state"),
                "city": univ.get("city"),
                "homepage_url": univ.get("homepage_url"),
                "works_count": int(univ.get("works_count") or 0),
                "has_verified_cs_roster": bool(univ.get("has_verified_cs_roster")),
            },
            "professors": profs,
            "source_breakdown": {
                "verified_cs_faculty": verified_count,
                "openalex_researchers": openalex_count,
            },
        }

    async def discover_by_topic(
        self,
        topic: str,
        state: str | None = None,
        university_id: int | None = None,
        verified_only: bool = False,
        likely_faculty_only: bool = True,
        limit: int = 40,
    ) -> dict[str, Any]:
        clean_topic = topic.strip()
        if not clean_topic:
            return {"topic": "", "professors": [], "source_breakdown": {"verified_cs_faculty": 0, "openalex_researchers": 0}}

        inst_oa_id = None
        state_inst_ids: list[str] | None = None
        if university_id is not None:
            univ = self.db.get_university(university_id)
            if univ:
                inst_oa_id = univ.get("openalex_id")
        elif state:
            state_univs = await self.search_universities(query="", state=state, limit=20)
            state_inst_ids = [u["openalex_id"] for u in state_univs if u.get("openalex_id")]
            if not state_inst_ids:
                return {
                    "topic": clean_topic,
                    "professors": [],
                    "source_breakdown": {"verified_cs_faculty": 0, "openalex_researchers": 0},
                }

        works = await self.openalex.search_cs_works(
            institution_id=inst_oa_id,
            institution_ids=state_inst_ids,
            topic_query=clean_topic,
            per_page=50,
        )
        oa_authors = self._extract_authors_from_works(
            works,
            target_institution_id=inst_oa_id,
            allowed_institution_ids=set(state_inst_ids) if state_inst_ids else None,
            likely_faculty_only=likely_faculty_only,
        )

        profs: list[dict[str, Any]] = []
        seen_ids: set[int] = set()
        candidate_pids: list[int] = []

        with self.db.connect() as conn:
            for author in oa_authors:
                inst_raw = author["institution"]
                inst_name = inst_raw.get("display_name") or ""
                univ_id = (
                    university_id
                    if university_id is not None
                    else (
                        self._upsert_university(
                            {
                                "openalex_id": inst_raw.get("id"),
                                "ror": inst_raw.get("ror"),
                                "name": inst_name,
                            },
                            conn=conn,
                        )
                        if inst_name
                        else None
                    )
                )
                pid = self._upsert_openalex_author(
                    author_id=author["openalex_id"],
                    name=author["name"],
                    university_id=univ_id,
                    orcid=author["orcid"],
                    topics=author["top_topics"],
                    works_count=author["paper_count"],
                    cited_by_count=author["cited_sum"],
                    conn=conn,
                )
                if pid not in seen_ids:
                    seen_ids.add(pid)
                    candidate_pids.append(pid)

        for pid in candidate_pids:
            row = self.db.get_professor_row(pid)
            if not row:
                continue
            if verified_only and row["source_type"] != "csrankings":
                continue
            if state and (row.get("university_state") or "").upper() != state.strip().upper():
                continue
            profs.append(format_professor_summary(row))
            if len(profs) >= limit:
                break

        # Sort verified CS faculty slightly higher while respecting topic relevance
        profs.sort(key=lambda p: (p["source_type"] == "csrankings", p["cited_by_count"]), reverse=True)
        verified_count = sum(1 for p in profs if p["source_type"] == "csrankings")
        openalex_count = len(profs) - verified_count
        return {
            "topic": clean_topic,
            "professors": profs,
            "source_breakdown": {
                "verified_cs_faculty": verified_count,
                "openalex_researchers": openalex_count,
            },
        }

    async def hydrate_professor_academics(self, professor_id: int) -> dict[str, Any]:
        row = self.db.get_professor_row(professor_id)
        if not row:
            raise ValueError(f"Professor {professor_id} not found")

        oa_author_id = row.get("openalex_id")
        author_meta = None
        if not oa_author_id:
            inst_oa_id = row.get("university_openalex_id")
            if not inst_oa_id and row.get("university_name"):
                resolved_inst = await self.openalex.resolve_institution(row["university_name"])
                if resolved_inst and resolved_inst.get("openalex_id"):
                    self._upsert_university(resolved_inst)
                    inst_oa_id = resolved_inst["openalex_id"]

            author_meta = await self.openalex.get_author_by_orcid_or_name(
                name=row["name"],
                institution_id=inst_oa_id,
                orcid=row.get("orcid"),
            )
            if author_meta:
                oa_author_id = short_openalex_id(author_meta.get("id"))

        works: list[dict[str, Any]] = []
        if oa_author_id:
            works = await self.openalex.get_author_works(oa_author_id, per_page=15)

        topics = _aggregate_topics(works)
        if not topics and author_meta:
            topics = [
                {"name": t.get("display_name"), "count": int(t.get("count") or 1)}
                for t in (author_meta.get("topics") or [])[:8]
                if isinstance(t, dict) and t.get("display_name")
            ]

        now = utc_now_iso()
        with self.db.connect() as conn:
            for work in works:
                conn.execute(
                    """
                    INSERT INTO papers (
                        professor_id, openalex_work_id, doi, title, year, venue,
                        cited_by_count, abstract, topics_json, url
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(professor_id, openalex_work_id) DO UPDATE SET
                        doi = COALESCE(excluded.doi, papers.doi),
                        title = excluded.title,
                        year = COALESCE(excluded.year, papers.year),
                        venue = COALESCE(excluded.venue, papers.venue),
                        cited_by_count = excluded.cited_by_count,
                        abstract = CASE WHEN length(excluded.abstract) > length(papers.abstract) THEN excluded.abstract ELSE papers.abstract END,
                        topics_json = excluded.topics_json,
                        url = COALESCE(excluded.url, papers.url)
                    """,
                    (
                        professor_id,
                        work.get("openalex_work_id"),
                        work.get("doi"),
                        work["title"],
                        work.get("year"),
                        work.get("venue"),
                        int(work.get("cited_by_count") or 0),
                        work.get("abstract") or "",
                        json.dumps(work.get("topics") or []),
                        work.get("url"),
                    ),
                )

            author_orcid = None
            works_count = row.get("works_count") or 0
            cited_by_count = row.get("cited_by_count") or 0
            if author_meta:
                raw_orcid = author_meta.get("orcid")
                if raw_orcid:
                    author_orcid = raw_orcid.replace("https://orcid.org/", "").strip("/")
                works_count = max(works_count, int(author_meta.get("works_count") or 0))
                cited_by_count = max(cited_by_count, int(author_meta.get("cited_by_count") or 0))

            # Avoid UNIQUE conflict on openalex_id if another row already claimed it
            safe_oa_id = oa_author_id
            if safe_oa_id:
                other = conn.execute(
                    "SELECT id FROM professors WHERE openalex_id = ? AND id != ?",
                    (safe_oa_id, professor_id),
                ).fetchone()
                if other:
                    safe_oa_id = None

            conn.execute(
                """
                UPDATE professors SET
                    openalex_id = COALESCE(openalex_id, ?),
                    orcid = COALESCE(orcid, ?),
                    works_count = ?,
                    cited_by_count = ?,
                    topics_json = CASE WHEN ? != '[]' THEN ? ELSE topics_json END,
                    updated_at = ?
                WHERE id = ?
                """,
                (
                    safe_oa_id,
                    author_orcid,
                    works_count,
                    cited_by_count,
                    json.dumps(topics),
                    json.dumps(topics),
                    now,
                    professor_id,
                ),
            )

        return self.db.get_professor_row(professor_id) or row
