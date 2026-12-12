from __future__ import annotations

import json
from fastapi import APIRouter, HTTPException, Request

from backend.db import utc_now_iso
from backend.models import BatchEnrichRequest, ProfessorManualUpdate
from backend.services.drafting import build_gmail_compose_url, build_mailto_url
from backend.services.interests import (
    synthesize_interests_deterministic,
    synthesize_interests_with_gemini,
)
from backend.services.openalex import OpenAlexRateLimitError

router = APIRouter(prefix="/api/professors", tags=["professors"])

MANUAL_PROVENANCE_FIELDS = (
    "department",
    "title",
    "orcid",
    "scholar_id",
    "scholar_url",
    "linkedin_url",
    "homepage_url",
    "email",
    "phone_office",
    "interest_summary",
)


def _attach_draft_urls(detail: dict) -> dict:
    email = detail.get("email")
    for draft in detail.get("drafts") or []:
        draft["gmail_url"] = build_gmail_compose_url(email, draft["subject"], draft["body"])
        draft["mailto_url"] = build_mailto_url(email, draft["subject"], draft["body"])
    return detail


@router.post("/batch-enrich")
async def batch_enrich_professors(request: Request, body: BatchEnrichRequest) -> dict:
    services = request.app.state.services
    try:
        results = await services.enrichment.batch_enrich(body.professor_ids)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    for res in results:
        if "professor" in res:
            res["professor"] = _attach_draft_urls(res["professor"])
    return {"results": results, "count": len(results)}


@router.get("/{professor_id}")
async def get_professor_detail(request: Request, professor_id: int) -> dict:
    services = request.app.state.services
    row = services.db.get_professor_row(professor_id)
    if not row:
        raise HTTPException(status_code=404, detail="Professor not found")

    hydration_warning: str | None = None
    # Auto-hydrate OpenAlex papers/topics if none cached yet
    papers = services.db.get_professor_papers(professor_id)
    if not papers:
        try:
            await services.discovery.hydrate_professor_academics(professor_id)
            row = services.db.get_professor_row(professor_id) or row
            papers = services.db.get_professor_papers(professor_id)
            if not row.get("interest_summary") and papers:
                topics = json.loads(row.get("topics_json") or "[]")
                summary = synthesize_interests_deterministic(topics, papers)
                with services.db.connect() as conn:
                    conn.execute(
                        "UPDATE professors SET interest_summary = ? WHERE id = ?",
                        (summary, professor_id),
                    )
        except OpenAlexRateLimitError as exc:
            hydration_warning = exc.message
        except Exception:
            hydration_warning = "Could not load papers from OpenAlex right now. Click 'Enrich Contact Info' to retry."

    detail = services.enrichment.build_professor_detail(professor_id)
    if hydration_warning:
        detail["hydration_warning"] = hydration_warning
    return _attach_draft_urls(detail)


@router.patch("/{professor_id}")
async def update_professor_manual(
    request: Request, professor_id: int, payload: ProfessorManualUpdate
) -> dict:
    services = request.app.state.services
    row = services.db.get_professor_row(professor_id)
    if not row:
        raise HTTPException(status_code=404, detail="Professor not found")

    data = payload.model_dump(exclude_unset=True)
    if not data:
        return _attach_draft_urls(services.enrichment.build_professor_detail(professor_id))

    # Automatically keep scholar_url synced when scholar_id actually changed
    if "scholar_id" in data and "scholar_url" not in data:
        sid = (data["scholar_id"] or "").strip() or None
        existing_sid = (row.get("scholar_id") or "").strip() or None
        if sid != existing_sid:
            data["scholar_url"] = f"https://scholar.google.com/citations?user={sid}" if sid else None

    prov = json.loads(row.get("provenance_json") or "{}")
    changed_data: dict[str, object] = {}
    for field, val in data.items():
        if field in MANUAL_PROVENANCE_FIELDS:
            norm_val = (str(val).strip() or None) if val is not None else None
            existing_val = (str(row.get(field)).strip() or None) if row.get(field) is not None else None
            if norm_val == existing_val:
                continue
            changed_data[field] = norm_val
            if norm_val is not None:
                prov[field] = {"source": "manual", "url": None}
            else:
                prov.pop(field, None)
        else:
            changed_data[field] = val

    if not changed_data:
        return _attach_draft_urls(services.enrichment.build_professor_detail(professor_id))

    changed_data["provenance_json"] = json.dumps(prov)
    changed_data["updated_at"] = utc_now_iso()

    set_clause = ", ".join(f"{k} = ?" for k in changed_data)
    with services.db.connect() as conn:
        conn.execute(
            f"UPDATE professors SET {set_clause} WHERE id = ?",
            list(changed_data.values()) + [professor_id],
        )

    return _attach_draft_urls(services.enrichment.build_professor_detail(professor_id))


@router.post("/{professor_id}/enrich")
async def enrich_single_professor(request: Request, professor_id: int) -> dict:
    services = request.app.state.services
    try:
        res = await services.enrichment.enrich_professor(professor_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    res["professor"] = _attach_draft_urls(res["professor"])
    return res


@router.post("/{professor_id}/summarize-interests")
async def summarize_professor_interests(request: Request, professor_id: int) -> dict:
    services = request.app.state.services
    row = services.db.get_professor_row(professor_id)
    if not row:
        raise HTTPException(status_code=404, detail="Professor not found")

    papers = services.db.get_professor_papers(professor_id)
    topics = json.loads(row.get("topics_json") or "[]")
    gemini_key = services.db.get_setting("gemini_api_key")
    mode = "deterministic"
    if gemini_key:
        try:
            summary = await synthesize_interests_with_gemini(
                row["name"], topics, papers, api_key=gemini_key
            )
            mode = "gemini"
        except Exception as exc:
            raise HTTPException(
                status_code=502,
                detail=f"Gemini request failed ({type(exc).__name__}). Verify your Gemini API key and quota.",
            ) from exc
    else:
        summary = synthesize_interests_deterministic(topics, papers)

    with services.db.connect() as conn:
        conn.execute(
            "UPDATE professors SET interest_summary = ?, updated_at = ? WHERE id = ?",
            (summary, utc_now_iso(), professor_id),
        )
    return {"interest_summary": summary, "mode": mode}
