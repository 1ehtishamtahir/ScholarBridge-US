from pathlib import Path
import pytest
from fastapi.testclient import TestClient

from backend.api.app import create_app
from backend.db import Database
from backend.services.csrankings import normalize_person_name, normalize_university_name


@pytest.fixture
def api_client(tmp_path: Path):
    db_path = tmp_path / "api_test.db"
    app = create_app(db_path=db_path, static_dir=None)
    db = Database(db_path)
    with db.connect() as conn:
        u_id = conn.execute(
            """
            INSERT INTO universities (openalex_id, name, normalized_name, state, city, homepage_url, has_verified_cs_roster)
            VALUES ('I63966007', 'Massachusetts Institute of Technology', ?, 'MA', 'Cambridge', 'https://web.mit.edu', 1)
            """,
            (normalize_university_name("MIT"),),
        ).lastrowid
        p_id = conn.execute(
            """
            INSERT INTO professors (
                source_type, openalex_id, university_id, name, normalized_name,
                department, orcid, scholar_id, scholar_url, homepage_url, interest_summary
            ) VALUES ('csrankings', 'A999', ?, 'Regina Barzilay', ?, 'Computer Science',
                      '0000-0001-0000-0001', 'abc123XYZ', 'https://scholar.google.com/citations?user=abc123XYZ',
                      'https://people.csail.mit.edu/regina/', 'Natural language processing and AI for healthcare.')
            """,
            (u_id, normalize_person_name("Regina Barzilay")),
        ).lastrowid
        conn.execute(
            """
            INSERT INTO papers (professor_id, openalex_work_id, title, year, venue, cited_by_count, abstract)
            VALUES (?, 'W900', 'Molecular Property Prediction with GNNs', 2025, 'NeurIPS', 120, 'Graph neural networks for drug discovery.')
            """,
            (p_id,),
        )
    with TestClient(app) as client:
        yield client, p_id


def test_health_profile_and_settings_endpoints(api_client):
    client, _ = api_client
    assert client.get("/api/health").status_code == 200
    assert client.get("/api/states").status_code == 200

    put_prof = client.put(
        "/api/profile",
        json={"full_name": "Ehtisham", "target_degree": "MS", "target_term": "Fall 2027"},
    )
    assert put_prof.status_code == 200
    assert put_prof.json()["full_name"] == "Ehtisham"
    assert client.get("/api/profile").json()["target_term"] == "Fall 2027"

    put_set = client.put("/api/settings", json={"openalex_api_key": "oa-secret-123456"})
    assert put_set.status_code == 200
    assert put_set.json()["has_openalex_key"] is True
    assert "oa-secret-123456" not in (put_set.json()["openalex_key_preview"] or "")


def test_manual_professor_patch_draft_generation_and_exports(api_client):
    client, p_id = api_client

    detail = client.get(f"/api/professors/{p_id}")
    assert detail.status_code == 200
    body = detail.json()
    assert len(body["papers"]) == 1
    assert "google_scholar" in body["fallback_links"]

    patch = client.patch(
        f"/api/professors/{p_id}",
        json={"email": "regina@csail.mit.edu", "pipeline_status": "shortlisted", "notes": "Top choice"},
    )
    assert patch.status_code == 200
    assert patch.json()["email"] == "regina@csail.mit.edu"
    assert patch.json()["provenance"]["email"]["source"] == "manual"
    assert patch.json()["pipeline_status"] == "shortlisted"

    paper_id = body["papers"][0]["id"]
    draft = client.post(
        f"/api/professors/{p_id}/drafts/generate",
        json={"template_type": "funded_phd_ms", "tone": "professional", "paper_ids": [paper_id]},
    )
    assert draft.status_code == 200
    djson = draft.json()
    assert "Molecular Property Prediction" in djson["body"]
    assert "mail.google.com" in djson["gmail_url"]
    assert djson["mailto_url"].startswith("mailto:regina@csail.mit.edu")

    updated = client.put(
        f"/api/drafts/{djson['id']}",
        json={"subject": "Edited Subject", "body": "Edited Body"},
    )
    assert updated.status_code == 200
    assert updated.json()["subject"] == "Edited Subject"

    eml = client.get(f"/api/drafts/{djson['id']}/eml")
    assert eml.status_code == 200
    assert b"Edited Subject" in eml.content

    pipeline = client.get("/api/pipeline?status=drafted")
    assert pipeline.status_code == 200
    assert len(pipeline.json()["professors"]) == 1

    csv_resp = client.get("/api/export/csv")
    assert csv_resp.status_code == 200
    assert "regina@csail.mit.edu" in csv_resp.text


