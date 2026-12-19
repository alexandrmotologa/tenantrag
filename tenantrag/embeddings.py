"""Deterministic pure-Python 384-dimensional hybrid semantic embeddings.

Combines curated domain concept axes (dimensions 0..63), signed word unigram/bigram
hashing (dimensions 64..319), and character 3-gram/4-gram hashing (dimensions 320..383).
Zero heavy ML dependencies keep cold starts fast on serverless runtimes while keeping
cosine rankings consistent between SQLite local mode and PostgreSQL pgvector.
"""

from __future__ import annotations

import hashlib
import math
import re
from collections.abc import Sequence

from tenantrag.models import EMBEDDING_DIM

_TOKEN_RE = re.compile(r"§|[A-Za-z0-9][A-Za-z0-9_-]*", re.UNICODE)

# Semantic concept axes (0..31 used with 2-dim projection each -> 64 dims)
_CONCEPT_AXES: tuple[tuple[float, tuple[str, ...]], ...] = (
    (2.6, ("bonus", "bonuses", "incentive", "variable", "payout", "pool", "merit", "target", "accelerator")),
    (2.6, ("salary", "compensation", "pay", "remuneration", "base", "equity", "rsu", "band", "stipend", "comp")),
    (2.8, ("severance", "parachute", "termination", "separation", "notice", "garden", "exit", "redundancy", "dismissal")),
    (2.4, ("executive", "cfo", "ceo", "board", "officer", "vp", "director", "leadership", "management", "c-suite")),
    (2.4, ("merger", "acquisition", "m&a", "nordlicht", "buyout", "valuation", "earnout", "diligence", "minutes")),
    (2.2, ("q4", "quarter", "quarterly", "annual", "fiscal", "fy2026", "2026", "ebitda", "margin", "revenue")),
    (2.0, ("tax", "vat", "ustg", "withholding", "invoice", "reverse-charge", "receipt", "escrow", "14")),
    (2.0, ("pricing", "price", "discount", "rebate", "sku", "tier", "contract", "enterprise", "quote", "arr")),
    (2.0, ("sla", "uptime", "credit", "incident", "outage", "p1", "response", "escalation", "err-4092")),
    (2.0, ("commission", "quota", "territory", "sales", "deal", "renewal", "pipeline", "booking")),
    (2.0, ("leave", "pto", "vacation", "parental", "sick", "holiday", "remote", "office", "time-off")),
    (2.0, ("disciplinary", "pip", "warning", "performance", "misconduct", "review", "improvement")),
    (2.0, ("handbook", "onboarding", "welcome", "orientation", "overview", "faq", "basics", "general")),
    (2.0, ("expense", "travel", "meal", "reimbursement", "diem", "hotel", "flight", "mileage")),
    (2.0, ("security", "badge", "sso", "mfa", "laptop", "password", "phishing", "access", "it")),
    (2.0, ("gdpr", "privacy", "whistleblower", "ethics", "conduct", "classification", "compliance", "audit")),
    (1.6, ("rule", "rules", "policy", "terms", "clause", "guideline", "schedule", "agreement", "matrix")),
    (1.6, ("approval", "approve", "sign-off", "authority", "required", "escalation", "threshold")),
    (1.6, ("globex", "subsidiary", "external", "vendor", "partner")),
    (1.4, ("payroll", "deposit", "biweekly", "monthly", "payment", "wire", "bank")),
    (1.4, ("customer", "account", "client", "support", "service")),
    (1.4, ("benefit", "benefits", "insurance", "health", "dental", "pension", "401k")),
    (1.4, ("data", "retention", "deletion", "subject", "dsar", "personal")),
    (1.4, ("change", "control", "acquirer", "closing", "transaction")),
    (1.2, ("europe", "germany", "german", "eu", "berlin", "munich", "eur")),
    (1.2, ("penalty", "fine", "clawback", "repayment", "forfeiture")),
    (1.2, ("training", "learning", "budget", "conference", "education")),
    (1.2, ("equipment", "hardware", "monitor", "headset", "desk")),
    (1.2, ("intern", "junior", "associate", "probation", "employee", "staff")),
    (1.2, ("confidential", "restricted", "internal", "secret", "public")),
    (1.0, ("calculate", "calculation", "formula", "percent", "percentage", "multiplier")),
    (1.0, ("eligible", "eligibility", "entitled", "qualify", "criteria")),
)


