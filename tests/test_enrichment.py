import json
import httpx
import pytest

from backend.services.csrankings import normalize_person_name, normalize_university_name
from backend.services.discovery import DiscoveryService
from backend.services.enrichment import (
    EnrichmentService,
    build_fallback_search_links,
    extract_contacts_from_html,
)
from backend.services.interests import synthesize_interests_deterministic
from backend.services.openalex import OpenAlexClient


def test_extract_contacts_deobfuscates_email_and_filters_noise():
    html = """
    <html><body>
      <img src="icon@2x.png">
      <p>Contact: jdoe [at] cs [dot] stanford [dot] edu | Office: Gates 412 | Phone: (650) 555-0199</p>
      <a href="mailto:webmaster@stanford.edu">Webmaster</a>
      <a href="https://scholar.google.com/citations?user=AbCd1234EF&hl=en">Google Scholar</a>
      <a href="https://www.linkedin.com/in/jane-doe-prof/">LinkedIn</a>
    </body></html>
    """
    result = extract_contacts_from_html(html, "https://cs.stanford.edu/~jdoe")
    assert result["emails"] == ["jdoe@cs.stanford.edu"]
    assert result["scholar_id"] == "AbCd1234EF"
    assert result["scholar_url"] == "https://scholar.google.com/citations?user=AbCd1234EF"
    assert result["linkedin_url"] == "https://www.linkedin.com/in/jane-doe-prof"
    assert "Gates 412" in (result["phone_office"] or "")


def test_fallback_links_always_generated():
    links = build_fallback_search_links("Jane Doe", "Stanford University", "stanford.edu")
    assert "scholar.google.com" in links["google_scholar"]
    assert "linkedin.com" in links["linkedin"]
    assert "stanford.edu" in links["university_directory"]


def test_synthesize_interests_deterministic_uses_topics_and_recent_papers():
    summary = synthesize_interests_deterministic(
        [{"name": "Computer Vision", "count": 6}, {"name": "Medical Imaging", "count": 4}],
        [
            {
                "title": "3D Tumor Segmentation with Transformers",
                "year": 2025,
                "venue": "MICCAI",
                "abstract": "We study volumetric MRI segmentation.",
            }
        ],
    )
    assert "Computer Vision" in summary
    assert "Medical Imaging" in summary
    assert "2025" in summary or "Segmentation" in summary


