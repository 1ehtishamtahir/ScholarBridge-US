from __future__ import annotations

from collections import Counter
from typing import Any

import httpx

from backend.config import GEMINI_API_URL, USER_AGENT


def synthesize_interests_deterministic(
    topics: list[dict[str, Any]],
    papers: list[dict[str, Any]],
) -> str:
    topic_names = [
        t["name"].strip()
        for t in topics
        if isinstance(t, dict) and t.get("name") and str(t["name"]).strip()
    ]
    if not topic_names and papers:
        counts: Counter[str] = Counter()
        for paper in papers:
            for t in paper.get("topics") or []:
                if isinstance(t, str) and t.strip():
                    counts[t.strip()] += 1
        topic_names = [name for name, _ in counts.most_common(5)]

    parts: list[str] = []
    if topic_names:
        primary = ", ".join(topic_names[:4])
        parts.append(f"Primary research areas include {primary}.")

    recent_papers = [p for p in papers if p.get("title")][:3]
    if recent_papers:
        highlights = []
        for p in recent_papers[:2]:
            year = f" ({p['year']})" if p.get("year") else ""
            venue = f" [{p['venue']}]" if p.get("venue") else ""
            highlights.append(f'"{p["title"]}"{year}{venue}')
        parts.append("Recent work includes " + " and ".join(highlights) + ".")

    if not parts:
        return "Research interests have not been indexed yet. Run enrichment or inspect recent papers."
    return " ".join(parts)


async def synthesize_interests_with_gemini(
    professor_name: str,
    topics: list[dict[str, Any]],
    papers: list[dict[str, Any]],
    api_key: str,
    http_client: httpx.AsyncClient | None = None,
) -> str:
    if not api_key or not api_key.strip():
        raise ValueError("Gemini API key is required for AI interest synthesis.")

    topic_str = ", ".join(t["name"] for t in topics[:6] if isinstance(t, dict) and t.get("name"))
    paper_lines = []
    for p in papers[:6]:
        abstract_snippet = (p.get("abstract") or "")[:280]
        paper_lines.append(
            f"- {p.get('title', 'Untitled')} ({p.get('year') or 'n.d.'}, {p.get('venue') or 'venue N/A'}): {abstract_snippet}"
        )
    prompt = (
        f"Summarize the current research interests of Professor {professor_name} in 2-3 clear, factual sentences "
        "for a prospective graduate student evaluating lab fit. Use ONLY the topics and papers provided below; "
        "do not invent papers, grants, or positions.\n\n"
        f"Topics: {topic_str or 'Not listed'}\n"
        "Recent Papers:\n"
        + ("\n".join(paper_lines) if paper_lines else "No papers available.")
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
                "generationConfig": {"temperature": 0.3, "maxOutputTokens": 260},
            },
        )
        resp.raise_for_status()
        data = resp.json()
    finally:
        if owns_client:
            await client.aclose()

    candidates = data.get("candidates") or []
    if not candidates:
        return synthesize_interests_deterministic(topics, papers)
    parts = ((candidates[0].get("content") or {}).get("parts")) or []
    text = "".join(part.get("text", "") for part in parts).strip()
    return text or synthesize_interests_deterministic(topics, papers)
