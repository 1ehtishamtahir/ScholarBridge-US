import httpx
import pytest

from backend.services.drafting import (
    build_gmail_compose_url,
    build_mailto_url,
    generate_gemini_draft,
    generate_template_draft,
)
from backend.services.export import build_eml_bytes, export_pipeline_csv


def test_template_draft_cites_selected_papers_and_student_profile():
    draft = generate_template_draft(
        professor={
            "name": "Fei-Fei Li",
            "university_name": "Stanford University",
            "interest_summary": "Visual intelligence and 3D spatial reasoning.",
        },
        papers=[
            {
                "title": "SpatialVLM: Endowing Vision-Language Models with Spatial Reasoning",
                "year": 2024,
                "venue": "CVPR",
                "abstract": "We train vision-language models on 3D spatial tasks.",
            }
        ],
        student={
            "full_name": "Ehtisham",
            "current_degree": "BS Computer Science",
            "current_institution": "NUST",
            "gpa": "3.85/4.0",
            "target_degree": "MS",
            "target_term": "Fall 2027",
            "skills": "PyTorch, Python, Computer Vision",
            "projects_summary": "Built a real-time 3D object detector.",
            "cv_url": "https://example.com/cv.pdf",
        },
        template_type="funded_phd_ms",
    )
    assert draft["generation_mode"] == "template"
    assert "SpatialVLM" in draft["body"]
    assert "Fall 2027" in draft["body"]
    assert "https://example.com/cv.pdf" in draft["body"]
    assert "Ehtisham" in draft["body"]
    assert "None" not in draft["body"] and "undefined" not in draft["body"]


def test_template_draft_handles_empty_student_profile_and_no_papers():
    for tpl in ("funded_phd_ms", "research_assistantship", "fellowship_supervision", "follow_up"):
        draft = generate_template_draft(
            professor={
                "name": "Jane Doe",
                "university_name": "MIT",
                "interest_summary": "Distributed systems and fault tolerance.",
            },
            papers=[],
            student={},
            template_type=tpl,
        )
        assert "[" in draft["body"]
        assert "None" not in draft["body"]
        assert "undefined" not in draft["body"]
        assert draft["subject"].strip() != ""


def test_gmail_mailto_eml_and_csv_export():
    gmail = build_gmail_compose_url(
        "prof@mit.edu", "MS/PhD Inquiry: AI & Systems?", "Line 1\nLine 2 & more"
    )
    assert "mail.google.com/mail/" in gmail
    assert "prof%40mit.edu" in gmail
    assert "%26" in gmail and "%3F" in gmail

    mailto = build_mailto_url("prof@mit.edu", "AI & Systems?", "Hello\nWorld")
    assert mailto.startswith("mailto:prof@mit.edu?")
    assert "%26" in mailto

    eml = build_eml_bytes("prof@mit.edu", "student@example.com", "Test Subject", "Hello\nWorld")
    assert b"To: prof@mit.edu" in eml
    assert b"From: student@example.com" in eml
    assert b"Subject: Test Subject" in eml
    assert b"Hello" in eml

    csv_text = export_pipeline_csv(
        [
            {
                "name": "Jane Doe",
                "university_name": "MIT",
                "department": "CS",
                "source_type": "csrankings",
                "email": "jdoe@mit.edu",
                "phone_office": "Stata 32-G",
                "orcid": "0000-0001-2345-6789",
                "scholar_id": "abc123",
                "linkedin_url": "https://linkedin.com/in/jdoe",
                "homepage_url": "https://csail.mit.edu/~jdoe",
                "pipeline_status": "shortlisted",
                "follow_up_date": "2026-12-20",
                "interest_summary": "Distributed systems",
                "notes": "Strong fit",
            }
        ]
    )
    assert csv_text.startswith("\ufeff")
    assert "jdoe@mit.edu" in csv_text
    assert "shortlisted" in csv_text


@pytest.mark.asyncio
async def test_gemini_draft_parses_json_response():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {
                                    "text": '{"subject": "Prospective PhD Student — Spatial Reasoning", "body": "Dear Prof. Li,\\n\\nI enjoyed SpatialVLM."}'
                                }
                            ]
                        }
                    }
                ]
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        draft = await generate_gemini_draft(
            professor={"name": "Fei-Fei Li", "university_name": "Stanford"},
            papers=[{"title": "SpatialVLM", "year": 2024}],
            student={"full_name": "Ehtisham", "target_degree": "PhD"},
            template_type="funded_phd_ms",
            tone="professional",
            api_key="fake-key",
            http_client=client,
        )
    assert draft["generation_mode"] == "gemini"
    assert "Spatial Reasoning" in draft["subject"]
    assert "SpatialVLM" in draft["body"]


def test_salutation_strips_dblp_and_generational_suffixes():
    # Review I2
    draft = generate_template_draft(
        professor={"name": "Aaron Roth 0001", "university_name": "UPenn"},
        papers=[],
        student={"full_name": "Ali"},
    )
    assert "Dear Prof. Roth," in draft["body"]
    assert "0001" not in draft["body"]

    draft2 = generate_template_draft(
        professor={"name": "John Smith Jr.", "university_name": "MIT"},
        papers=[],
        student={"full_name": "Ali"},
    )
    assert "Dear Prof. Smith," in draft2["body"]


@pytest.mark.asyncio
async def test_gemini_draft_passes_key_in_header_not_query_param():
    # Review I6
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["query"] = str(request.url.query)
        seen["header"] = request.headers.get("x-goog-api-key")
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {"content": {"parts": [{"text": '{"subject": "S", "body": "B"}'}]}}
                ]
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        await generate_gemini_draft(
            professor={"name": "Jane Doe", "university_name": "MIT"},
            papers=[],
            student={},
            template_type="funded_phd_ms",
            tone="professional",
            api_key="super-secret-gemini-key",
            http_client=client,
        )
    assert "super-secret-gemini-key" not in seen["query"]
    assert seen["header"] == "super-secret-gemini-key"


def test_zero_paper_fallback_grammar_and_eml_newline_sanitization():
    # Audit #5 & #8
    draft = generate_template_draft(
        professor={
            "name": "Jane Doe",
            "university_name": "MIT",
            "interest_summary": "Primary research areas include Machine Learning, Computer Vision.",
        },
        papers=[],
        student={"full_name": "Ali"},
    )
    assert "especially how primary research areas include" not in draft["body"].lower()
    assert "Machine Learning, Computer Vision" in draft["body"]

    eml = build_eml_bytes("prof@mit.edu\r\n", "student@example.com\n", "Line 1\nLine 2", "Body text")
    assert b"To: prof@mit.edu" in eml
    assert b"Subject: Line 1 Line 2" in eml


