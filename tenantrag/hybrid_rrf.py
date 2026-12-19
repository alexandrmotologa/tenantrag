"""Reciprocal Rank Fusion (RRF) helpers shared across retrieval paths."""

from __future__ import annotations

from collections.abc import Sequence

from tenantrag.acl_guard import is_chunk_authorized
from tenantrag.models import AccessContext, ChunkHit, ChunkRecord, DroppedCandidate


def chunk_suffix_label(chunk_id: str) -> str:
    """Extract a short non-sensitive chunk suffix like 'c1' from a chunk ID."""
    if "_" in chunk_id:
        tail = chunk_id.rsplit("_", 1)[-1]
        if tail and len(tail) <= 8:
            return tail
    return chunk_id[-4:]


def format_rrf_formula(
    vec_rank: int | None,
    fts_rank: int | None,
    rrf_k: int = 60,
    w_vec: float = 1.0,
    w_fts: float = 1.0,
) -> str:
    """Return a concise readable breakdown of the RRF calculation."""
    parts: list[str] = []
    if vec_rank is not None and vec_rank >= 1 and w_vec > 0:
        parts.append(f"{w_vec:.1f}/({rrf_k}+{vec_rank})")
    elif vec_rank is not None and vec_rank >= 1:
        parts.append("0 (vec weight=0)")
    else:
        parts.append("0 (no vec)")

    if fts_rank is not None and fts_rank >= 1 and w_fts > 0:
        parts.append(f"{w_fts:.1f}/({rrf_k}+{fts_rank})")
    elif fts_rank is not None and fts_rank >= 1:
        parts.append("0 (fts weight=0)")
    else:
        parts.append("0 (no fts)")
    return " + ".join(parts)


def compute_rrf_score(
    vec_rank: int | None,
    fts_rank: int | None,
    rrf_k: int = 60,
    w_vec: float = 1.0,
    w_fts: float = 1.0,
) -> float:
    """Compute weighted Reciprocal Rank Fusion score without NaN or zero-division."""
    score = 0.0
    if vec_rank is not None and vec_rank >= 1:
        score += w_vec / float(rrf_k + vec_rank)
    if fts_rank is not None and fts_rank >= 1:
        score += w_fts / float(rrf_k + fts_rank)
    return round(score, 8)


def fuse_ranked_lists(
    vec_items: Sequence[tuple[ChunkRecord, int, float]],
    fts_items: Sequence[tuple[ChunkRecord, int, float]],
    top_k: int = 5,
    rrf_k: int = 60,
    w_vec: float = 1.0,
    w_fts: float = 1.0,
) -> list[ChunkHit]:
    """Fuse vector and lexical ranked lists using Reciprocal Rank Fusion."""
    by_id: dict[str, dict] = {}
    for record, rank, cos_sim in vec_items:
        by_id[record.id] = {
            "record": record,
            "vec_rank": rank,
            "cos_sim": cos_sim,
            "fts_rank": None,
            "ts_rank": 0.0,
        }
    for record, rank, lex_score in fts_items:
        if record.id in by_id:
            by_id[record.id]["fts_rank"] = rank
            by_id[record.id]["ts_rank"] = lex_score
        else:
            by_id[record.id] = {
                "record": record,
                "vec_rank": None,
                "cos_sim": 0.0,
                "fts_rank": rank,
                "ts_rank": lex_score,
            }

    hits: list[ChunkHit] = []
    for entry in by_id.values():
        rec: ChunkRecord = entry["record"]
        score = compute_rrf_score(
            vec_rank=entry["vec_rank"],
            fts_rank=entry["fts_rank"],
            rrf_k=rrf_k,
            w_vec=w_vec,
            w_fts=w_fts,
        )
        hits.append(
            ChunkHit(
                id=rec.id,
                document_id=rec.document_id,
                tenant_id=rec.tenant_id,
                doc_code=rec.doc_code,
                chunk_label=chunk_suffix_label(rec.id),
                doc_title=rec.doc_title,
                section_title=rec.section_title,
                category=rec.category,
                clearance_required=rec.clearance_required,
                allowed_departments=list(rec.allowed_departments),
                content=rec.content,
                vec_rank=entry["vec_rank"],
                cosine_similarity=round(float(entry["cos_sim"]), 6),
                fts_rank=entry["fts_rank"],
                ts_rank=round(float(entry["ts_rank"]), 6),
                rrf_score=score,
                rrf_formula=format_rrf_formula(
                    vec_rank=entry["vec_rank"],
                    fts_rank=entry["fts_rank"],
                    rrf_k=rrf_k,
                    w_vec=w_vec,
                    w_fts=w_fts,
                ),
            )
        )

    hits.sort(key=lambda h: (-h.rrf_score, -h.cosine_similarity, h.id))
    return hits[:top_k]


def evaluate_shadow_postfilter(
    shadow_candidates: Sequence[dict],
    ctx: AccessContext,
) -> tuple[list[dict], list[DroppedCandidate]]:
    """Split global top-K vector shadow hits into survived vs redacted dropped slots."""
    survived: list[dict] = []
    dropped: list[DroppedCandidate] = []
    for row in shadow_candidates:
        tenant_id = str(row["tenant_id"])
        clearance_req = int(row["clearance_required"])
        allowed_depts = list(row["allowed_departments"])
        if is_chunk_authorized(tenant_id, clearance_req, allowed_depts, ctx):
            survived.append(row)
        else:
            dept_label = ",".join(allowed_depts)
            if tenant_id != ctx.tenant_id:
                reason = "TENANT_MISMATCH_DROPPED_POST_SCAN"
                preview = f"[REDACTED: belongs to isolated tenant; active tenant {ctx.tenant_id}]"
            elif clearance_req > ctx.clearance_level:
                reason = "CLEARANCE_EXCEEDED_DROPPED_POST_SCAN"
                preview = (
                    f"[REDACTED: clearance L{clearance_req} ({dept_label}) required; "
                    f"active persona holds L{ctx.clearance_level} ({ctx.department})]"
                )
            else:
                reason = "DEPARTMENT_DENIED_DROPPED_POST_SCAN"
                preview = (
                    f"[REDACTED: department {dept_label} required; "
                    f"active persona department is {ctx.department}]"
                )
            dropped.append(
                DroppedCandidate(
                    chunk_id=str(row["chunk_id"]),
                    doc_code=str(row["doc_code"]),
                    chunk_label=chunk_suffix_label(str(row["chunk_id"])),
                    category=str(row["category"]),
                    clearance_required=clearance_req,
                    allowed_departments=allowed_depts,
                    vec_rank=int(row["vec_rank"]),
                    cosine_similarity=round(float(row["cosine_similarity"]), 6),
                    reason=reason,
                    redacted_preview=preview,
                )
            )
    return survived, dropped
