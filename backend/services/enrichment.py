from __future__ import annotations

import asyncio
import hashlib
import ipaddress
import json
import re
import socket
from typing import Any
from urllib.parse import parse_qs, quote_plus, urljoin, urlparse

import httpx
from bs4 import BeautifulSoup

from backend.config import (
    CACHE_TTL_DAYS,
    ORCID_BASE_URL,
    SEMANTIC_SCHOLAR_BASE_URL,
    USER_AGENT,
)
from backend.db import Database, utc_now_iso
from backend.services.discovery import DiscoveryService, format_professor_summary
from backend.services.interests import synthesize_interests_deterministic

EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,12}\b")
# Matches either bracketed/parenthesized [at]/(at) with dots OR plain " at " strictly with obfuscated [dot]/(dot)/" dot "
OBFUSCATED_BRACKETED_AT_RE = re.compile(
    r"\b([A-Za-z0-9._%+\-]+)\s*(?:\[at\]|\(at\))\s*([A-Za-z0-9.\-]+(?:\s*(?:\[dot\]|\(dot\)|\s+dot\s+|\.)\s*[A-Za-z0-9.\-]+)+)",
    re.IGNORECASE,
)
OBFUSCATED_WORD_AT_DOT_RE = re.compile(
    r"\b([A-Za-z0-9._%+\-]+)\s+at\s+([A-Za-z0-9\-]+(?:\s*(?:\[dot\]|\(dot\)|\s+dot\s+)\s*[A-Za-z0-9\-]+)+)",
    re.IGNORECASE,
)
SCHOLAR_ID_RE = re.compile(r"scholar\.google\.[a-z.]+/citations\?[^\s\"'<>]*user=([A-Za-z0-9_-]{6,32})", re.IGNORECASE)
LINKEDIN_RE = re.compile(r"https?://(?:www\.)?linkedin\.com/in/([A-Za-z0-9_%.\-]+)", re.IGNORECASE)
OFFICE_PHONE_RE = re.compile(
    r"(?:(?:Office|Room|Location)\s*[:\-]\s*([^\n|;]{2,60})|(?:Phone|Tel|Telephone)\s*[:\-]\s*([\+\d\(\)\s.\-]{7,24}))",
    re.IGNORECASE,
)

IGNORED_EMAIL_PREFIXES = (
    "webmaster@",
    "noreply@",
    "no-reply@",
    "donotreply@",
    "info@",
    "admin@",
    "support@",
    "helpdesk@",
    "communications@",
    "admissions@",
    "registrar@",
    "accessibility@",
    "privacy@",
    "security@",
)
IGNORED_EMAIL_SUFFIXES = (
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".svg",
    ".webp",
    ".css",
    ".js",
    ".wixpress.com",
    "@example.com",
    "@sentry.io",
)

NON_HOMEPAGE_HOSTS = (
    "twitter.com",
    "x.com",
    "github.com",
    "gitlab.com",
    "dblp.org",
    "orcid.org",
    "researchgate.net",
    "semanticscholar.org",
    "facebook.com",
    "instagram.com",
    "youtube.com",
    "bsky.app",
    "mastodon.social",
    "arxiv.org",
)


def is_safe_public_url(url: str | None) -> bool:
    """Reject non-HTTP(S) schemes, localhost, and private/link-local/loopback IPs (SSRF guard)."""
    if not url:
        return False
    parsed = urlparse(url.strip())
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return False
    host = parsed.hostname.lower().rstrip(".")
    if host in ("localhost", "ip6-localhost") or host.endswith((".local", ".internal", ".localhost")):
        return False
    try:
        ip = ipaddress.ip_address(host)
        return ip.is_global
    except ValueError:
        pass
    try:
        infos = socket.getaddrinfo(host, None)
    except OSError:
        # Allow through only if DNS fails in offline/mocked tests (HTTP client will fail safely if unreachable)
        return True
    for info in infos:
        addr = info[4][0]
        try:
            ip = ipaddress.ip_address(addr)
            if not ip.is_global:
                return False
        except ValueError:
            return False
    return True