@pytest.mark.asyncio
async def test_enrichment_preserves_manual_edits_and_survives_non_html_or_timeout(db):
    with db.connect() as conn:
        u_id = conn.execute(
            """
            INSERT INTO universities (openalex_id, name, normalized_name, homepage_url)
            VALUES ('I97018004', 'Stanford University', ?, 'https://www.stanford.edu')
            """,
            (normalize_university_name("Stanford University"),),
        ).lastrowid
        manual_prov = json.dumps({"email": {"source": "manual", "url": None}})
        p_id = conn.execute(
            """
            INSERT INTO professors (
                source_type, openalex_id, university_id, name, normalized_name,
                orcid, homepage_url, email, provenance_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "csrankings",
                "A123",
                u_id,
                "Jane Doe",
                normalize_person_name("Jane Doe"),
                "0000-0001-2345-6789",
                "https://cs.stanford.edu/~jdoe",
                "manual-override@stanford.edu",
                manual_prov,
            ),
        ).lastrowid

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "api.openalex.org/works" in url:
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": "https://openalex.org/W55",
                            "doi": "https://doi.org/10.1000/xyz",
                            "title": "Trustworthy AI",
                            "publication_year": 2025,
                            "cited_by_count": 15,
                            "abstract_inverted_index": None,
                            "primary_location": {"source": {"display_name": "ICML"}},
                            "topics": [{"display_name": "AI Safety"}],
                        }
                    ]
                },
            )
        if "api.semanticscholar.org" in url:
            return httpx.Response(
                200,
                json={"abstract": "Fallback abstract from Semantic Scholar."},
            )
        if "pub.orcid.org" in url:
            return httpx.Response(
                200,
                json={
                    "person": {
                        "emails": {"email": [{"email": "orcid-email@stanford.edu"}]},
                        "researcher-urls": {
                            "researcher-url": [
                                {"url": {"value": "https://www.linkedin.com/in/jane-doe-ai/"}}
                            ]
                        },
                    },
                    "activities-summary": {
                        "employments": {
                            "affiliation-group": [
                                {
                                    "summaries": [
                                        {
                                            "employment-summary": {
                                                "department-name": "Department of Computer Science",
                                                "role-title": "Associate Professor",
                                            }
                                        }
                                    ]
                                }
                            ]
                        }
                    },
                },
            )
        if "cs.stanford.edu" in url:
            # Simulate PDF instead of HTML to confirm graceful warning
            return httpx.Response(200, content=b"%PDF-1.4", headers={"content-type": "application/pdf"})
        return httpx.Response(404)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http_client:
        oa = OpenAlexClient(db, http_client=http_client)
        discovery = DiscoveryService(db, oa)
        enricher = EnrichmentService(db, discovery, http_client=http_client)
        result = await enricher.enrich_professor(p_id)

    prof = result["professor"]
    # Manual email MUST NOT be overwritten by ORCID email
    assert prof["email"] == "manual-override@stanford.edu"
    assert prof["provenance"]["email"]["source"] == "manual"
    # ORCID fields were enriched cleanly
    assert prof["linkedin_url"] == "https://www.linkedin.com/in/jane-doe-ai"
    assert prof["department"] == "Department of Computer Science"
    assert prof["title"] == "Associate Professor"
    # Semantic Scholar filled the missing abstract
    assert prof["papers"][0]["abstract"] == "Fallback abstract from Semantic Scholar."
    assert "AI Safety" in (prof["interest_summary"] or "")
    # Non-HTML homepage produced a warning step, not an exception
    assert any(s["step"] == "faculty_page" and s["status"] == "warning" for s in result["steps"])


@pytest.mark.asyncio
async def test_batch_enrich_rejects_over_20_professors(db):
    oa = OpenAlexClient(db)
    enricher = EnrichmentService(db, DiscoveryService(db, oa))
    with pytest.raises(ValueError, match="20"):
        await enricher.batch_enrich(list(range(1, 22)))


def test_prose_with_at_does_not_fabricate_emails_and_domain_normalizes_edu_subdomains():
    # Review I1 & I8
    from backend.services.enrichment import extract_domain

    html = """
    <html><body>
      <p>Visit our lab at cs.stanford.edu and datasets available at mit.edu.</p>
      <p>Email me: realprof [at] cs [dot] stanford [dot] edu</p>
    </body></html>
    """
    res = extract_contacts_from_html(html, "https://cs.stanford.edu/~realprof")
    assert res["emails"] == ["realprof@cs.stanford.edu"]
    assert extract_domain("https://web.mit.edu/about") == "mit.edu"
    assert extract_domain("https://www.eecs.berkeley.edu/") == "berkeley.edu"


@pytest.mark.asyncio
async def test_ssrf_blocks_localhost_orcid_protects_csrankings_and_ddg_and_gemini_work(db):
    # Audit #4, #6, #12
    from backend.services.enrichment import is_safe_public_url
    from backend.services.interests import synthesize_interests_with_gemini

    assert is_safe_public_url("http://127.0.0.1:8000/api/settings") is False
    assert is_safe_public_url("http://localhost/admin") is False
    assert is_safe_public_url("http://169.254.169.254/latest/meta-data") is False
    assert is_safe_public_url("http://192.168.1.1/") is False
    assert is_safe_public_url("javascript:alert(1)") is False

    # Seed verified CSRankings professor with real .edu homepage; ORCID has Twitter first
    with db.connect() as conn:
        u_id = conn.execute(
            "INSERT INTO universities (openalex_id, name, normalized_name, homepage_url) VALUES ('I1', 'MIT', 'massachusetts institute of technology', 'https://web.mit.edu')"
        ).lastrowid
        csr_prov = json.dumps({"homepage_url": {"source": "csrankings", "url": "https://csrankings.org"}})
        p_id = conn.execute(
            """
            INSERT INTO professors (source_type, openalex_id, university_id, name, normalized_name, homepage_url, provenance_json)
            VALUES ('csrankings', 'A77', ?, 'Sam Prof', 'sam prof', 'https://people.csail.mit.edu/sam/', ?)
            """,
            (u_id, csr_prov),
        ).lastrowid

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "api.openalex.org/works" in url:
            return httpx.Response(200, json={"results": []})
        if "pub.orcid.org/v3.0/expanded-search" in url:
            return httpx.Response(200, json={"expanded-result": [{"orcid-id": "0000-0002-9999-8888"}]})
        if "pub.orcid.org/v3.0/0000-0002-9999-8888" in url:
            return httpx.Response(
                200,
                json={
                    "person": {
                        "researcher-urls": {
                            "researcher-url": [
                                {"url": {"value": "https://twitter.com/samprof"}},
                                {"url": {"value": "https://github.com/samprof"}},
                            ]
                        }
                    }
                },
            )
        if "people.csail.mit.edu" in url:
            return httpx.Response(200, text="<html><body>sam@csail.mit.edu</body></html>", headers={"content-type": "text/html"})
        if "html.duckduckgo.com" in url:
            return httpx.Response(
                200,
                text='<a class="result__a" href="https://duckduckgo.com/l/?uddg=https%3A%2F%2Fcs.mit.edu%2F~other">Other</a>',
                headers={"content-type": "text/html"},
            )
        if "generativelanguage.googleapis.com" in url:
            return httpx.Response(
                200,
                json={"candidates": [{"content": {"parts": [{"text": "Focuses on distributed systems."}]}}]},
            )
        return httpx.Response(404)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http_client:
        oa = OpenAlexClient(db, http_client=http_client)
        discovery = DiscoveryService(db, oa)
        enricher = EnrichmentService(db, discovery, http_client=http_client)
        res = await enricher.enrich_professor(p_id)
        ddg_urls = await enricher._discover_homepage_via_ddg(http_client, "Other", "MIT", "mit.edu")
        gem_summary = await synthesize_interests_with_gemini(
            "Sam Prof", [{"name": "Systems", "count": 3}], [], api_key="fake-key", http_client=http_client
        )

    # CSRankings .edu homepage must NOT be overwritten by ORCID twitter/github URL
    assert res["professor"]["homepage_url"] == "https://people.csail.mit.edu/sam/"
    assert res["professor"]["orcid"] == "0000-0002-9999-8888"
    assert res["professor"]["email"] == "sam@csail.mit.edu"
    assert ddg_urls == ["https://cs.mit.edu/~other"]
    assert gem_summary == "Focuses on distributed systems."


