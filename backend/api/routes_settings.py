from __future__ import annotations

import httpx
from fastapi import APIRouter, HTTPException, Request

from backend.config import GEMINI_API_URL, USER_AGENT
from backend.models import SettingsOut, SettingsUpdate, StudentProfile

router = APIRouter(prefix="/api", tags=["settings"])


def _mask_key(key: str | None) -> str | None:
    if not key:
        return None
    if len(key) <= 8:
        return "****"
    return f"{key[:4]}...{key[-4:]}"


def _build_settings_out(services) -> SettingsOut:
    oa_key = services.db.get_setting("openalex_api_key")
    gem_key = services.db.get_setting("gemini_api_key")
    roster = services.db.get_roster_stats()
    return SettingsOut(
        has_openalex_key=bool(oa_key),
        openalex_key_preview=_mask_key(oa_key),
        has_gemini_key=bool(gem_key),
        gemini_key_preview=_mask_key(gem_key),
        openalex_budget=services.openalex.get_budget_status(),
        csrankings_universities_count=roster["csrankings_universities_count"],
        csrankings_faculty_count=roster["csrankings_faculty_count"],
        csrankings_last_synced=roster["csrankings_last_synced"],
        cache_stats=services.db.cache_stats(),
    )


@router.get("/profile", response_model=StudentProfile)
async def get_profile(request: Request) -> StudentProfile:
    data = request.app.state.services.db.get_student_profile()
    return StudentProfile(**data)


@router.put("/profile", response_model=StudentProfile)
async def update_profile(request: Request, payload: StudentProfile) -> StudentProfile:
    saved = request.app.state.services.db.save_student_profile(
        payload.model_dump(exclude={"updated_at"})
    )
    return StudentProfile(**saved)


@router.get("/settings", response_model=SettingsOut)
async def get_settings(request: Request) -> SettingsOut:
    return _build_settings_out(request.app.state.services)


@router.put("/settings", response_model=SettingsOut)
async def update_settings(request: Request, payload: SettingsUpdate) -> SettingsOut:
    services = request.app.state.services
    data = payload.model_dump(exclude_unset=True)
    if "openalex_api_key" in data:
        services.db.set_setting("openalex_api_key", (data["openalex_api_key"] or "").strip() or None)
    if "gemini_api_key" in data:
        services.db.set_setting("gemini_api_key", (data["gemini_api_key"] or "").strip() or None)
    return _build_settings_out(services)


@router.post("/settings/test-gemini")
async def test_gemini_key(request: Request) -> dict:
    key = request.app.state.services.db.get_setting("gemini_api_key")
    if not key:
        raise HTTPException(status_code=400, detail="No Gemini API key saved yet.")
    try:
        async with httpx.AsyncClient(timeout=15.0, headers={"User-Agent": USER_AGENT}) as client:
            resp = await client.post(
                GEMINI_API_URL,
                headers={"x-goog-api-key": key},
                json={
                    "contents": [{"parts": [{"text": "Reply with OK."}]}],
                    "generationConfig": {"maxOutputTokens": 10},
                },
            )
            resp.raise_for_status()
    except Exception as exc:
        raise HTTPException(
            status_code=502,
            detail=f"Gemini key test failed ({type(exc).__name__}). Please verify your key.",
        ) from exc
    return {"ok": True, "message": "Free Gemini API key is working."}


@router.delete("/cache")
async def clear_cache(request: Request, all_entries: bool = False) -> dict:
    db = request.app.state.services.db
    removed = db.clear_all_cache() if all_entries else db.clear_expired_cache()
    return {"removed": removed, "cache_stats": db.cache_stats()}