def _is_valid_academic_or_personal_email(email: str) -> bool:
    low = email.strip().lower()
    if any(low.startswith(prefix) for prefix in IGNORED_EMAIL_PREFIXES):
        return False
    if any(low.endswith(suffix) for suffix in IGNORED_EMAIL_SUFFIXES):
        return False
    if "@" not in low or "." not in low.split("@", 1)[1]:
        return False
    return True


def extract_contacts_from_html(html: str, page_url: str) -> dict[str, Any]:
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "noscript"]):
        tag.decompose()

    raw_emails: list[str] = []
    scholar_id: str | None = None
    linkedin_url: str | None = None

    for a in soup.find_all("a", href=True):
        href = str(a["href"]).strip()
        if href.lower().startswith("mailto:"):
            addr = href[7:].split("?", 1)[0].strip()
            if _is_valid_academic_or_personal_email(addr):
                raw_emails.append(addr.lower())
        if not scholar_id and "scholar.google." in href.lower():
            parsed = urlparse(href)
            qs = parse_qs(parsed.query)
            uid = (qs.get("user") or [None])[0]
            if uid and re.match(r"^[A-Za-z0-9_-]{6,32}$", uid):
                scholar_id = uid
        if not linkedin_url and "linkedin.com/in/" in href.lower():
            m = LINKEDIN_RE.search(href)
            if m:
                linkedin_url = f"https://www.linkedin.com/in/{m.group(1).rstrip('/')}"

    text = soup.get_text(separator="\n")

    for match in EMAIL_RE.findall(text):
        if _is_valid_academic_or_personal_email(match):
            raw_emails.append(match.lower())

    for regex in (OBFUSCATED_BRACKETED_AT_RE, OBFUSCATED_WORD_AT_DOT_RE):
        for user_part, domain_part in regex.findall(text):
            normalized_domain = re.sub(
                r"\s*(?:\[dot\]|\(dot\)|\s+dot\s+)\s*", ".", domain_part, flags=re.IGNORECASE
            )
            normalized_domain = re.sub(r"\s+", "", normalized_domain).strip(".")
            candidate = f"{user_part.strip()}@{normalized_domain}".lower()
            if _is_valid_academic_or_personal_email(candidate):
                raw_emails.append(candidate)

    if not scholar_id:
        m = SCHOLAR_ID_RE.search(html)
        if m:
            scholar_id = m.group(1)

    if not linkedin_url:
        m = LINKEDIN_RE.search(html)
        if m:
            linkedin_url = f"https://www.linkedin.com/in/{m.group(1).rstrip('/')}"

    # Deduplicate emails, prioritizing .edu addresses first
    seen: set[str] = set()
    unique_emails: list[str] = []
    for em in raw_emails:
        if em not in seen:
            seen.add(em)
            unique_emails.append(em)
    unique_emails.sort(key=lambda e: (not e.endswith(".edu"), e))

    # Extract office and/or phone snippets
    contact_bits: list[str] = []
    for office, phone in OFFICE_PHONE_RE.findall(text):
        if office and office.strip():
            bit = f"Office: {office.strip()}"
            if bit not in contact_bits:
                contact_bits.append(bit)
        if phone and phone.strip():
            bit = f"Phone: {phone.strip()}"
            if bit not in contact_bits:
                contact_bits.append(bit)
        if len(contact_bits) >= 2:
            break

    return {
        "emails": unique_emails[:3],
        "phone_office": " | ".join(contact_bits) if contact_bits else None,
        "scholar_id": scholar_id,
        "scholar_url": f"https://scholar.google.com/citations?user={scholar_id}" if scholar_id else None,
        "linkedin_url": linkedin_url,
        "source_url": page_url,
    }


def extract_domain(url: str | None) -> str | None:
    if not url:
        return None
    netloc = urlparse(url).netloc.lower().split(":", 1)[0]
    if netloc.startswith("www."):
        netloc = netloc[4:]
    if not netloc:
        return None
    parts = [p for p in netloc.split(".") if p]
    # Normalize US university subdomains (e.g. web.mit.edu, eecs.berkeley.edu -> mit.edu, berkeley.edu)
    if len(parts) >= 2 and parts[-1] == "edu":
        return ".".join(parts[-2:])
    return netloc


