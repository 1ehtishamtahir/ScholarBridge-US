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
