from __future__ import annotations

import json
import re
from typing import Any
from urllib.parse import quote, urlencode

import httpx

from backend.config import GEMINI_API_URL, USER_AGENT


def _salutation_name(full_name: str) -> str:
    cleaned = re.sub(r"^(?:Prof\.?|Professor|Dr\.?)\s+", "", (full_name or "").strip(), flags=re.IGNORECASE)
    # Strip trailing DBLP disambiguation numbers and generational suffixes
    cleaned = re.sub(r"(?:,?\s+(?:Jr\.?|Sr\.?|II|III|IV|Ph\.?D\.?|\d{4}))+$", "", cleaned, flags=re.IGNORECASE).strip()
    parts = cleaned.split()
    return parts[-1] if parts else "Professor"


def _paper_reference_block(papers: list[dict[str, Any]], interest_summary: str | None) -> tuple[str, str]:
    valid = [p for p in papers if p.get("title")]
    if len(valid) >= 2:
        p1, p2 = valid[0], valid[1]
        y1 = f" ({p1['year']})" if p1.get("year") else ""
        y2 = f" ({p2['year']})" if p2.get("year") else ""
        topic_hint = (p1.get("title") or "your research")[:60]
        sentence = (
            f'I recently read your papers "{p1["title"]}"{y1} and "{p2["title"]}"{y2}, '
            "and I was particularly drawn to the direction your group is taking in this area."
        )
        return topic_hint, sentence
    if len(valid) == 1:
        p1 = valid[0]
        y1 = f" ({p1['year']})" if p1.get("year") else ""
        v1 = f" in {p1['venue']}" if p1.get("venue") else ""
        topic_hint = (p1.get("title") or "your research")[:60]
        sentence = (
            f'I recently read your paper "{p1["title"]}"{y1}{v1}, and the problem formulation '
            "and experimental insights closely align with what I hope to work on next."
        )
        return topic_hint, sentence

    summary = (interest_summary or "").strip()
    if summary and not summary.startswith("Research interests have not been indexed"):
        short_area = summary.split(".")[0].strip()
        prefix = "primary research areas include "
        if short_area.lower().startswith(prefix):
            areas = short_area[len(prefix):].strip()
            return (
                "your lab's research",
                f"I have been following your group's work closely—especially your research in {areas}.",
            )
        lowered = short_area[0].lower() + short_area[1:] if len(short_area) > 1 else short_area
        return (
            "your lab's research",
            f"I have been following your group's work closely, particularly {lowered}.",
        )
    return (
        "your lab's research",
        "I have been following your research group's recent publications in Computer Science and see strong alignment with my research direction.",
    )


def _student_val(student: dict[str, Any], key: str, placeholder: str) -> str:
    val = (student.get(key) or "").strip()
    return val if val else placeholder


def _links_block(student: dict[str, Any]) -> str:
    lines = []
    if (student.get("cv_url") or "").strip():
        lines.append(f"CV / Resume: {student['cv_url'].strip()}")
    if (student.get("github_url") or "").strip():
        lines.append(f"GitHub: {student['github_url'].strip()}")
    if (student.get("portfolio_url") or "").strip():
        lines.append(f"Portfolio: {student['portfolio_url'].strip()}")
    if (student.get("linkedin_url") or "").strip():
        lines.append(f"LinkedIn: {student['linkedin_url'].strip()}")
    return "\n".join(lines)


