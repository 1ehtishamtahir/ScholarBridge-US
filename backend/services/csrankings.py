from __future__ import annotations

import csv
import io
import json
import re
from urllib.parse import urlparse

import httpx

from backend.config import CSRANKINGS_BASE_URL, USER_AGENT
from backend.db import Database, utc_now_iso

# Canonical aliases mapping common US CS abbreviations/CSRankings names to full institution names
UNIVERSITY_ALIASES: dict[str, str] = {
    "mit": "massachusetts institute of technology",
    "cmu": "carnegie mellon university",
    "carnegie mellon": "carnegie mellon university",
    "uc berkeley": "university of california berkeley",
    "univ of california berkeley": "university of california berkeley",
    "ucla": "university of california los angeles",
    "uc los angeles": "university of california los angeles",
    "ucsd": "university of california san diego",
    "uc san diego": "university of california san diego",
    "ucsb": "university of california santa barbara",
    "uc santa barbara": "university of california santa barbara",
    "uci": "university of california irvine",
    "uc irvine": "university of california irvine",
    "ucd": "university of california davis",
    "uc davis": "university of california davis",
    "ucsc": "university of california santa cruz",
    "uc santa cruz": "university of california santa cruz",
    "ucr": "university of california riverside",
    "uc riverside": "university of california riverside",
    "uc merced": "university of california merced",
    "caltech": "california institute of technology",
    "georgia tech": "georgia institute of technology",
    "gatech": "georgia institute of technology",
    "uiuc": "university of illinois urbana champaign",
    "univ of illinois at urbana champaign": "university of illinois urbana champaign",
    "university of illinois at urbana champaign": "university of illinois urbana champaign",
    "ut austin": "university of texas at austin",
    "univ of texas at austin": "university of texas at austin",
    "umass amherst": "university of massachusetts amherst",
    "univ of massachusetts amherst": "university of massachusetts amherst",
    "unc chapel hill": "university of north carolina at chapel hill",
    "uw madison": "university of wisconsin madison",
    "university of wisconsin madison": "university of wisconsin madison",
    "nyu": "new york university",
    "usc": "university of southern california",
    "upenn": "university of pennsylvania",
    "univ of pennsylvania": "university of pennsylvania",
    "uchicago": "university of chicago",
    "umich": "university of michigan",
    "university of michigan ann arbor": "university of michigan",
    "uw": "university of washington",
    "uva": "university of virginia",
    "osu": "ohio state university",
    "the ohio state university": "ohio state university",
    "psu": "pennsylvania state university",
    "penn state": "pennsylvania state university",
    "asu": "arizona state university",
    "ncsu": "north carolina state university",
    "nc state": "north carolina state university",
    "virginia tech": "virginia polytechnic institute and state university",
    "vt": "virginia polytechnic institute and state university",
    "rit": "rochester institute of technology",
    "rpi": "rensselaer polytechnic institute",
    "wpi": "worcester polytechnic institute",
    "northeastern": "northeastern university",
    "stanford": "stanford university",
    "harvard": "harvard university",
    "princeton": "princeton university",
    "columbia": "columbia university",
    "cornell": "cornell university",
    "yale": "yale university",
    "brown": "brown university",
    "dartmouth": "dartmouth college",
    "duke": "duke university",
    "jhu": "johns hopkins university",
    "johns hopkins": "johns hopkins university",
    "umd": "university of maryland college park",
    "university of maryland": "university of maryland college park",
    "ut dallas": "university of texas at dallas",
    "tamu": "texas a m university",
    "texas a&m": "texas a m university",
    "texas a&m university": "texas a m university",
    "purdue": "purdue university",
    "purdue university west lafayette": "purdue university",
    "stony brook": "stony brook university",
    "washu": "washington university in st louis",
    "washington university in st louis": "washington university in st louis",
    "cu boulder": "university of colorado boulder",
    "rutgers": "rutgers university",
    "rice": "rice university",
    "vanderbilt": "vanderbilt university",
    "emory": "emory university",
    "tufts": "tufts university",
    "bu": "boston university",
    "ucf": "university of central florida",
    "uf": "university of florida",
    "utah": "university of utah",
    "umn": "university of minnesota",
    "university of minnesota twin cities": "university of minnesota",
    "cuny": "city university of new york",
    "njit": "new jersey institute of technology",
    "ohsu": "oregon health science university",
    "uccs": "university of colorado colorado springs",
    "unc charlotte": "university of north carolina at charlotte",
    "unc greensboro": "university of north carolina at greensboro",
    "missouri s t": "missouri university of science and technology",
    "tti chicago": "toyota technological institute at chicago",
    "ttic": "toyota technological institute at chicago",
    "iupui": "indiana university purdue university indianapolis",
    "umkc": "university of missouri kansas city",
    "umbc": "university of maryland baltimore county",
    "uconn": "university of connecticut",
    "unlv": "university of nevada las vegas",
    "unr": "university of nevada reno",
    "usf": "university of south florida",
    "fiu": "florida international university",
    "gmu": "george mason university",
    "gwu": "george washington university",
    "smu": "southern methodist university",
    "iit": "illinois institute of technology",
    "stevens": "stevens institute of technology",
    "texas tech": "texas tech university",
    "louisiana tech": "louisiana tech university",
    "michigan tech": "michigan technological university",
    "tennessee tech": "tennessee technological university",
    "montana tech": "montana technological university",
}

