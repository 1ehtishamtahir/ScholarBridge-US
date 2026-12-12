from __future__ import annotations

import json
import re
from typing import Any
from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import Response

from backend.config import PIPELINE_STATUSES
from backend.db import utc_now_iso
from backend.models import DraftRequest, DraftUpdateRequest
from backend.services.discovery import format_professor_summary
from backend.services.drafting import (
    build_gmail_compose_url,
    build_mailto_url,
    generate_gemini_draft,
    generate_template_draft,
)
from backend.services.export import build_eml_bytes, export_pipeline_csv

router = APIRouter(prefix="/api", tags=["outreach"])


def _query_pipeline_rows(
    db,
    status: str | None = None,
    q: str = "",
    university_id: int | None = None,
) -> list[dict[str, Any]]:
    sql = """
        SELECT p.*, u.name AS university_name, u.state AS university_state
        FROM professors p
        LEFT JOIN universities u ON u.id = p.university_id
        WHERE 1=1
    """
    params: list[Any] = []
    if status and status != "all":
        if status not in PIPELINE_STATUSES:
            raise HTTPException(status_code=422, detail=f"Invalid status: {status}")
        sql += " AND p.pipeline_status = ?"
        params.append(status)
    else:
        # Default pipeline view shows tracked professors (non-'new') unless explicitly filtered to 'new'
        sql += " AND p.pipeline_status != 'new'"
    if university_id is not None:
        sql += " AND p.university_id = ?"
        params.append(university_id)
    if q.strip():
        like = f"%{q.strip().lower()}%"
        sql += " AND (LOWER(p.name) LIKE ? OR LOWER(COALESCE(u.name, '')) LIKE ? OR LOWER(COALESCE(p.email, '')) LIKE ? OR LOWER(COALESCE(p.notes, '')) LIKE ?)"
        params.extend([like, like, like, like])

    sql += " ORDER BY COALESCE(p.updated_at, '') DESC, p.id DESC"
    with db.connect() as conn:
        return [dict(r) for r in conn.execute(sql, params).fetchall()]


@router.get("/pipeline")
async def list_pipeline(
    request: Request,
    status: str | None = Query(default=None),
    q: str = Query(default=""),
    university_id: int | None = Query(default=None),
) -> dict:
    services = request.app.state.services
    rows = _query_pipeline_rows(services.db, status=status, q=q, university_id=university_id)
    with services.db.connect() as conn:
        counts_rows = conn.execute(
            "SELECT pipeline_status, COUNT(*) AS c FROM professors GROUP BY pipeline_status"
        ).fetchall()
    counts = {s: 0 for s in PIPELINE_STATUSES}
    for r in counts_rows:
        if r["pipeline_status"] in counts:
            counts[r["pipeline_status"]] = int(r["c"])
    return {
        "professors": [format_professor_summary(r) for r in rows],
        "counts": counts,
    }