def tokenize_simple(text: str) -> list[str]:
    """Tokenize similarly to PostgreSQL to_tsvector('simple', ...) while preserving legal codes."""
    lowered = text.lower()
    raw = _TOKEN_RE.findall(lowered)
    return [tok for tok in raw if tok and (len(tok) > 1 or tok == "§" or tok.isdigit())]


def _signed_hash(token: str, salt: str, buckets: int) -> tuple[int, float]:
    digest = hashlib.blake2b(f"{salt}:{token}".encode(), digest_size=8).digest()
    val = int.from_bytes(digest, "little", signed=False)
    idx = val % buckets
    sign = 1.0 if ((val >> 63) & 1) == 0 else -1.0
    return idx, sign


def embed_text(text: str) -> list[float]:
    """Return an L2-normalized 384-dimensional vector for text."""
    vec = [0.0] * EMBEDDING_DIM
    tokens = tokenize_simple(text)
    if not tokens:
        return vec

    # 1. Domain concept axes (dims 0..63)
    token_set = set(tokens)
    lowered = text.lower()
    for axis_idx, (weight, keywords) in enumerate(_CONCEPT_AXES):
        hits = 0
        for kw in keywords:
            if "-" in kw or "&" in kw:
                if kw in lowered:
                    hits += 1
            elif kw in token_set:
                hits += 1
        if hits > 0:
            magnitude = weight * math.log1p(hits)
            vec[axis_idx * 2] += magnitude
            vec[axis_idx * 2 + 1] += magnitude * 0.5

    # 2. Signed word unigram + bigram hashing (dims 64..319)
    word_counts: dict[str, int] = {}
    for tok in tokens:
        word_counts[tok] = word_counts.get(tok, 0) + 1
    for tok, count in word_counts.items():
        idx, sign = _signed_hash(tok, "uni", 256)
        vec[64 + idx] += sign * (1.0 + math.log(count)) * 0.85

    for i in range(len(tokens) - 1):
        bigram = f"{tokens[i]}_{tokens[i + 1]}"
        idx, sign = _signed_hash(bigram, "bi", 256)
        vec[64 + idx] += sign * 0.65

    # 3. Character 3-gram and 4-gram projection (dims 320..383)
    compact = " ".join(tokens)[:2000]
    for n in (3, 4):
        if len(compact) >= n:
            for i in range(0, min(len(compact) - n + 1, 600), 2):
                gram = compact[i : i + n]
                idx, sign = _signed_hash(gram, f"c{n}", 64)
                vec[320 + idx] += sign * 0.25

    norm = math.sqrt(sum(v * v for v in vec))
    if norm <= 1e-12:
        return [0.0] * EMBEDDING_DIM
    return [round(v / norm, 6) for v in vec]


def cosine_similarity(a: Sequence[float], b: Sequence[float]) -> float:
    """Compute cosine similarity clamped to [0.0, 1.0] for normalized vectors."""
    if len(a) != len(b) or not a:
        return 0.0
    dot = sum(x * y for x, y in zip(a, b, strict=False))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(y * y for y in b))
    if norm_a <= 1e-12 or norm_b <= 1e-12:
        return 0.0
    raw = dot / (norm_a * norm_b)
    return max(0.0, min(1.0, float(raw)))


def format_pgvector(vec: Sequence[float]) -> str:
    """Serialize vector into PostgreSQL pgvector literal syntax."""
    return "[" + ",".join(f"{float(v):.6f}" for v in vec) + "]"
