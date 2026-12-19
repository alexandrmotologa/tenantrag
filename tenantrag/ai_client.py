"""Grounded answer synthesizer with Gemini API support and deterministic fallback."""

from __future__ import annotations

import re
from collections.abc import Sequence

import httpx

from tenantrag.embeddings import tokenize_simple
from tenantrag.models import ChunkHit, PersonaInfo

_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")


def _deterministic_verbatim_answer(
    query: str,
    persona: PersonaInfo,
    hits: Sequence[ChunkHit],
    blocked_count: int,
    starved: bool,
) -> tuple[str, str]:
    if not hits:
        if starved:
            return (
                f"No authorized documents survived post-filter retrieval for {persona.label}. "
                f"Restricted documents ({blocked_count} blocked slot(s)) occupied the top global vector "
                "matches and were discarded after scanning. Switch to Hardened RLS Hybrid RRF to "
                "apply tenant, clearance, and department filters before ranking.",
                "deterministic_starved",
            )
        return (
            f"No authorized document matched this query for {persona.label} inside tenant "
            f"{persona.tenant_id}. {blocked_count} restricted chunk(s) remain isolated by RLS.",
            "deterministic_empty",
        )

    q_tokens = set(tokenize_simple(query))
    # Prefer up to 3 distinct document codes first to avoid duplicate citations when one doc has multiple top chunks
    ordered_hits: list[ChunkHit] = []
    seen_docs: set[str] = set()
    for hit in hits:
        if hit.doc_code not in seen_docs:
            ordered_hits.append(hit)
            seen_docs.add(hit.doc_code)
            if len(ordered_hits) >= 3:
                break
    if len(ordered_hits) < 3:
        used_ids = {h.id for h in ordered_hits}
        for hit in hits:
            if hit.id not in used_ids:
                ordered_hits.append(hit)
                if len(ordered_hits) >= 3:
                    break

    extracted: list[str] = []
    seen_sentences: set[str] = set()
    for hit in ordered_hits:
        sentences = _SENTENCE_SPLIT_RE.split(hit.content.strip())
        scored = []
        for sent in sentences:
            s_clean = sent.strip()
            if not s_clean or s_clean in seen_sentences:
                continue
            overlap = len(q_tokens & set(tokenize_simple(s_clean)))
            scored.append((overlap, s_clean))
        scored.sort(key=lambda item: -item[0])
        chosen = scored[0][1] if scored else hit.content.strip()
        seen_sentences.add(chosen)
        extracted.append(f"{chosen} [{hit.doc_code}]")

    summary = " ".join(extracted)
    footer = (
        f" (Grounded in {len(hits)} authorized chunk(s) for {persona.short_label}; "
        f"{blocked_count} restricted chunk(s) excluded.)"
    )
    return summary + footer, "deterministic_fallback"


async def synthesize_answer(
    query: str,
    persona: PersonaInfo,
    hits: Sequence[ChunkHit],
    blocked_count: int,
    starved: bool,
    gemini_api_key: str,
    gemini_model: str,
    allow_ai: bool,
    rate_limited: bool,
) -> tuple[str, str]:
    """Return (answer_text, synthesis_mode) with strict deterministic fallback."""
    det_text, det_mode = _deterministic_verbatim_answer(query, persona, hits, blocked_count, starved)
    if not hits:
        return det_text, det_mode
    if not allow_ai or not gemini_api_key:
        return det_text, "deterministic_fallback"
    if rate_limited:
        return det_text, "deterministic_rate_limited"

    context_blocks = [
        f"[{h.doc_code} | L{h.clearance_required} | {h.section_title}]: {h.content}"
        for h in hits[:5]
    ]
    prompt = (
        "You are a strict enterprise RAG answer generator. Answer the user's question using ONLY "
        "the authorized excerpts below. Cite document codes in square brackets like [DOC-CODE]. "
        "Do not invent salaries, dates, policies, or facts not present in the excerpts. "
        "If the authorized excerpts do not cover part of the question, state clearly that the "
        "active role lacks authorized documentation for that part. Keep the answer concise (2-4 sentences).\n\n"
        f"Active Role: {persona.label} (department={persona.department}, clearance=L{persona.clearance_level})\n"
        f"Question: {query}\n\n"
        "Authorized Excerpts:\n" + "\n".join(context_blocks)
    )

    url = (
        f"https://generativelanguage.googleapis.com/v1beta/models/"
        f"{gemini_model}:generateContent?key={gemini_api_key}"
    )
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.1, "maxOutputTokens": 300},
    }
    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            resp = await client.post(url, json=payload)
        if resp.status_code != 200:
            return det_text, "deterministic_fallback"
        data = resp.json()
        candidates = data.get("candidates") or []
        if not candidates:
            return det_text, "deterministic_fallback"
        parts = (candidates[0].get("content") or {}).get("parts") or []
        text = "".join(p.get("text", "") for p in parts).strip()
        if not text:
            return det_text, "deterministic_fallback"
        return text, "gemini"
    except (httpx.HTTPError, ValueError, KeyError, IndexError):
        return det_text, "deterministic_fallback"