ORCID_RE = re.compile(r"^\d{4}-\d{4}-\d{4}-\d{3}[\dX]$")
DBLP_SUFFIX_RE = re.compile(r"\s+\d{4}$")


def strip_dblp_suffix(name: str) -> str:
    return DBLP_SUFFIX_RE.sub("", name.strip()).strip()


def normalize_person_name(name: str) -> str:
    cleaned = re.sub(r"[^a-z0-9\s]", " ", strip_dblp_suffix(name).lower())
    return re.sub(r"\s+", " ", cleaned).strip()


def normalize_university_name(name: str) -> str:
    cleaned = name.lower().strip()
    cleaned = cleaned.replace("&", " ")
    cleaned = re.sub(r"[^a-z0-9\s]", " ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    if cleaned in UNIVERSITY_ALIASES:
        return UNIVERSITY_ALIASES[cleaned]
    without_the = cleaned[4:] if cleaned.startswith("the ") else cleaned
    if without_the in UNIVERSITY_ALIASES:
        return UNIVERSITY_ALIASES[without_the]
    # Expand common abbreviations anywhere in the institution name
    expanded = re.sub(r"\buniv\b", "university", without_the)
    expanded = re.sub(r"\binst\b", "institute", expanded)
    return UNIVERSITY_ALIASES.get(expanded, expanded)


def _clean_url(url: str | None) -> str | None:
    if not url:
        return None
    u = url.strip()
    if not u:
        return None
    parsed = urlparse(u)
    if parsed.scheme in ("http", "https") and parsed.netloc:
        return u
    return None


def _clean_orcid(raw: str | None) -> str | None:
    if not raw:
        return None
    val = raw.strip().replace("https://orcid.org/", "").replace("http://orcid.org/", "").strip("/")
    return val if ORCID_RE.match(val) else None


def _clean_scholar_id(raw: str | None) -> str | None:
    if not raw:
        return None
    val = raw.strip()
    if not val or val.upper() == "NOSCHOLARPAGE":
        return None
    if not re.match(r"^[A-Za-z0-9_-]{6,32}$", val):
        return None
    return val


def parse_institutions_csv(csv_text: str) -> dict[str, str | None]:
    """Parse CSRankings institutions.csv (or legacy country-info.csv) -> {us_institution: homepage_url}."""
    us_institutions: dict[str, str | None] = {}
    reader = csv.DictReader(io.StringIO(csv_text.lstrip("\ufeff")))
    for row in reader:
        if not row:
            continue
        norm_row = {
            (k or "").strip().lower(): (v or "").strip()
            for k, v in row.items()
            if k is not None and isinstance(v, str)
        }
        institution = norm_row.get("institution", "")
        country = norm_row.get("countryabbrv", "").lower()
        if institution and country == "us":
            us_institutions[institution] = _clean_url(norm_row.get("homepage"))
    return us_institutions


def parse_country_info_csv(csv_text: str) -> set[str]:
    return set(parse_institutions_csv(csv_text).keys())


def parse_csrankings_csv(csv_text: str, us_institutions: set[str]) -> list[dict]:
    us_normalized = {normalize_university_name(u) for u in us_institutions}
    results: list[dict] = []
    reader = csv.DictReader(io.StringIO(csv_text.lstrip("\ufeff")))
    for row in reader:
        if not row:
            continue
        norm_row = {
            (k or "").strip().lower(): (v or "").strip()
            for k, v in row.items()
            if k is not None and isinstance(v, str)
        }
        raw_name = norm_row.get("name", "")
        name = strip_dblp_suffix(raw_name)
        affiliation = norm_row.get("affiliation", "")
        if not name or not affiliation:
            continue
        if affiliation not in us_institutions and normalize_university_name(affiliation) not in us_normalized:
            continue
        scholar_id = _clean_scholar_id(norm_row.get("scholarid"))
        homepage_url = _clean_url(norm_row.get("homepage"))
        orcid = _clean_orcid(norm_row.get("orcid"))
        results.append(
            {
                "name": name,
                "affiliation": affiliation,
                "homepage_url": homepage_url,
                "scholar_id": scholar_id,
                "scholar_url": (
                    f"https://scholar.google.com/citations?user={scholar_id}"
                    if scholar_id
                    else None
                ),
                "orcid": orcid,
            }
        )
    return results


async def sync_csrankings(
    db: Database,
    client: httpx.AsyncClient | None = None,
) -> dict:
    owns_client = client is None
    if client is None:
        client = httpx.AsyncClient(
            timeout=30.0,
            follow_redirects=True,
            headers={"User-Agent": USER_AGENT},
        )
    try:
        inst_resp = await client.get(f"{CSRANKINGS_BASE_URL}/institutions.csv")
        if inst_resp.status_code == 404:
            # Fallback for legacy mocks / mirrors that still expose country-info.csv
            inst_resp = await client.get(f"{CSRANKINGS_BASE_URL}/country-info.csv")
        inst_resp.raise_for_status()
        us_inst_homepages = parse_institutions_csv(inst_resp.text)
        us_institutions = set(us_inst_homepages.keys())

        faculty_resp = await client.get(f"{CSRANKINGS_BASE_URL}/csrankings.csv")
        faculty_resp.raise_for_status()
        faculty_rows = parse_csrankings_csv(faculty_resp.text, us_institutions)
    finally:
        if owns_client:
            await client.aclose()

    now = utc_now_iso()
    univ_id_by_norm: dict[str, int] = {}
    synced_univs: set[int] = set()
    faculty_synced = 0

    with db.connect() as conn:
        for row in faculty_rows:
            affiliation = row["affiliation"]
            norm_univ = normalize_university_name(affiliation)
            inst_homepage = us_inst_homepages.get(affiliation)
            if norm_univ not in univ_id_by_norm:
                existing_u = conn.execute(
                    "SELECT id FROM universities WHERE normalized_name = ?",
                    (norm_univ,),
                ).fetchone()
                if existing_u:
                    univ_id = existing_u["id"]
                    conn.execute(
                        """
                        UPDATE universities
                        SET csrankings_name = ?,
                            homepage_url = COALESCE(homepage_url, ?),
                            has_verified_cs_roster = 1
                        WHERE id = ?
                        """,
                        (affiliation, inst_homepage, univ_id),
                    )
                else:
                    cur = conn.execute(
                        """
                        INSERT INTO universities (
                            csrankings_name, name, normalized_name, homepage_url, has_verified_cs_roster
                        ) VALUES (?, ?, ?, ?, 1)
                        """,
                        (affiliation, affiliation, norm_univ, inst_homepage),
                    )
                    univ_id = cur.lastrowid
                univ_id_by_norm[norm_univ] = univ_id
            else:
                univ_id = univ_id_by_norm[norm_univ]
            synced_univs.add(univ_id)

            norm_person = normalize_person_name(row["name"])
            existing_p = conn.execute(
                """
                SELECT * FROM professors
                WHERE university_id = ? AND normalized_name = ?
                """,
                (univ_id, norm_person),
            ).fetchone()

            if existing_p:
                prov = json.loads(existing_p["provenance_json"] or "{}")
                updates: dict[str, object] = {
                    "source_type": "csrankings",
                    "updated_at": now,
                }
                for field in ("homepage_url", "scholar_id", "scholar_url", "orcid"):
                    incoming = row[field]
                    if incoming and prov.get(field, {}).get("source") != "manual":
                        updates[field] = incoming
                        prov[field] = {"source": "csrankings", "url": f"{CSRANKINGS_BASE_URL}/csrankings.csv"}
                updates["provenance_json"] = json.dumps(prov)
                set_clause = ", ".join(f"{k} = ?" for k in updates)
                conn.execute(
                    f"UPDATE professors SET {set_clause} WHERE id = ?",
                    list(updates.values()) + [existing_p["id"]],
                )
            else:
                prov = {}
                for field in ("homepage_url", "scholar_id", "scholar_url", "orcid"):
                    if row[field]:
                        prov[field] = {"source": "csrankings", "url": f"{CSRANKINGS_BASE_URL}/csrankings.csv"}
                conn.execute(
                    """
                    INSERT INTO professors (
                        source_type, university_id, name, normalized_name,
                        department, orcid, scholar_id, scholar_url, homepage_url,
                        provenance_json, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        "csrankings",
                        univ_id,
                        row["name"],
                        norm_person,
                        "Computer Science",
                        row["orcid"],
                        row["scholar_id"],
                        row["scholar_url"],
                        row["homepage_url"],
                        json.dumps(prov),
                        now,
                    ),
                )
            faculty_synced += 1

    db.set_setting("csrankings_last_synced", now)
    return {
        "universities_synced": len(synced_univs),
        "faculty_synced": faculty_synced,
        "synced_at": now,
    }