def generate_template_draft(
    professor: dict[str, Any],
    papers: list[dict[str, Any]],
    student: dict[str, Any],
    template_type: str = "funded_phd_ms",
    tone: str = "professional",
) -> dict[str, str]:
    last_name = _salutation_name(professor.get("name") or "")
    univ = (professor.get("university_name") or "your university").strip()
    topic_hint, paper_sentence = _paper_reference_block(papers, professor.get("interest_summary"))

    s_name = _student_val(student, "full_name", "[Your Name]")
    s_degree = _student_val(student, "current_degree", "[Your Current Degree]")
    s_inst = _student_val(student, "current_institution", "[Your University]")
    s_gpa = (student.get("gpa") or "").strip()
    s_target_deg = _student_val(student, "target_degree", "[MS / PhD]")
    s_term = _student_val(student, "target_term", "[Target Term, e.g., Fall 2027]")
    s_skills = _student_val(student, "skills", "[Your Key Technical Skills]")
    s_projects = (student.get("projects_summary") or "").strip()
    s_interests = (student.get("research_interests") or "").strip()

    gpa_clause = f" (GPA: {s_gpa})" if s_gpa else ""
    background_sentence = (
        f"I am completing my {s_degree} at {s_inst}{gpa_clause}, with hands-on experience in {s_skills}."
    )
    if s_projects:
        background_sentence += f" Recently, {s_projects.rstrip('.')}."
    elif s_interests:
        background_sentence += f" My primary research interests focus on {s_interests.rstrip('.')}."

    links = _links_block(student)
    links_section = f"\n\n{links}" if links else "\n\nI have attached my CV for your convenience."

    if template_type == "research_assistantship":
        subject = f"Prospective Research Assistant ({s_target_deg}, {s_term}) — {topic_hint}"
        opening = (
            f"I am writing to inquire whether you anticipate openings for a funded Research Assistant "
            f"in your lab at {univ} starting {s_term}."
        )
        closing = (
            "If you are considering prospective students for funded RA positions or graduate scholarships, "
            "I would be grateful for the chance to briefly discuss potential fit or share a short research proposal."
        )
    elif template_type == "fellowship_supervision":
        subject = f"Scholarship / Fellowship Supervision Inquiry ({s_target_deg}, {s_term}) — {univ}"
        opening = (
            f"I am applying for external graduate scholarships and fellowships to pursue a {s_target_deg} "
            f"starting {s_term}, and I would be honored to explore whether you are accepting new advisees at {univ}."
        )
        closing = (
            "If my background aligns with your upcoming projects, I would greatly appreciate knowing whether "
            "you might be open to supervising a fellowship-funded student or discussing next steps."
        )
    elif template_type == "follow_up":
        subject = f"Brief Follow-Up: Prospective {s_target_deg} Student ({s_term}) — {univ}"
        opening = (
            f"I hope your semester at {univ} is going well. I am writing to briefly follow up on my earlier note "
            f"regarding potential funded {s_target_deg} or scholarship opportunities in your lab for {s_term}."
        )
        closing = (
            "I completely understand how busy your schedule is—if you are not taking students this cycle, "
            "a quick note would still be very helpful. Thank you again for your time."
        )
    else:
        subject = f"Prospective {s_target_deg} Student ({s_term}) — Inquiry on Funded Positions at {univ}"
        opening = (
            f"I am preparing my application for a funded {s_target_deg} position (via assistantship or scholarship) "
            f"in Computer Science at {univ} for {s_term}, and I am very interested in joining your research group."
        )
        closing = (
            f"Are you planning to recruit funded {s_target_deg} students for {s_term}? "
            "I would be glad to share additional details or meet briefly at your convenience."
        )

    if tone == "concise":
        body = (
            f"Dear Prof. {last_name},\n\n"
            f"{opening} {paper_sentence}\n\n"
            f"{background_sentence} {closing}"
            f"{links_section}\n\n"
            f"Best regards,\n{s_name}"
        )
    elif tone == "enthusiastic":
        body = (
            f"Dear Prof. {last_name},\n\n"
            f"I hope this message finds you well. {opening}\n\n"
            f"{paper_sentence} It genuinely excites me to see how directly this connects to the problems I want to tackle during graduate school.\n\n"
            f"{background_sentence}\n\n"
            f"{closing}"
            f"{links_section}\n\n"
            f"Warm regards,\n{s_name}"
        )
    else:
        body = (
            f"Dear Prof. {last_name},\n\n"
            f"I hope this email finds you well. {opening}\n\n"
            f"{paper_sentence}\n\n"
            f"{background_sentence}\n\n"
            f"{closing}"
            f"{links_section}\n\n"
            f"Sincerely,\n{s_name}"
        )

    return {
        "subject": subject,
        "body": body,
        "generation_mode": "template",
    }


