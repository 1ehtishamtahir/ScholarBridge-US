import httpx
import pytest

from backend.services.csrankings import normalize_university_name, sync_csrankings
from backend.services.discovery import DiscoveryService
from backend.services.openalex import OpenAlexClient


def _make_openalex_mock_works(inst_id="I63966007", inst_name="Massachusetts Institute of Technology"):
    return {
        "results": [
            {
                "id": "https://openalex.org/W1",
                "title": "Robust Vision Systems",
                "publication_year": 2025,
                "cited_by_count": 30,
                "abstract_inverted_index": {"Vision": [0], "transformers.": [1]},
                "primary_location": {"source": {"display_name": "CVPR"}},
                "topics": [{"display_name": "Computer Vision"}],
                "authorships": [
                    {
                        "author_position": "first",
                        "author": {"id": "https://openalex.org/A_STUDENT", "display_name": "Alex Student", "orcid": None},
                        "institutions": [{"id": f"https://openalex.org/{inst_id}", "display_name": inst_name, "country_code": "US"}],
                    },
                    {
                        "author_position": "last",
                        "author": {"id": "https://openalex.org/A_PROF", "display_name": "Prof Senior", "orcid": "https://orcid.org/0000-0002-1111-2222"},
                        "institutions": [{"id": f"https://openalex.org/{inst_id}", "display_name": inst_name, "country_code": "US"}],
                    },
                ],
            }
        ]
    }


@pytest.mark.asyncio
async def test_university_discovery_prioritizes_verified_cs_faculty_and_links_alias(db):
    country_csv = "institution,region,countryabbrv\nMIT,northamerica,us\n"
    faculty_csv = (
        "name,affiliation,homepage,scholarid\n"
        "Regina Barzilay,MIT,https://people.csail.mit.edu/regina/,abc123XYZ\n"
    )

    def csr_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith(("institutions.csv", "country-info.csv")):
            return httpx.Response(200, text=country_csv)
        return httpx.Response(200, text=faculty_csv)

    async with httpx.AsyncClient(transport=httpx.MockTransport(csr_handler)) as csr_client:
        await sync_csrankings(db, client=csr_client)

    def oa_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/institutions"):
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": "https://openalex.org/I63966007",
                            "ror": "https://ror.org/042nb2s44",
                            "display_name": "Massachusetts Institute of Technology",
                            "homepage_url": "https://web.mit.edu",
                            "works_count": 300000,
                            "geo": {"city": "Cambridge", "region": "Massachusetts"},
                        }
                    ]
                },
            )
        return httpx.Response(200, json=_make_openalex_mock_works())

    async with httpx.AsyncClient(transport=httpx.MockTransport(oa_handler)) as oa_http:
        discovery = DiscoveryService(db, OpenAlexClient(db, http_client=oa_http))
        univs = await discovery.search_universities(query="Massachusetts Institute of Technology")
        assert len(univs) == 1
        assert univs[0]["has_verified_cs_roster"] is True
        assert univs[0]["openalex_id"] == "I63966007"

        res = await discovery.discover_by_university(univs[0]["id"], source_mode="hybrid")
        names = [p["name"] for p in res["professors"]]
        assert names[0] == "Regina Barzilay"
        assert res["professors"][0]["source_type"] == "csrankings"
        assert "Prof Senior" in names
        assert "Alex Student" not in names  # Filtered out by default likely_faculty_only=True


@pytest.mark.asyncio
async def test_openalex_likely_faculty_toggle_and_topic_discovery(db):
    def oa_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/works"):
            return httpx.Response(200, json=_make_openalex_mock_works("I97018004", "Stanford University"))
        if request.url.path.endswith("/institutions"):
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": "https://openalex.org/I97018004",
                            "display_name": "Stanford University",
                            "homepage_url": "https://www.stanford.edu",
                            "works_count": 400000,
                            "geo": {"city": "Stanford", "region": "California"},
                        }
                    ]
                },
            )
        return httpx.Response(200, json={"results": []})

    async with httpx.AsyncClient(transport=httpx.MockTransport(oa_handler)) as oa_http:
        discovery = DiscoveryService(db, OpenAlexClient(db, http_client=oa_http))
        filtered = await discovery.discover_by_topic(topic="computer vision", likely_faculty_only=True)
        assert [p["name"] for p in filtered["professors"]] == ["Prof Senior"]

        unfiltered = await discovery.discover_by_topic(topic="computer vision", likely_faculty_only=False)
        names = {p["name"] for p in unfiltered["professors"]}
        assert {"Prof Senior", "Alex Student"} <= names


@pytest.mark.asyncio
async def test_topic_discovery_with_state_filters_to_state_institutions(db):
    # Review I4
    seen_work_urls: list[str] = []

    def oa_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/institutions"):
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": "https://openalex.org/I63966007",
                            "display_name": "Massachusetts Institute of Technology",
                            "homepage_url": "https://web.mit.edu",
                            "works_count": 300000,
                            "geo": {"city": "Cambridge", "region": "Massachusetts"},
                        }
                    ]
                },
            )
        seen_work_urls.append(str(request.url))
        return httpx.Response(
            200,
            json={
                "results": [
                    {
                        "id": "https://openalex.org/W_CA",
                        "title": "Out of State Work",
                        "publication_year": 2025,
                        "cited_by_count": 10,
                        "topics": [{"display_name": "Vision"}],
                        "authorships": [
                            {
                                "author_position": "last",
                                "author": {"id": "https://openalex.org/A_CA", "display_name": "Cal Prof"},
                                "institutions": [{"id": "https://openalex.org/I97018004", "display_name": "Stanford University", "country_code": "US"}],
                            }
                        ],
                    },
                    {
                        "id": "https://openalex.org/W_MA",
                        "title": "In State Work",
                        "publication_year": 2025,
                        "cited_by_count": 10,
                        "topics": [{"display_name": "Vision"}],
                        "authorships": [
                            {
                                "author_position": "last",
                                "author": {"id": "https://openalex.org/A_MA", "display_name": "MIT Prof"},
                                "institutions": [{"id": "https://openalex.org/I63966007", "display_name": "Massachusetts Institute of Technology", "country_code": "US"}],
                            }
                        ],
                    },
                ]
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(oa_handler)) as oa_http:
        discovery = DiscoveryService(db, OpenAlexClient(db, http_client=oa_http))
        res = await discovery.discover_by_topic(topic="vision", state="MA", likely_faculty_only=True)
    assert any("I63966007" in u for u in seen_work_urls)
    assert [p["name"] for p in res["professors"]] == ["MIT Prof"]