def test_invalid_pipeline_status_and_batch_limit(api_client):
    client, p_id = api_client
    assert (
        client.patch(f"/api/professors/{p_id}", json={"pipeline_status": "bogus"}).status_code
        == 422
    )
    assert (
        client.post("/api/professors/batch-enrich", json={"professor_ids": list(range(25))}).status_code
        == 400
    )


def test_patch_unchanged_fields_preserves_provenance_and_empty_paper_ids_respected(api_client, tmp_path):
    # Review I3, I5, and SPA /api 404 (Minor #5 upgraded)
    client, p_id = api_client
    # Seed csrankings provenance on scholar_id & homepage_url
    resp = client.patch(
        f"/api/professors/{p_id}",
        json={
            "scholar_id": "abc123XYZ",  # unchanged from seeded row
            "homepage_url": "https://people.csail.mit.edu/regina/",  # unchanged
            "notes": "Updated note only",
        },
    )
    assert resp.status_code == 200
    assert "scholar_id" not in resp.json()["provenance"]  # Not marked manual since unchanged
    assert "homepage_url" not in resp.json()["provenance"]

    # Passing explicit paper_ids=[] must generate a topic-fallback draft citing 0 papers
    draft = client.post(
        f"/api/professors/{p_id}/drafts/generate",
        json={"template_type": "funded_phd_ms", "paper_ids": []},
    )
    assert draft.status_code == 200
    assert draft.json()["paper_ids"] == []
    assert "Molecular Property Prediction" not in draft.json()["body"]

    # SPA catch-all must return 404 JSON for unknown /api/* paths even when static_dir exists
    static_dir = tmp_path / "dist"
    static_dir.mkdir()
    (static_dir / "index.html").write_text("<html>App</html>")
    app_with_static = create_app(db_path=tmp_path / "spa.db", static_dir=static_dir)
    with TestClient(app_with_static) as spa_client:
        missing_api = spa_client.get("/api/does-not-exist")
        assert missing_api.status_code == 404
        assert missing_api.headers["content-type"].startswith("application/json")


def test_url_scheme_validation_cache_delete_and_hydration_warning(api_client):
    # Audit #3, #9, #12
    client, p_id = api_client
    bad_patch = client.patch(
        f"/api/professors/{p_id}",
        json={"homepage_url": "javascript:alert(1)"},
    )
    assert bad_patch.status_code == 422

    bad_li = client.patch(
        f"/api/professors/{p_id}",
        json={"linkedin_url": "data:text/html,<script>alert(1)</script>"},
    )
    assert bad_li.status_code == 422

    clear_resp = client.delete("/api/cache?all_entries=true")
    assert clear_resp.status_code == 200
    assert "removed" in clear_resp.json()

    no_key_test = client.post("/api/settings/test-gemini")
    assert no_key_test.status_code == 400


def test_universities_endpoint_returns_more_than_35_local_schools(api_client):
    client, _ = api_client
    db = client.app.state.services.db
    with db.connect() as conn:
        for i in range(60):
            conn.execute(
                """
                INSERT INTO universities (name, normalized_name, state, has_verified_cs_roster)
                VALUES (?, ?, 'CA', 1)
                """,
                (f"US Test University {i}", f"us test university {i}"),
            )
    resp = client.get("/api/universities")
    assert resp.status_code == 200
    assert len(resp.json()["universities"]) >= 61