def build_fallback_search_links(
    name: str,
    university_name: str,
    university_domain: str | None = None,
) -> dict[str, str]:
    q_person = quote_plus(f"{name} {university_name}".strip())
    q_scholar = quote_plus(f'"{name}" {university_name}'.strip())
    if university_domain:
        q_dir = quote_plus(f'site:{university_domain} "{name}" email OR faculty')
    else:
        q_dir = quote_plus(f'"{name}" "{university_name}" faculty email')
    return {
        "google_scholar": f"https://scholar.google.com/scholar?q={q_scholar}",
        "linkedin": f"https://www.linkedin.com/search/results/people/?keywords={q_person}",
        "university_directory": f"https://duckduckgo.com/?q={q_dir}",
    }


class EnrichmentService:
    def __init__(
        self,
        db: Database,
        discovery: DiscoveryService,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self.db = db
        self.discovery = discovery
        self._http_client = http_client

    async def _fetch_cached_json(
        self,
        client: httpx.AsyncClient,
        cache_prefix: str,
        url: str,
        headers: dict[str, str],
        ttl_days: int,
    ) -> dict[str, Any] | None:
        key = f"{cache_prefix}:{hashlib.sha256(url.encode('utf-8')).hexdigest()[:24]}"
        cached = self.db.get_cache(key)
        if cached is not None:
            return cached
        resp = await client.get(url, headers=headers)
        if resp.status_code != 200:
            return None
        data = resp.json()
        self.db.set_cache(key, data, ttl_seconds=ttl_days * 86400)
        return data

    async def _enrich_missing_abstracts_s2(
        self, client: httpx.AsyncClient, professor_id: int
    ) -> int:
        papers = self.db.get_professor_papers(professor_id)
        updated = 0
        for paper in papers[:3]:
            if paper.get("abstract") or not paper.get("doi"):
                continue
            doi = str(paper["doi"]).replace("https://doi.org/", "").replace("http://doi.org/", "").strip()
            if not doi:
                continue
            url = f"{SEMANTIC_SCHOLAR_BASE_URL}/paper/DOI:{doi}?fields=abstract,tldr"
            try:
                data = await self._fetch_cached_json(
                    client,
                    "s2",
                    url,
                    headers={"User-Agent": USER_AGENT},
                    ttl_days=CACHE_TTL_DAYS["semantic_scholar"],
                )
            except Exception:
                continue
            if not data:
                continue
            abstract = data.get("abstract") or ((data.get("tldr") or {}).get("text")) or ""
            if abstract:
                with self.db.connect() as conn:
                    conn.execute(
                        "UPDATE papers SET abstract = ? WHERE id = ?",
                        (abstract, paper["id"]),
                    )
                updated += 1
        return updated

    async def _fetch_orcid_data(
        self,
        client: httpx.AsyncClient,
        orcid: str | None,
        name: str,
        university_name: str | None,
    ) -> tuple[str | None, dict[str, Any] | None]:
        headers = {"Accept": "application/json", "User-Agent": USER_AGENT}
        target_orcid = orcid
        if not target_orcid and name:
            q = quote_plus(f'"{name}"' + (f' AND affiliation-org-name:"{university_name}"' if university_name else ""))
            search_url = f"{ORCID_BASE_URL}/expanded-search/?q={q}&rows=3"
            try:
                search_data = await self._fetch_cached_json(
                    client, "orcid_search", search_url, headers=headers, ttl_days=CACHE_TTL_DAYS["orcid"]
                )
            except Exception:
                search_data = None
            results = (search_data or {}).get("expanded-result") or []
            if len(results) == 1 and results[0].get("orcid-id"):
                target_orcid = results[0]["orcid-id"]

        if not target_orcid:
            return None, None

        clean_orcid = target_orcid.replace("https://orcid.org/", "").strip("/")
        record_url = f"{ORCID_BASE_URL}/{clean_orcid}"
        try:
            record = await self._fetch_cached_json(
                client, "orcid", record_url, headers=headers, ttl_days=CACHE_TTL_DAYS["orcid"]
            )
        except Exception:
            return clean_orcid, None
        return clean_orcid, record

    def _parse_orcid_record(self, orcid: str, record: dict[str, Any]) -> dict[str, Any]:
        person = record.get("person") or {}
        emails_list = ((person.get("emails") or {}).get("email")) or []
        email = None
        for item in emails_list:
            cand = item.get("email")
            if cand and _is_valid_academic_or_personal_email(cand):
                email = cand.strip().lower()
                break

        homepage_candidates: list[str] = []
        scholar_id = None
        linkedin_url = None
        urls = ((person.get("researcher-urls") or {}).get("researcher-url")) or []
        for u in urls:
            val = ((u.get("url") or {}).get("value") or "").strip()
            if not val:
                continue
            low = val.lower()
            if "scholar.google." in low and not scholar_id:
                qs = parse_qs(urlparse(val).query)
                uid = (qs.get("user") or [None])[0]
                if uid:
                    scholar_id = uid
            elif "linkedin.com/in/" in low and not linkedin_url:
                m = LINKEDIN_RE.search(val)
                if m:
                    linkedin_url = f"https://www.linkedin.com/in/{m.group(1).rstrip('/')}"
            else:
                parsed_u = urlparse(val)
                host = (parsed_u.hostname or "").lower()
                if parsed_u.scheme in ("http", "https") and host:
                    if not any(host == bad or host.endswith(f".{bad}") for bad in NON_HOMEPAGE_HOSTS):
                        homepage_candidates.append(val)

        homepage_candidates.sort(key=lambda u: not (urlparse(u).hostname or "").lower().endswith(".edu"))
        homepage_url = homepage_candidates[0] if homepage_candidates else None

        department = None
        title = None
        emp_groups = (
            ((record.get("activities-summary") or {}).get("employments") or {}).get(
                "affiliation-group"
            )
            or []
        )
        for group in emp_groups:
            summaries = group.get("summaries") or []
            for s in summaries:
                emp = s.get("employment-summary") or {}
                if not department and emp.get("department-name"):
                    department = emp["department-name"]
                if not title and emp.get("role-title"):
                    title = emp["role-title"]
                if department and title:
                    break
            if department and title:
                break

        return {
            "orcid": orcid,
            "email": email,
            "homepage_url": homepage_url,
            "scholar_id": scholar_id,
            "scholar_url": f"https://scholar.google.com/citations?user={scholar_id}" if scholar_id else None,
            "linkedin_url": linkedin_url,
            "department": department,
            "title": title,
            "source_url": f"https://orcid.org/{orcid}",
        }

    async def _discover_homepage_via_ddg(
        self,
        client: httpx.AsyncClient,
        name: str,
        university_name: str,
        university_domain: str | None,
    ) -> list[str]:
        query = (
            f'site:{university_domain} "{name}"'
            if university_domain
            else f'"{name}" "{university_name}" faculty'
        )
        try:
            resp = await client.get(
                "https://html.duckduckgo.com/html/",
                params={"q": query},
                headers={"User-Agent": USER_AGENT},
                timeout=8.0,
            )
            if resp.status_code != 200 or "text/html" not in resp.headers.get("content-type", ""):
                return []
        except Exception:
            return []

        soup = BeautifulSoup(resp.text, "html.parser")
        candidates: list[str] = []
        for a in soup.select("a.result__a"):
            href = str(a.get("href") or "").strip()
            if "uddg=" in href:
                qs = parse_qs(urlparse(href).query)
                href = (qs.get("uddg") or [""])[0]
            parsed = urlparse(href)
            if parsed.scheme in ("http", "https") and parsed.netloc:
                if university_domain and university_domain not in parsed.netloc.lower():
                    continue
                if href not in candidates:
                    candidates.append(href)
            if len(candidates) >= 2:
                break
        return candidates

    def build_professor_detail(self, professor_id: int) -> dict[str, Any]:
        row = self.db.get_professor_row(professor_id)
        if not row:
            raise ValueError(f"Professor {professor_id} not found")
        summary = format_professor_summary(row)
        provenance = json.loads(row.get("provenance_json") or "{}")
        papers = self.db.get_professor_papers(professor_id)
        drafts = self.db.get_professor_drafts(professor_id)
        domain = extract_domain(row.get("university_homepage_url") or row.get("homepage_url"))
        fallback = build_fallback_search_links(
            row["name"], row.get("university_name") or "", domain
        )
        return {
            **summary,
            "provenance": provenance,
            "papers": papers,
            "drafts": drafts,
            "fallback_links": fallback,
        }

    async def enrich_professor(self, professor_id: int) -> dict[str, Any]:
        row = self.db.get_professor_row(professor_id)
        if not row:
            raise ValueError(f"Professor {professor_id} not found")

        steps: list[dict[str, str]] = []
        owns_client = self._http_client is None
        client = self._http_client or httpx.AsyncClient(
            timeout=8.0,
            follow_redirects=True,
            headers={"User-Agent": USER_AGENT},
        )

        try:
            # Step 1: Hydrate OpenAlex papers & topics
            try:
                row = await self.discovery.hydrate_professor_academics(professor_id)
                paper_count = len(self.db.get_professor_papers(professor_id))
                steps.append(
                    {
                        "step": "openalex_papers",
                        "status": "ok",
                        "detail": f"Loaded {paper_count} papers and research topics from OpenAlex.",
                    }
                )
            except Exception as exc:
                steps.append(
                    {
                        "step": "openalex_papers",
                        "status": "warning",
                        "detail": f"OpenAlex hydration skipped: {exc}",
                    }
                )

            # Step 2: Semantic Scholar abstract fallback
            s2_count = await self._enrich_missing_abstracts_s2(client, professor_id)
            if s2_count:
                steps.append(
                    {
                        "step": "semantic_scholar",
                        "status": "ok",
                        "detail": f"Filled {s2_count} missing abstract(s) via Semantic Scholar.",
                    }
                )
            else:
                steps.append(
                    {
                        "step": "semantic_scholar",
                        "status": "skipped",
                        "detail": "No missing DOI abstracts needed fallback.",
                    }
                )

            prov = json.loads(row.get("provenance_json") or "{}")
            updates: dict[str, Any] = {}

            def _apply_field(field: str, value: str | None, source: str, source_url: str | None) -> None:
                if not value:
                    return
                existing_source = prov.get(field, {}).get("source")
                if existing_source in ("manual", "csrankings"):
                    return
                # Don't clobber an already-set higher-confidence field unless empty
                existing_val = updates.get(field) or row.get(field)
                if existing_val and source == "scraped_faculty_page":
                    return
                updates[field] = value
                prov[field] = {"source": source, "url": source_url}

            # Step 3: ORCID Public API
            orcid_id, orcid_record = await self._fetch_orcid_data(
                client,
                row.get("orcid"),
                row["name"],
                row.get("university_name"),
            )
            if orcid_id and orcid_record:
                parsed_orcid = self._parse_orcid_record(orcid_id, orcid_record)
                src_url = parsed_orcid["source_url"]
                for f in ("orcid", "email", "homepage_url", "scholar_id", "scholar_url", "linkedin_url", "department", "title"):
                    _apply_field(f, parsed_orcid.get(f), "verified_orcid", src_url)
                steps.append(
                    {
                        "step": "orcid",
                        "status": "ok",
                        "detail": f"Checked ORCID {orcid_id}.",
                    }
                )
            else:
                steps.append(
                    {
                        "step": "orcid",
                        "status": "skipped",
                        "detail": "No matching public ORCID record found.",
                    }
                )

            # Step 4: Faculty / personal homepage extraction
            candidate_urls: list[str] = []
            primary_hp = updates.get("homepage_url") or row.get("homepage_url")
            if primary_hp:
                candidate_urls.append(primary_hp)
            else:
                univ_domain = extract_domain(row.get("university_homepage_url"))
                discovered_urls = await self._discover_homepage_via_ddg(
                    client,
                    row["name"],
                    row.get("university_name") or "",
                    univ_domain,
                )
                candidate_urls.extend(discovered_urls)

            async def _safe_fetch_html(start_url: str) -> tuple[str, httpx.Response | None, str | None]:
                current_url = start_url
                for _ in range(4):
                    if not is_safe_public_url(current_url):
                        return current_url, None, f"{current_url} blocked (unsafe or private address)"
                    resp = await client.get(current_url, timeout=8.0, follow_redirects=False)
                    if resp.status_code in (301, 302, 303, 307, 308) and resp.headers.get("location"):
                        current_url = urljoin(current_url, resp.headers["location"])
                        continue
                    return current_url, resp, None
                return current_url, None, f"{start_url} exceeded redirect limit"

            page_success = False
            page_warnings: list[str] = []
            for url in candidate_urls[:2]:
                try:
                    final_url, resp, err_note = await _safe_fetch_html(url)
                    if err_note or resp is None:
                        page_warnings.append(err_note or f"{url} blocked")
                        continue
                    ctype = resp.headers.get("content-type", "").lower()
                    if resp.status_code != 200:
                        page_warnings.append(f"{final_url} returned HTTP {resp.status_code}")
                        continue
                    if "text/html" not in ctype and "application/xhtml" not in ctype:
                        page_warnings.append(f"{final_url} is not HTML ({ctype or 'unknown'})")
                        continue
                    if len(resp.content) > 2_000_000:
                        page_warnings.append(f"{final_url} exceeded 2MB HTML limit")
                        continue
                    extracted = extract_contacts_from_html(resp.text, final_url)
                    if not (updates.get("homepage_url") or row.get("homepage_url")):
                        _apply_field("homepage_url", final_url, "scraped_faculty_page", final_url)
                    if extracted["emails"]:
                        _apply_field("email", extracted["emails"][0], "scraped_faculty_page", final_url)
                    _apply_field("phone_office", extracted["phone_office"], "scraped_faculty_page", final_url)
                    _apply_field("scholar_id", extracted["scholar_id"], "scraped_faculty_page", final_url)
                    _apply_field("scholar_url", extracted["scholar_url"], "scraped_faculty_page", final_url)
                    _apply_field("linkedin_url", extracted["linkedin_url"], "scraped_faculty_page", final_url)
                    page_success = True
                except Exception as exc:
                    page_warnings.append(f"{url} failed: {exc}")

            if page_success:
                steps.append(
                    {
                        "step": "faculty_page",
                        "status": "ok",
                        "detail": f"Scanned {len(candidate_urls[:2])} public faculty page(s).",
                    }
                )
            elif page_warnings:
                steps.append(
                    {
                        "step": "faculty_page",
                        "status": "warning",
                        "detail": "; ".join(page_warnings),
                    }
                )
            else:
                steps.append(
                    {
                        "step": "faculty_page",
                        "status": "skipped",
                        "detail": "No public homepage URL available; use fallback search links.",
                    }
                )

            # Step 5: Paper-derived research interest synthesis
            papers = self.db.get_professor_papers(professor_id)
            topics = json.loads(row.get("topics_json") or "[]")
            if prov.get("interest_summary", {}).get("source") != "manual":
                updates["interest_summary"] = synthesize_interests_deterministic(topics, papers)

            now = utc_now_iso()
            updates["provenance_json"] = json.dumps(prov)
            updates["last_enriched_at"] = now
            updates["updated_at"] = now

            set_clause = ", ".join(f"{k} = ?" for k in updates)
            with self.db.connect() as conn:
                conn.execute(
                    f"UPDATE professors SET {set_clause} WHERE id = ?",
                    list(updates.values()) + [professor_id],
                )
        finally:
            if owns_client:
                await client.aclose()

        return {
            "professor": self.build_professor_detail(professor_id),
            "steps": steps,
        }

    async def batch_enrich(self, professor_ids: list[int]) -> list[dict[str, Any]]:
        if len(professor_ids) > 20:
            raise ValueError("Batch enrichment is limited to at most 20 professors at a time.")
        sem = asyncio.Semaphore(4)

        async def _one(pid: int) -> dict[str, Any]:
            async with sem:
                try:
                    return await self.enrich_professor(pid)
                except ValueError as exc:
                    return {"professor_id": pid, "error": str(exc)}

        return list(await asyncio.gather(*(_one(pid) for pid in professor_ids)))