@router.post("/professors/{professor_id}/drafts/generate")
async def generate_draft(
    request: Request, professor_id: int, payload: DraftRequest
) -> dict:
    services = request.app.state.services
    row = services.db.get_professor_row(professor_id)
    if not row:
        raise HTTPException(status_code=404, detail="Professor not found")

    all_papers = services.db.get_professor_papers(professor_id)
    if payload.paper_ids is not None:
        id_set = set(payload.paper_ids)
        selected_papers = [p for p in all_papers if p["id"] in id_set]
    else:
        selected_papers = all_papers[:2]

    student = services.db.get_student_profile()

    if payload.use_gemini:
        gemini_key = services.db.get_setting("gemini_api_key")
        if not gemini_key:
            raise HTTPException(
                status_code=400,
                detail="No free Gemini API key configured in Settings.",
            )
        try:
            draft_data = await generate_gemini_draft(
                professor=row,
                papers=selected_papers,
                student=student,
                template_type=payload.template_type,
                tone=payload.tone,
                api_key=gemini_key,
            )
        except Exception as exc:
            raise HTTPException(
                status_code=502,
                detail=f"Gemini drafting failed ({type(exc).__name__}). Verify your Gemini API key and quota.",
            ) from exc
    else:
        draft_data = generate_template_draft(
            professor=row,
            papers=selected_papers,
            student=student,
            template_type=payload.template_type,
            tone=payload.tone,
        )

    now = utc_now_iso()
    used_paper_ids = [p["id"] for p in selected_papers]
    with services.db.connect() as conn:
        cur = conn.execute(
            """
            INSERT INTO email_drafts (
                professor_id, template_type, tone, paper_ids_json,
                subject, body, generation_mode, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                professor_id,
                payload.template_type,
                payload.tone,
                json.dumps(used_paper_ids),
                draft_data["subject"],
                draft_data["body"],
                draft_data["generation_mode"],
                now,
                now,
            ),
        )
        draft_id = cur.lastrowid
        # Advance status to 'drafted' if currently 'new' or 'shortlisted'
        if row.get("pipeline_status") in ("new", "shortlisted"):
            conn.execute(
                "UPDATE professors SET pipeline_status = 'drafted', updated_at = ? WHERE id = ?",
                (now, professor_id),
            )

    return {
        "id": draft_id,
        "professor_id": professor_id,
        "template_type": payload.template_type,
        "tone": payload.tone,
        "paper_ids": used_paper_ids,
        "subject": draft_data["subject"],
        "body": draft_data["body"],
        "generation_mode": draft_data["generation_mode"],
        "gmail_url": build_gmail_compose_url(row.get("email"), draft_data["subject"], draft_data["body"]),
        "mailto_url": build_mailto_url(row.get("email"), draft_data["subject"], draft_data["body"]),
        "created_at": now,
        "updated_at": now,
    }


@router.put("/drafts/{draft_id}")
async def update_draft(
    request: Request, draft_id: int, payload: DraftUpdateRequest
) -> dict:
    services = request.app.state.services
    now = utc_now_iso()
    with services.db.connect() as conn:
        existing = conn.execute(
            "SELECT * FROM email_drafts WHERE id = ?", (draft_id,)
        ).fetchone()
        if not existing:
            raise HTTPException(status_code=404, detail="Draft not found")
        conn.execute(
            "UPDATE email_drafts SET subject = ?, body = ?, updated_at = ? WHERE id = ?",
            (payload.subject, payload.body, now, draft_id),
        )
        updated = dict(
            conn.execute("SELECT * FROM email_drafts WHERE id = ?", (draft_id,)).fetchone()
        )
    prof = services.db.get_professor_row(updated["professor_id"]) or {}
    return {
        "id": updated["id"],
        "professor_id": updated["professor_id"],
        "template_type": updated["template_type"],
        "tone": updated["tone"],
        "paper_ids": json.loads(updated["paper_ids_json"] or "[]"),
        "subject": updated["subject"],
        "body": updated["body"],
        "generation_mode": updated["generation_mode"],
        "gmail_url": build_gmail_compose_url(prof.get("email"), updated["subject"], updated["body"]),
        "mailto_url": build_mailto_url(prof.get("email"), updated["subject"], updated["body"]),
        "created_at": updated["created_at"],
        "updated_at": updated["updated_at"],
    }


@router.get("/drafts/{draft_id}/eml")
async def download_draft_eml(request: Request, draft_id: int) -> Response:
    services = request.app.state.services
    with services.db.connect() as conn:
        draft = conn.execute(
            "SELECT * FROM email_drafts WHERE id = ?", (draft_id,)
        ).fetchone()
    if not draft:
        raise HTTPException(status_code=404, detail="Draft not found")
    prof = services.db.get_professor_row(draft["professor_id"]) or {}
    student = services.db.get_student_profile()
    eml_bytes = build_eml_bytes(
        to_email=prof.get("email"),
        from_email=student.get("email"),
        subject=draft["subject"],
        body=draft["body"],
    )
    safe_name = re.sub(r"[^a-zA-Z0-9_-]+", "_", prof.get("name") or "").strip("_") or f"draft_{draft_id}"
    return Response(
        content=eml_bytes,
        media_type="message/rfc822",
        headers={"Content-Disposition": f'attachment; filename="{safe_name}_outreach.eml"'},
    )


@router.get("/export/csv")
async def export_csv(
    request: Request,
    status: str | None = Query(default=None),
) -> Response:
    services = request.app.state.services
    rows = _query_pipeline_rows(services.db, status=status)
    csv_text = export_pipeline_csv(rows)
    return Response(
        content=csv_text.encode("utf-8"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="scholarship_outreach_pipeline.csv"'},
    )
