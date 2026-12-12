import httpx
import pytest

from backend.services.openalex import (
    OpenAlexClient,
    OpenAlexRateLimitError,
    reconstruct_abstract,
)


def test_reconstruct_abstract_handles_positions_and_none():
    assert (
        reconstruct_abstract(
            {"Neural": [0], "networks": [1], "scale": [2], "well.": [3]}
        )
        == "Neural networks scale well."
    )
    assert reconstruct_abstract(None) == ""
    assert reconstruct_abstract({}) == ""


@pytest.mark.asyncio
async def test_openalex_uses_cache_tracks_budget_and_handles_429(db):
    calls = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        if "rate-limit-trigger" in str(request.url):
            return httpx.Response(
                429,
                headers={
                    "X-RateLimit-Remaining": "0",
                    "X-RateLimit-Reset": "2026-12-12T00:00:00Z",
                },
                json={"error": "Rate limit exceeded"},
            )
        return httpx.Response(
            200,
            headers={
                "X-RateLimit-Limit": "1.01",
                "X-RateLimit-Remaining": "0.95",
                "X-RateLimit-Credits-Used": "0.06",
                "X-RateLimit-Reset": "2026-12-12T00:00:00Z",
            },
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

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http_client:
        oa = OpenAlexClient(db, http_client=http_client)
        first = await oa.search_us_universities(query="MIT")
        second = await oa.search_us_universities(query="MIT")

        assert len(first) == 1
        assert first[0]["openalex_id"] == "I63966007"
        assert first[0]["state"] == "MA"
        assert second == first
        assert calls["count"] == 1  # Second call served strictly from SQLite cache

        budget = oa.get_budget_status()
        assert budget["remaining"] == "0.95"
        assert budget["limit"] == "1.01"

        with pytest.raises(OpenAlexRateLimitError) as exc_info:
            await oa.search_us_universities(query="rate-limit-trigger")
        assert exc_info.value.reset == "2026-12-12T00:00:00Z"


@pytest.mark.asyncio
async def test_openalex_get_author_works_reconstructs_abstracts(db):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "results": [
                    {
                        "id": "https://openalex.org/W1001",
                        "doi": "https://doi.org/10.1234/test.1",
                        "title": "Efficient Transformers",
                        "publication_year": 2025,
                        "cited_by_count": 42,
                        "abstract_inverted_index": {"Fast": [0], "attention.": [1]},
                        "primary_location": {
                            "source": {"display_name": "NeurIPS"},
                            "landing_page_url": "https://arxiv.org/abs/2501.00001",
                        },
                        "topics": [{"display_name": "Machine Learning"}],
                    },
                    {
                        "id": "https://openalex.org/W1002",
                        "doi": None,
                        "title": "No Abstract Paper",
                        "publication_year": 2024,
                        "cited_by_count": 3,
                        "abstract_inverted_index": None,
                        "primary_location": None,
                        "topics": [],
                    },
                ]
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http_client:
        oa = OpenAlexClient(db, http_client=http_client)
        works = await oa.get_author_works("A123456")
        assert len(works) == 2
        assert works[0]["abstract"] == "Fast attention."
        assert works[0]["venue"] == "NeurIPS"
        assert works[1]["abstract"] == ""


@pytest.mark.asyncio
async def test_state_search_uses_geo_region_filter_and_does_not_leak_other_states(db):
    # Review I4
    seen_urls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_urls.append(str(request.url))
        return httpx.Response(
            200,
            json={
                "results": [
                    {
                        "id": "https://openalex.org/I99",
                        "display_name": "Texas Tech University",
                        "geo": {"city": "Lubbock", "region": "Texas"},
                        "works_count": 50000,
                    }
                ]
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http_client:
        oa = OpenAlexClient(db, http_client=http_client)
        res = await oa.search_us_universities(query="", state="MA")
    assert any("geo.region%3AMassachusetts" in u or "geo.region:Massachusetts" in u for u in seen_urls)
    assert res == []  # Out-of-state Texas result must NOT leak when state="MA"


@pytest.mark.asyncio
async def test_multi_word_state_is_quoted_and_key_sent_in_bearer_header(db):
    # Audit #1 & #2
    db.set_setting("openalex_api_key", "oa-secret-bearer-key")
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["auth"] = request.headers.get("authorization")
        return httpx.Response(200, json={"results": []})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http_client:
        oa = OpenAlexClient(db, http_client=http_client)
        await oa.search_us_universities(query="", state="NY")

    assert 'geo.region%3A%22New+York%22' in seen["url"] or 'geo.region:"New York"' in seen["url"]
    assert "oa-secret-bearer-key" not in seen["url"]
    assert seen["auth"] == "Bearer oa-secret-bearer-key"


