from __future__ import annotations

import hashlib
import json
from typing import Any
from urllib.parse import urlencode

import httpx

from backend.config import CACHE_TTL_DAYS, OPENALEX_BASE_URL, US_STATES, USER_AGENT
from backend.db import Database

STATE_NAME_TO_CODE: dict[str, str] = {v.lower(): k for k, v in US_STATES.items()}


class OpenAlexRateLimitError(Exception):
    def __init__(
        self,
        message: str = "OpenAlex daily budget or per-second rate limit reached.",
        remaining: str | None = None,
        reset: str | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.remaining = remaining
        self.reset = reset


def short_openalex_id(raw_id: str | None) -> str | None:
    if not raw_id:
        return None
    return raw_id.rstrip("/").split("/")[-1]


def normalize_state_code(region: str | None) -> str | None:
    if not region:
        return None
    cleaned = region.strip()
    if cleaned.upper() in US_STATES:
        return cleaned.upper()
    return STATE_NAME_TO_CODE.get(cleaned.lower())


def reconstruct_abstract(inverted_index: dict[str, list[int]] | None) -> str:
    if not inverted_index:
        return ""
    max_pos = -1
    for positions in inverted_index.values():
        if positions:
            m = max(positions)
            if m > max_pos:
                max_pos = m
    if max_pos < 0:
        return ""
    words = [""] * (max_pos + 1)
    for word, positions in inverted_index.items():
        for pos in positions:
            if 0 <= pos <= max_pos:
                words[pos] = word
    return " ".join(w for w in words if w).strip()


def _parse_work(item: dict[str, Any]) -> dict[str, Any]:
    primary = item.get("primary_location") or {}
    source = primary.get("source") or {}
    oa = item.get("open_access") or {}
    doi = item.get("doi")
    url = primary.get("landing_page_url") or oa.get("oa_url") or doi
    topics = [
        t.get("display_name")
        for t in (item.get("topics") or [])
        if isinstance(t, dict) and t.get("display_name")
    ]
    return {
        "openalex_work_id": short_openalex_id(item.get("id")),
        "doi": doi,
        "title": item.get("title") or item.get("display_name") or "Untitled Paper",
        "year": item.get("publication_year"),
        "venue": source.get("display_name"),
        "cited_by_count": int(item.get("cited_by_count") or 0),
        "abstract": reconstruct_abstract(item.get("abstract_inverted_index")),
        "topics": topics[:5],
        "url": url,
        "authorships": item.get("authorships") or [],
    }


def _parse_institution(item: dict[str, Any]) -> dict[str, Any]:
    geo = item.get("geo") or {}
    return {
        "openalex_id": short_openalex_id(item.get("id")),
        "ror": item.get("ror"),
        "name": item.get("display_name") or "",
        "city": geo.get("city"),
        "state": normalize_state_code(geo.get("region")),
        "homepage_url": item.get("homepage_url"),
        "works_count": int(item.get("works_count") or 0),
    }


class OpenAlexClient:
    def __init__(
        self,
        db: Database,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self.db = db
        self._http_client = http_client

    def _cache_key(self, path: str, params: dict[str, Any]) -> str:
        clean = {k: str(v) for k, v in sorted(params.items()) if k != "api_key" and v is not None}
        digest = hashlib.sha256(f"{path}?{urlencode(clean)}".encode("utf-8")).hexdigest()[:24]
        return f"openalex:{path.strip('/')}:{digest}"

    def _record_budget_headers(self, headers: httpx.Headers) -> None:
        limit = headers.get("X-RateLimit-Limit")
        remaining = headers.get("X-RateLimit-Remaining")
        used = headers.get("X-RateLimit-Credits-Used")
        reset = headers.get("X-RateLimit-Reset")
        if any(v is not None for v in (limit, remaining, used, reset)):
            self.db.set_setting(
                "openalex_budget_json",
                json.dumps(
                    {
                        "limit": limit,
                        "remaining": remaining,
                        "credits_used": used,
                        "reset": reset,
                    }
                ),
            )

    def get_budget_status(self) -> dict[str, Any]:
        raw = self.db.get_setting("openalex_budget_json")
        if not raw:
            return {}
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            return {}

    async def _get(self, path: str, params: dict[str, Any], ttl_days: int) -> dict[str, Any]:
        cache_key = self._cache_key(path, params)
        cached = self.db.get_cache(cache_key)
        if cached is not None:
            return cached

        req_params = {k: v for k, v in params.items() if v is not None}
        req_headers = {"User-Agent": USER_AGENT}
        api_key = self.db.get_setting("openalex_api_key")
        if api_key:
            req_headers["Authorization"] = f"Bearer {api_key.strip()}"

        owns_client = self._http_client is None
        client = self._http_client or httpx.AsyncClient(
            timeout=20.0,
            follow_redirects=True,
        )
        try:
            resp = await client.get(
                f"{OPENALEX_BASE_URL}{path}",
                params=req_params,
                headers=req_headers,
            )
        finally:
            if owns_client:
                await client.aclose()

        self._record_budget_headers(resp.headers)
        if resp.status_code == 429:
            raise OpenAlexRateLimitError(
                message=(
                    "OpenAlex rate limit or daily budget reached. "
                    "Add a free OpenAlex API key in Settings for 10x daily budget, or retry after reset."
                ),
                remaining=resp.headers.get("X-RateLimit-Remaining"),
                reset=resp.headers.get("X-RateLimit-Reset"),
            )
        resp.raise_for_status()
        data = resp.json()
        self.db.set_cache(cache_key, data, ttl_seconds=ttl_days * 86400)
        return data

    async def search_us_universities(
        self,
        query: str = "",
        state: str | None = None,
        per_page: int = 100,
        page: int = 1,
    ) -> list[dict[str, Any]]:
        filters = ["country_code:US", "type:education"]
        target_state = state.strip().upper() if state and state.strip().upper() in US_STATES else None
        if target_state:
            region_name = US_STATES[target_state]
            if " " in region_name:
                filters.append(f'geo.region:"{region_name}"')
            else:
                filters.append(f"geo.region:{region_name}")
        params: dict[str, Any] = {
            "filter": ",".join(filters),
            "per-page": min(max(per_page, 1), 100),
            "page": max(page, 1),
            "sort": "works_count:desc",
        }
        if query.strip():
            params["search"] = query.strip()

        data = await self._get("/institutions", params, ttl_days=CACHE_TTL_DAYS["institutions"])
        items = [_parse_institution(item) for item in (data.get("results") or [])]
        if target_state:
            return [i for i in items if i["state"] == target_state]
        return items

    async def resolve_institution(self, name: str) -> dict[str, Any] | None:
        if not name.strip():
            return None
        items = await self.search_us_universities(query=name, per_page=5)
        return items[0] if items else None

    async def search_cs_works(
        self,
        institution_id: str | None = None,
        institution_ids: list[str] | None = None,
        topic_query: str | None = None,
        since_year: int = 2020,
        per_page: int = 50,
    ) -> list[dict[str, Any]]:
        filters = [
            "authorships.institutions.country_code:US",
            "topics.field.id:17|22",
            f"publication_year:>{since_year - 1}",
        ]
        if institution_id:
            filters.append(f"authorships.institutions.id:{short_openalex_id(institution_id)}")
        elif institution_ids:
            short_ids = [short_openalex_id(i) for i in institution_ids if i]
            short_ids = [i for i in short_ids if i][:20]
            if short_ids:
                filters.append("authorships.institutions.id:" + "|".join(short_ids))
        params: dict[str, Any] = {
            "filter": ",".join(filters),
            "per-page": min(max(per_page, 1), 50),
            "sort": "cited_by_count:desc" if topic_query else "publication_year:desc",
        }
        if topic_query and topic_query.strip():
            params["search"] = topic_query.strip()

        data = await self._get("/works", params, ttl_days=CACHE_TTL_DAYS["works"])
        return [_parse_work(item) for item in (data.get("results") or [])]

    async def get_author_by_orcid_or_name(
        self,
        name: str,
        institution_id: str | None = None,
        orcid: str | None = None,
    ) -> dict[str, Any] | None:
        if orcid:
            clean_orcid = orcid.replace("https://orcid.org/", "").strip("/")
            data = await self._get(
                "/authors",
                {"filter": f"orcid:https://orcid.org/{clean_orcid}", "per-page": 1},
                ttl_days=CACHE_TTL_DAYS["authors"],
            )
            results = data.get("results") or []
            if results:
                return results[0]

        params: dict[str, Any] = {"search": name.strip(), "per-page": 5}
        if institution_id:
            params["filter"] = f"last_known_institutions.id:{short_openalex_id(institution_id)}"
        data = await self._get("/authors", params, ttl_days=CACHE_TTL_DAYS["authors"])
        results = data.get("results") or []
        if not results and institution_id:
            # Retry without strict last_known_institution filter if author changed schools or metadata lags
            data = await self._get(
                "/authors",
                {
                    "search": name.strip(),
                    "filter": "last_known_institutions.country_code:US",
                    "per-page": 5,
                },
                ttl_days=CACHE_TTL_DAYS["authors"],
            )
            results = data.get("results") or []
        return results[0] if results else None

    async def get_author_works(
        self,
        author_openalex_id: str,
        per_page: int = 15,
    ) -> list[dict[str, Any]]:
        aid = short_openalex_id(author_openalex_id)
        data = await self._get(
            "/works",
            {
                "filter": f"authorships.author.id:{aid}",
                "sort": "publication_year:desc,cited_by_count:desc",
                "per-page": min(max(per_page, 1), 25),
            },
            ttl_days=CACHE_TTL_DAYS["works"],
        )
        return [_parse_work(item) for item in (data.get("results") or [])]