async def generate_gemini_draft(
    professor: dict[str, Any],
    papers: list[dict[str, Any]],
    student: dict[str, Any],
    template_type: str,
    tone: str,
    api_key: str,
    http_client: httpx.AsyncClient | None = None,
) -> dict[str, str]:
    if not api_key or not api_key.strip():
        raise ValueError("Gemini API key is required for AI drafting.")

    paper_context = "\n".join(
        f"- {p.get('title')} ({p.get('year') or 'n.d.'}, {p.get('venue') or 'venue N/A'}): {(p.get('abstract') or '')[:300]}"
        for p in papers[:3]
    )
    prompt = (
        "Write a concise, genuine, non-generic scholarship / funded graduate position outreach email "
        "(150-220 words) from a prospective student to a US CS professor.\n"
        "STRICT RULES:\n"
        "1. Reference ONLY the professor's papers/interests and the student details provided below. Never invent papers, GPA, or credentials.\n"
        "2. If a student detail is missing, use a clean bracketed placeholder like [Your Name] or [Target Term].\n"
        "3. Return ONLY valid JSON with keys \"subject\" and \"body\" (plain text with \\n line breaks).\n\n"
        f"Template Purpose: {template_type}\n"
        f"Tone: {tone}\n"
        f"Professor: {professor.get('name')} at {professor.get('university_name')}\n"
        f"Professor Interests: {professor.get('interest_summary') or 'Not provided'}\n"
        f"Selected Papers:\n{paper_context or 'None selected'}\n\n"
        f"Student Profile: {json.dumps(student, ensure_ascii=False)}"
    )

    owns_client = http_client is None
    client = http_client or httpx.AsyncClient(
        timeout=25.0,
        headers={"User-Agent": USER_AGENT},
    )
    try:
        resp = await client.post(
            GEMINI_API_URL,
            headers={"x-goog-api-key": api_key.strip()},
            json={
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {
                    "temperature": 0.4,
                    "maxOutputTokens": 600,
                    "responseMimeType": "application/json",
                },
            },
        )
        resp.raise_for_status()
        data = resp.json()
    finally:
        if owns_client:
            await client.aclose()

    candidates = data.get("candidates") or []
    raw_text = ""
    if candidates:
        parts = ((candidates[0].get("content") or {}).get("parts")) or []
        raw_text = "".join(p.get("text", "") for p in parts).strip()

    # Strip optional markdown code fences if present
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw_text, flags=re.IGNORECASE).strip()
    parsed = json.loads(cleaned)
    subject = str(parsed.get("subject") or "").strip()
    body = str(parsed.get("body") or "").strip()
    if not subject or not body:
        raise ValueError("Gemini returned incomplete draft JSON.")
    return {
        "subject": subject,
        "body": body,
        "generation_mode": "gemini",
    }


def build_gmail_compose_url(to_email: str | None, subject: str, body: str) -> str:
    params = {
        "view": "cm",
        "fs": "1",
        "to": (to_email or "").strip(),
        "su": subject,
        "body": body,
    }
    return "https://mail.google.com/mail/?" + urlencode(params, quote_via=quote)


def build_mailto_url(to_email: str | None, subject: str, body: str) -> str:
    recipient = quote((to_email or "").strip(), safe="@._+-")
    # Clamp body length to stay safe for Windows/browser mailto URI limits (~1800 chars)
    safe_body = body if len(body) <= 1500 else body[:1490] + "\n..."
    params = urlencode({"subject": subject, "body": safe_body}, quote_via=quote)
    return f"mailto:{recipient}?{params}"
