from __future__ import annotations

import csv
import io
from email.message import EmailMessage
from typing import Any

CSV_COLUMNS = [
    "name",
    "university_name",
    "department",
    "source_type",
    "email",
    "phone_office",
    "orcid",
    "scholar_id",
    "linkedin_url",
    "homepage_url",
    "pipeline_status",
    "follow_up_date",
    "interest_summary",
    "notes",
]


def _sanitize_header(value: str | None) -> str:
    return " ".join((value or "").replace("\r", " ").replace("\n", " ").split())


def build_eml_bytes(
    to_email: str | None,
    from_email: str | None,
    subject: str,
    body: str,
) -> bytes:
    msg = EmailMessage()
    msg["To"] = _sanitize_header(to_email)
    clean_from = _sanitize_header(from_email)
    if clean_from:
        msg["From"] = clean_from
    msg["Subject"] = _sanitize_header(subject)
    msg["X-Unsent"] = "1"
    msg.set_content(body)
    return msg.as_bytes()


def export_pipeline_csv(rows: list[dict[str, Any]]) -> str:
    buf = io.StringIO()
    # UTF-8 BOM ensures Excel on Windows displays international names cleanly
    buf.write("\ufeff")
    writer = csv.DictWriter(buf, fieldnames=CSV_COLUMNS, extrasaction="ignore")
    writer.writeheader()
    for row in rows:
        writer.writerow({col: (row.get(col) or "") for col in CSV_COLUMNS})
    return buf.getvalue()
