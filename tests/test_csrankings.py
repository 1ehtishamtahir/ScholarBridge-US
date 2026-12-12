import json
import httpx
import pytest

from backend.services.csrankings import (
    normalize_university_name,
    parse_country_info_csv,
    parse_csrankings_csv,
    sync_csrankings,
)


def test_parse_handles_optional_orcid_sentinel_and_non_us():
    country_csv = (
        "institution,region,countryabbrv\n"
        "MIT,northamerica,us\n"
        "ETH Zurich,europe,ch\n"
        "UC Berkeley,northamerica,US\n"
    )
    faculty_csv = (
        "name,affiliation,homepage,scholarid\n"
        "Regina Barzilay,MIT,https://people.csail.mit.edu/regina/,abc123XYZ\n"
        "New Prof,MIT,https://mit.edu/~new,NOSCHOLARPAGE\n"
        "Euro Prof,ETH Zurich,https://ethz.ch/~e,xyz999\n"
        "Bad Row Only One Column\n"
        "Pieter Abbeel,UC Berkeley,not-a-valid-url,def456\n"
    )
    us = parse_country_info_csv(country_csv)
    assert "MIT" in us
    assert "UC Berkeley" in us
    assert "ETH Zurich" not in us

    rows = parse_csrankings_csv(faculty_csv, us)
    assert len(rows) == 3
    assert rows[0]["name"] == "Regina Barzilay"
    assert rows[0]["scholar_id"] == "abc123XYZ"
    assert rows[0]["orcid"] is None
    assert rows[1]["scholar_id"] is None
    assert rows[2]["homepage_url"] is None


def test_parse_reads_optional_orcid_column_when_present():
    country_csv = "institution,region,countryabbrv\nStanford University,northamerica,US\n"
    faculty_csv = (
        "name,affiliation,homepage,scholarid,orcid\n"
        "Fei-Fei Li,Stanford University,https://profiles.stanford.edu/fei-fei-li,rDfyQnIAAAAJ,0000-0001-2345-6789\n"
    )
    rows = parse_csrankings_csv(faculty_csv, parse_country_info_csv(country_csv))
    assert len(rows) == 1
    assert rows[0]["orcid"] == "0000-0001-2345-6789"
    assert rows[0]["scholar_id"] == "rDfyQnIAAAAJ"


@pytest.mark.asyncio
async def test_university_alias_normalization_and_sync_preserves_manual_edits(db):
    assert normalize_university_name("MIT") == normalize_university_name(
        "Massachusetts Institute of Technology"
    )
    assert normalize_university_name("UC Berkeley") == normalize_university_name(
        "University of California, Berkeley"
    )
    assert normalize_university_name("CMU") == normalize_university_name(
        "Carnegie Mellon University"
    )

    # Pre-seed Massachusetts Institute of Technology as if loaded from OpenAlex
    with db.connect() as conn:
        conn.execute(
            """
            INSERT INTO universities (openalex_id, name, normalized_name, state, city, homepage_url)
            VALUES ('I63966007', 'Massachusetts Institute of Technology', ?, 'MA', 'Cambridge', 'https://web.mit.edu')
            """,
            (normalize_university_name("Massachusetts Institute of Technology"),),
        )

    country_csv = "institution,region,countryabbrv\nMIT,northamerica,us\n"
    faculty_csv = (
        "name,affiliation,homepage,scholarid\n"
        "Regina Barzilay,MIT,https://people.csail.mit.edu/regina/,abc123XYZ\n"
    )

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("country-info.csv"):
            return httpx.Response(200, text=country_csv)
        if request.url.path.endswith("csrankings.csv"):
            return httpx.Response(200, text=faculty_csv)
        return httpx.Response(404)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        stats = await sync_csrankings(db, client=client)

    assert stats["universities_synced"] == 1
    assert stats["faculty_synced"] == 1

    with db.connect() as conn:
        univs = conn.execute("SELECT * FROM universities").fetchall()
        assert len(univs) == 1  # No duplicate MIT row created
        assert univs[0]["openalex_id"] == "I63966007"
        assert univs[0]["csrankings_name"] == "MIT"
        assert univs[0]["has_verified_cs_roster"] == 1

        prof = conn.execute("SELECT * FROM professors WHERE name = 'Regina Barzilay'").fetchone()
        assert prof is not None
        assert prof["source_type"] == "csrankings"
        assert prof["scholar_id"] == "abc123XYZ"

        # Simulate manual edit to homepage_url and re-sync
        prov = json.loads(prof["provenance_json"])
        prov["homepage_url"] = {"source": "manual", "url": "https://custom.mit.edu"}
        conn.execute(
            "UPDATE professors SET homepage_url = ?, provenance_json = ?, pipeline_status = 'shortlisted' WHERE id = ?",
            ("https://custom.mit.edu", json.dumps(prov), prof["id"]),
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        await sync_csrankings(db, client=client)

    with db.connect() as conn:
        prof_after = conn.execute("SELECT * FROM professors WHERE name = 'Regina Barzilay'").fetchone()
        assert prof_after["homepage_url"] == "https://custom.mit.edu"
        assert prof_after["pipeline_status"] == "shortlisted"


@pytest.mark.asyncio
async def test_sync_fetches_institutions_csv_strips_dblp_suffix_handles_extra_commas_and_inst_aliases(db):
    # Review C1, C2, I2, I7
    assert normalize_university_name("Massachusetts Inst. of Technology") == normalize_university_name(
        "Massachusetts Institute of Technology"
    )
    assert normalize_university_name("California Inst. of Technology") == normalize_university_name(
        "California Institute of Technology"
    )
    assert normalize_university_name("NJIT") == normalize_university_name(
        "New Jersey Institute of Technology"
    )

    inst_csv = (
        "institution,region,countryabbrv,homepage\n"
        "Massachusetts Inst. of Technology,northamerica,us,https://www.csail.mit.edu\n"
        "Bad,Extra,Columns,Here,Oops,Malformed\n"
    )
    faculty_csv = (
        "name,affiliation,homepage,scholarid\n"
        "Aaron Roth 0001,Massachusetts Inst. of Technology,https://mit.edu/~aroth,abc123XYZ\n"
    )
    requested_paths: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requested_paths.append(request.url.path)
        if request.url.path.endswith("institutions.csv"):
            return httpx.Response(200, text=inst_csv)
        if request.url.path.endswith("csrankings.csv"):
            return httpx.Response(200, text=faculty_csv)
        return httpx.Response(404)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        stats = await sync_csrankings(db, client=client)

    assert any(p.endswith("institutions.csv") for p in requested_paths)
    assert stats["universities_synced"] == 1
    assert stats["faculty_synced"] == 1
    with db.connect() as conn:
        u = conn.execute("SELECT * FROM universities").fetchone()
        assert u["homepage_url"] == "https://www.csail.mit.edu"
        p = conn.execute("SELECT * FROM professors").fetchone()
        assert p["name"] == "Aaron Roth"  # trailing 0001 stripped


def test_texas_tech_and_louisiana_tech_aliases_do_not_mangle():
    # Audit #10
    assert normalize_university_name("Texas Tech") == normalize_university_name(
        "Texas Tech University"
    )
    assert normalize_university_name("Louisiana Tech") == normalize_university_name(
        "Louisiana Tech University"
    )


