from __future__ import annotations

from typing import Literal
from fastapi import APIRouter, HTTPException, Query, Request

from backend.config import US_STATES
from backend.services.csrankings import sync_csrankings

router = APIRouter(prefix="/api", tags=["discover"])


@router.get("/states")
async def list_states() -> dict:
    return {
        "states": [
            {"code": code, "name": name}
            for code, name in sorted(US_STATES.items(), key=lambda x: x[1])
        ]
    }


@router.get("/universities")
async def search_universities(
    request: Request,
    q: str = Query(default=""),
    state: str | None = Query(default=None),
    limit: int = Query(default=500, ge=1, le=5000),
    page: int = Query(default=1, ge=1, le=50),
    fetch_more: bool = Query(default=False),
) -> dict:
    services = request.app.state.services
    items = await services.discovery.search_universities(
        query=q, state=state or None, limit=limit, page=page, fetch_more=fetch_more
    )
    return {"universities": items}


@router.get("/discover/university/{university_id}")
async def discover_by_university(
    request: Request,
    university_id: int,
    source_mode: Literal["hybrid", "verified_only", "openalex_only"] = Query(default="hybrid"),
    keyword: str = Query(default=""),
    likely_faculty_only: bool = Query(default=True),
    limit: int = Query(default=40, ge=1, le=100),
) -> dict:
    services = request.app.state.services
    try:
        return await services.discovery.discover_by_university(
            university_id=university_id,
            source_mode=source_mode,
            keyword=keyword,
            likely_faculty_only=likely_faculty_only,
            limit=limit,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/discover/topic")
async def discover_by_topic(
    request: Request,
    topic: str = Query(..., min_length=1),
    state: str | None = Query(default=None),
    university_id: int | None = Query(default=None),
    verified_only: bool = Query(default=False),
    likely_faculty_only: bool = Query(default=True),
    limit: int = Query(default=40, ge=1, le=100),
) -> dict:
    services = request.app.state.services
    return await services.discovery.discover_by_topic(
        topic=topic,
        state=state or None,
        university_id=university_id,
        verified_only=verified_only,
        likely_faculty_only=likely_faculty_only,
        limit=limit,
    )


@router.post("/sync/csrankings")
async def trigger_csrankings_sync(request: Request) -> dict:
    services = request.app.state.services
    try:
        return await sync_csrankings(services.db)
    except Exception as exc:
        raise HTTPException(
            status_code=502,
            detail=f"Failed to sync CSRankings roster from GitHub: {exc}",
        ) from exc
