"""Storage backends for tenantrag: Supabase PostgREST + pgvector RLS and SQLite WAL fallback."""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Protocol

import httpx

from tenantrag.acl_guard import is_chunk_authorized
from tenantrag.embeddings import cosine_similarity, embed_text, format_pgvector, tokenize_simple
from tenantrag.hybrid_rrf import chunk_suffix_label, format_rrf_formula, fuse_ranked_lists
from tenantrag.models import (
    EMBEDDING_MODEL_ID,
    AccessContext,
    AuditLogEntry,
    ChunkHit,
    ChunkRecord,
    DocumentRecord,
)
from tenantrag.seed import SEED_DOCUMENTS

_STOPWORDS: frozenset[str] = frozenset(
    {
        "the", "and", "for", "are", "but", "not", "you", "all", "can", "had", "her", "was",
        "one", "our", "out", "has", "his", "how", "new", "now", "old", "see", "two", "way",
        "who", "did", "its", "let", "put", "say", "she", "too", "use", "what", "when", "where",
        "which", "with", "from", "that", "this", "have", "does", "about", "into", "more",
        "will", "they", "their", "there", "been", "were", "would", "could", "your",
    }
)


def extract_query_terms(query: str) -> list[str]:
    terms = [t for t in tokenize_simple(query) if t not in _STOPWORDS]
    if not terms:
        terms = tokenize_simple(query)
    seen: list[str] = []
    for tok in terms:
        if tok not in seen:
            seen.append(tok)
    return seen[:24]


class StorageBackend(Protocol):
    backend_name: str

    async def verify_fail_closed(self) -> int: ...

    async def hybrid_rrf_search(
        self,
        ctx: AccessContext,
        query: str,
        query_vec: list[float],
        top_k: int,
        rrf_k: int,
        w_vec: float,
        w_fts: float,
    ) -> tuple[list[ChunkHit], int]: ...

    async def shadow_postfilter_trace(
        self,
        tenant_id: str,
        workspace_id: str,
        query_vec: list[float],
        top_k: int,
    ) -> tuple[list[dict[str, Any]], int]: ...

    async def fetch_chunks_by_ids(
        self,
        ctx: AccessContext,
        chunk_ids: list[str],
    ) -> list[ChunkRecord]: ...

    async def list_documents(
        self,
        tenant_id: str,
        workspace_id: str,
    ) -> list[DocumentRecord]: ...

    async def ingest_document(
        self,
        workspace_id: str,
        tenant_id: str,
        document: dict[str, Any],
        chunks: list[dict[str, Any]],
    ) -> dict[str, Any]: ...

    async def delete_document(
        self,
        workspace_id: str,
        tenant_id: str,
        document_id: str,
    ) -> bool: ...

    async def record_audit(
        self,
        workspace_id: str,
        tenant_id: str,
        persona_id: str,
        clearance_level: int,
        department: str,
        retrieval_mode: str,
        query_preview: str,
        returned_count: int,
        blocked_count: int,
        starved: bool,
        invariant_ok: bool,
        event_type: str,
        latency_ms: float,
        details: dict[str, Any] | None = None,
    ) -> int: ...

    async def get_audit_log(self, workspace_id: str, limit: int = 50) -> list[AuditLogEntry]: ...

    async def check_rate_limit(
        self,
        bucket_key: str,
        limit: int,
        window_seconds: int,
    ) -> tuple[bool, int, str]: ...


class SQLiteStorage:
    """Offline SQLite WAL + FTS5 storage mirroring PostgreSQL RLS and RRF behavior."""

    backend_name = "sqlite_wal_fts5"

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._init_schema()
        self._seed_if_needed()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=10.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA foreign_keys=ON;")
        return conn

    def _init_schema(self) -> None:
        with self._lock, self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS tenantrag_documents (
                  id TEXT PRIMARY KEY,
                  tenant_id TEXT NOT NULL,
                  workspace_id TEXT,
                  doc_code TEXT NOT NULL,
                  title TEXT NOT NULL,
                  category TEXT NOT NULL,
                  department TEXT NOT NULL,
                  clearance_required INTEGER NOT NULL CHECK (clearance_required BETWEEN 1 AND 4),
                  allowed_departments TEXT NOT NULL,
                  source_format TEXT NOT NULL DEFAULT 'md',
                  embedding_model_id TEXT NOT NULL DEFAULT 'tenantrag-det-384-v1',
                  chunk_count INTEGER NOT NULL DEFAULT 0,
                  is_seeded INTEGER NOT NULL DEFAULT 0,
                  created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS tenantrag_chunks (
                  id TEXT PRIMARY KEY,
                  document_id TEXT NOT NULL REFERENCES tenantrag_documents(id) ON DELETE CASCADE,
                  tenant_id TEXT NOT NULL,
                  workspace_id TEXT,
                  doc_code TEXT NOT NULL,
                  doc_title TEXT NOT NULL,
                  section_title TEXT NOT NULL,
                  category TEXT NOT NULL,
                  clearance_required INTEGER NOT NULL CHECK (clearance_required BETWEEN 1 AND 4),
                  allowed_departments TEXT NOT NULL,
                  content TEXT NOT NULL,
                  embedding TEXT NOT NULL,
                  is_seeded INTEGER NOT NULL DEFAULT 0,
                  created_at TEXT NOT NULL
                );

                CREATE VIRTUAL TABLE IF NOT EXISTS tenantrag_chunks_fts USING fts5(
                  chunk_id UNINDEXED,
                  text,
                  tokenize="unicode61 remove_diacritics 0 tokenchars '§_-'"
                );

                CREATE TABLE IF NOT EXISTS tenantrag_audit_log (
                  id INTEGER PRIMARY KEY AUTOINCREMENT,
                  workspace_id TEXT NOT NULL,
                  tenant_id TEXT NOT NULL,
                  persona_id TEXT NOT NULL,
                  clearance_level INTEGER NOT NULL,
                  department TEXT NOT NULL,
                  retrieval_mode TEXT NOT NULL,
                  query_preview TEXT NOT NULL,
                  returned_count INTEGER NOT NULL DEFAULT 0,
                  blocked_count INTEGER NOT NULL DEFAULT 0,
                  starved INTEGER NOT NULL DEFAULT 0,
                  invariant_ok INTEGER NOT NULL DEFAULT 1,
                  event_type TEXT NOT NULL,
                  latency_ms REAL NOT NULL DEFAULT 0,
                  details TEXT NOT NULL DEFAULT '{}',
                  created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS tenantrag_rate_limits (
                  bucket_key TEXT PRIMARY KEY,
                  request_count INTEGER NOT NULL DEFAULT 0,
                  window_reset_ts REAL NOT NULL
                );
                """
            )

    def _seed_if_needed(self) -> None:
        now_iso = datetime.now(UTC).isoformat()
        with self._lock, self._connect() as conn:
            for spec in SEED_DOCUMENTS:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO tenantrag_documents (
                      id, tenant_id, workspace_id, doc_code, title, category, department,
                      clearance_required, allowed_departments, source_format, embedding_model_id,
                      chunk_count, is_seeded, created_at
                    ) VALUES (?, ?, NULL, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?)
                    """,
                    (
                        spec.doc_id,
                        spec.tenant_id,
                        spec.doc_code,
                        spec.title,
                        spec.category,
                        spec.department,
                        spec.clearance_required,
                        json.dumps(list(spec.allowed_departments)),
                        spec.source_format,
                        EMBEDDING_MODEL_ID,
                        len(spec.chunks),
                        now_iso,
                    ),
                )
                for chunk in spec.chunks:
                    chunk_id = f"{spec.doc_id}_{chunk.suffix}"
                    exists = conn.execute(
                        "SELECT 1 FROM tenantrag_chunks WHERE id = ?",
                        (chunk_id,),
                    ).fetchone()
                    if exists:
                        continue
                    full_text = f"{spec.doc_code} {spec.title} {chunk.section_title} {chunk.content}"
                    vec = embed_text(full_text)
                    conn.execute(
                        """
                        INSERT INTO tenantrag_chunks (
                          id, document_id, tenant_id, workspace_id, doc_code, doc_title,
                          section_title, category, clearance_required, allowed_departments,
                          content, embedding, is_seeded, created_at
                        ) VALUES (?, ?, ?, NULL, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?)
                        """,
                        (
                            chunk_id,
                            spec.doc_id,
                            spec.tenant_id,
                            spec.doc_code,
                            spec.title,
                            chunk.section_title,
                            spec.category,
                            spec.clearance_required,
                            json.dumps(list(spec.allowed_departments)),
                            chunk.content,
                            json.dumps(vec),
                            now_iso,
                        ),
                    )
                    conn.execute(
                        "INSERT INTO tenantrag_chunks_fts (chunk_id, text) VALUES (?, ?)",
                        (chunk_id, full_text),
                    )

    def _row_to_chunk(self, row: sqlite3.Row) -> ChunkRecord:
        return ChunkRecord(
            id=row["id"],
            document_id=row["document_id"],
            tenant_id=row["tenant_id"],
            workspace_id=row["workspace_id"],
            doc_code=row["doc_code"],
            doc_title=row["doc_title"],
            section_title=row["section_title"],
            category=row["category"],
            clearance_required=int(row["clearance_required"]),
            allowed_departments=json.loads(row["allowed_departments"]),
            content=row["content"],
            is_seeded=bool(row["is_seeded"]),
        )

    def _authorized_rows_sync(self, conn: sqlite3.Connection, ctx: AccessContext) -> list[sqlite3.Row]:
        if not ctx.tenant_id or ctx.clearance_level <= 0 or not ctx.department:
            return []
        rows = conn.execute(
            """
            SELECT * FROM tenantrag_chunks
            WHERE tenant_id = ?
              AND (is_seeded = 1 OR workspace_id = ?)
              AND clearance_required <= ?
            """,
            (ctx.tenant_id, ctx.workspace_id, ctx.clearance_level),
        ).fetchall()
        authorized: list[sqlite3.Row] = []
        for row in rows:
            depts = json.loads(row["allowed_departments"])
            if is_chunk_authorized(row["tenant_id"], int(row["clearance_required"]), depts, ctx):
                authorized.append(row)
        return authorized

    async def verify_fail_closed(self) -> int:
        empty_ctx = AccessContext(
            persona_id="unset",
            tenant_id="",
            department="",
            clearance_level=0,
            workspace_id="",
        )
        with self._lock, self._connect() as conn:
            return len(self._authorized_rows_sync(conn, empty_ctx))

    async def hybrid_rrf_search(
        self,
        ctx: AccessContext,
        query: str,
        query_vec: list[float],
        top_k: int,
        rrf_k: int,
        w_vec: float,
        w_fts: float,
    ) -> tuple[list[ChunkHit], int]:
        with self._lock, self._connect() as conn:
            auth_rows = self._authorized_rows_sync(conn, ctx)
            auth_pool = len(auth_rows)
            if not auth_rows:
                return [], 0

            auth_by_id: dict[str, ChunkRecord] = {}
            vec_scored: list[tuple[ChunkRecord, float]] = []
            for row in auth_rows:
                rec = self._row_to_chunk(row)
                auth_by_id[rec.id] = rec
                emb = json.loads(row["embedding"])
                cos_sim = cosine_similarity(query_vec, emb)
                vec_scored.append((rec, cos_sim))

            vec_scored.sort(key=lambda item: (-item[1], item[0].id))
            vec_items = [(rec, idx + 1, score) for idx, (rec, score) in enumerate(vec_scored[:20])]

            # Lexical FTS5 matching restricted strictly to authorized chunk IDs
            terms = extract_query_terms(query)
            fts_items: list[tuple[ChunkRecord, int, float]] = []
            if terms:
                fts_expr = " OR ".join('"' + t.replace('"', '""') + '"' for t in terms)
                placeholders = ",".join("?" for _ in auth_by_id)
                params = [fts_expr, *auth_by_id.keys()]
                try:
                    fts_rows = conn.execute(
                        f"""
                        SELECT chunk_id, -bm25(tenantrag_chunks_fts) AS rank_score
                        FROM tenantrag_chunks_fts
                        WHERE tenantrag_chunks_fts MATCH ?
                          AND chunk_id IN ({placeholders})
                        ORDER BY bm25(tenantrag_chunks_fts) ASC, chunk_id ASC
                        LIMIT 20
                        """,
                        params,
                    ).fetchall()
                    for idx, frow in enumerate(fts_rows):
                        rec = auth_by_id[frow["chunk_id"]]
                        fts_items.append((rec, idx + 1, max(0.0001, float(frow["rank_score"]))))
                except sqlite3.OperationalError:
                    fts_items = []

            hits = fuse_ranked_lists(
                vec_items=vec_items,
                fts_items=fts_items,
                top_k=top_k,
                rrf_k=rrf_k,
                w_vec=w_vec,
                w_fts=w_fts,
            )
            return hits, auth_pool

    async def shadow_postfilter_trace(
        self,
        tenant_id: str,
        workspace_id: str,
        query_vec: list[float],
        top_k: int,
    ) -> tuple[list[dict[str, Any]], int]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, tenant_id, doc_code, category, clearance_required, allowed_departments, embedding
                FROM tenantrag_chunks
                WHERE tenant_id = ? AND (is_seeded = 1 OR workspace_id = ?)
                """,
                (tenant_id, workspace_id),
            ).fetchall()
            total = len(rows)
            scored: list[tuple[sqlite3.Row, float]] = []
            for row in rows:
                emb = json.loads(row["embedding"])
                scored.append((row, cosine_similarity(query_vec, emb)))
            scored.sort(key=lambda item: (-item[1], item[0]["id"]))
            out = []
            for idx, (row, sim) in enumerate(scored[:top_k]):
                out.append(
                    {
                        "chunk_id": row["id"],
                        "tenant_id": row["tenant_id"],
                        "doc_code": row["doc_code"],
                        "category": row["category"],
                        "clearance_required": int(row["clearance_required"]),
                        "allowed_departments": json.loads(row["allowed_departments"]),
                        "vec_rank": idx + 1,
                        "cosine_similarity": round(sim, 6),
                    }
                )
            return out, total

    async def fetch_chunks_by_ids(
        self,
        ctx: AccessContext,
        chunk_ids: list[str],
    ) -> list[ChunkRecord]:
        if not chunk_ids:
            return []
        with self._lock, self._connect() as conn:
            auth_rows = self._authorized_rows_sync(conn, ctx)
            wanted = set(chunk_ids)
            return [self._row_to_chunk(r) for r in auth_rows if r["id"] in wanted]

    async def list_documents(
        self,
        tenant_id: str,
        workspace_id: str,
    ) -> list[DocumentRecord]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM tenantrag_documents
                WHERE tenant_id = ? AND (is_seeded = 1 OR workspace_id = ?)
                ORDER BY is_seeded DESC, clearance_required ASC, doc_code ASC
                """,
                (tenant_id, workspace_id),
            ).fetchall()
            return [
                DocumentRecord(
                    id=r["id"],
                    tenant_id=r["tenant_id"],
                    workspace_id=r["workspace_id"],
                    doc_code=r["doc_code"],
                    title=r["title"],
                    category=r["category"],
                    department=r["department"],
                    clearance_required=int(r["clearance_required"]),
                    allowed_departments=json.loads(r["allowed_departments"]),
                    source_format=r["source_format"],
                    embedding_model_id=r["embedding_model_id"],
                    chunk_count=int(r["chunk_count"]),
                    is_seeded=bool(r["is_seeded"]),
                    created_at=r["created_at"],
                )
                for r in rows
            ]

    async def ingest_document(
        self,
        workspace_id: str,
        tenant_id: str,
        document: dict[str, Any],
        chunks: list[dict[str, Any]],
    ) -> dict[str, Any]:
        now_iso = datetime.now(UTC).isoformat()
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO tenantrag_documents (
                  id, tenant_id, workspace_id, doc_code, title, category, department,
                  clearance_required, allowed_departments, source_format, embedding_model_id,
                  chunk_count, is_seeded, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?)
                """,
                (
                    document["id"],
                    tenant_id,
                    workspace_id,
                    document["doc_code"],
                    document["title"],
                    document["category"],
                    document["department"],
                    int(document["clearance_required"]),
                    json.dumps(document["allowed_departments"]),
                    document["source_format"],
                    document.get("embedding_model_id", EMBEDDING_MODEL_ID),
                    len(chunks),
                    now_iso,
                ),
            )
            for chunk in chunks:
                vec = chunk["embedding_list"]
                full_text = (
                    f"{chunk['doc_code']} {chunk['doc_title']} "
                    f"{chunk['section_title']} {chunk['content']}"
                )
                conn.execute(
                    """
                    INSERT INTO tenantrag_chunks (
                      id, document_id, tenant_id, workspace_id, doc_code, doc_title,
                      section_title, category, clearance_required, allowed_departments,
                      content, embedding, is_seeded, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?)
                    """,
                    (
                        chunk["id"],
                        document["id"],
                        tenant_id,
                        workspace_id,
                        chunk["doc_code"],
                        chunk["doc_title"],
                        chunk["section_title"],
                        chunk["category"],
                        int(chunk["clearance_required"]),
                        json.dumps(chunk["allowed_departments"]),
                        chunk["content"],
                        json.dumps(vec),
                        now_iso,
                    ),
                )
                conn.execute(
                    "INSERT INTO tenantrag_chunks_fts (chunk_id, text) VALUES (?, ?)",
                    (chunk["id"], full_text),
                )
        return {"document_id": document["id"], "chunks_inserted": len(chunks)}

    async def delete_document(
        self,
        workspace_id: str,
        tenant_id: str,
        document_id: str,
    ) -> bool:
        with self._lock, self._connect() as conn:
            chunk_rows = conn.execute(
                """
                SELECT id FROM tenantrag_chunks
                WHERE document_id = ? AND workspace_id = ? AND tenant_id = ? AND is_seeded = 0
                """,
                (document_id, workspace_id, tenant_id),
            ).fetchall()
            cur = conn.execute(
                """
                DELETE FROM tenantrag_documents
                WHERE id = ? AND workspace_id = ? AND tenant_id = ? AND is_seeded = 0
                """,
                (document_id, workspace_id, tenant_id),
            )
            for crow in chunk_rows:
                conn.execute("DELETE FROM tenantrag_chunks_fts WHERE chunk_id = ?", (crow["id"],))
            return cur.rowcount > 0

    async def record_audit(
        self,
        workspace_id: str,
        tenant_id: str,
        persona_id: str,
        clearance_level: int,
        department: str,
        retrieval_mode: str,
        query_preview: str,
        returned_count: int,
        blocked_count: int,
        starved: bool,
        invariant_ok: bool,
        event_type: str,
        latency_ms: float,
        details: dict[str, Any] | None = None,
    ) -> int:
        now_iso = datetime.now(UTC).isoformat()
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO tenantrag_audit_log (
                  workspace_id, tenant_id, persona_id, clearance_level, department,
                  retrieval_mode, query_preview, returned_count, blocked_count,
                  starved, invariant_ok, event_type, latency_ms, details, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    workspace_id,
                    tenant_id,
                    persona_id,
                    clearance_level,
                    department,
                    retrieval_mode,
                    query_preview[:200],
                    returned_count,
                    blocked_count,
                    1 if starved else 0,
                    1 if invariant_ok else 0,
                    event_type,
                    round(latency_ms, 2),
                    json.dumps(details or {}),
                    now_iso,
                ),
            )
            return int(cur.lastrowid or 0)

    async def get_audit_log(self, workspace_id: str, limit: int = 50) -> list[AuditLogEntry]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM tenantrag_audit_log
                WHERE workspace_id = ?
                ORDER BY id DESC
                LIMIT ?
                """,
                (workspace_id, max(1, min(limit, 200))),
            ).fetchall()
            return [
                AuditLogEntry(
                    id=int(r["id"]),
                    workspace_id=r["workspace_id"],
                    tenant_id=r["tenant_id"],
                    persona_id=r["persona_id"],
                    clearance_level=int(r["clearance_level"]),
                    department=r["department"],
                    retrieval_mode=r["retrieval_mode"],
                    query_preview=r["query_preview"],
                    returned_count=int(r["returned_count"]),
                    blocked_count=int(r["blocked_count"]),
                    starved=bool(r["starved"]),
                    invariant_ok=bool(r["invariant_ok"]),
                    event_type=r["event_type"],
                    latency_ms=float(r["latency_ms"]),
                    details=json.loads(r["details"]),
                    created_at=r["created_at"],
                )
                for r in rows
            ]

    async def check_rate_limit(
        self,
        bucket_key: str,
        limit: int,
        window_seconds: int,
    ) -> tuple[bool, int, str]:
        now = time.time()
        next_reset = now + max(1, window_seconds)
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT request_count, window_reset_ts FROM tenantrag_rate_limits WHERE bucket_key = ?",
                (bucket_key,),
            ).fetchone()
            if row is None or float(row["window_reset_ts"]) <= now:
                count = 1
                reset_ts = next_reset
                conn.execute(
                    """
                    INSERT INTO tenantrag_rate_limits (bucket_key, request_count, window_reset_ts)
                    VALUES (?, ?, ?)
                    ON CONFLICT(bucket_key) DO UPDATE SET request_count=excluded.request_count, window_reset_ts=excluded.window_reset_ts
                    """,
                    (bucket_key, count, reset_ts),
                )
            else:
                count = int(row["request_count"]) + 1
                reset_ts = float(row["window_reset_ts"])
                conn.execute(
                    "UPDATE tenantrag_rate_limits SET request_count = ? WHERE bucket_key = ?",
                    (count, bucket_key),
                )
            reset_iso = datetime.fromtimestamp(reset_ts, tz=UTC).isoformat()
            return (count <= limit), count, reset_iso


class SupabaseStorage:
    """Supabase PostgREST RPC backend using SECURITY INVOKER + pgvector HNSW + tsvector GIN + RLS."""

    backend_name = "supabase_postgres_rls"

    def __init__(self, supabase_url: str, anon_key: str) -> None:
        self.base_url = supabase_url.rstrip("/")
        self.headers = {
            "apikey": anon_key,
            "Authorization": f"Bearer {anon_key}",
            "Content-Type": "application/json",
        }

    async def _rpc(self, fn_name: str, payload: dict[str, Any]) -> Any:
        url = f"{self.base_url}/rest/v1/rpc/{fn_name}"
        async with httpx.AsyncClient(timeout=12.0) as client:
            resp = await client.post(url, headers=self.headers, json=payload)
        if resp.status_code >= 400:
            raise RuntimeError(f"Supabase RPC {fn_name} failed ({resp.status_code}): {resp.text[:300]}")
        if not resp.text:
            return None
        return resp.json()

    async def verify_fail_closed(self) -> int:
        res = await self._rpc("tenantrag_verify_fail_closed", {})
        return int(res or 0)

    async def hybrid_rrf_search(
        self,
        ctx: AccessContext,
        query: str,
        query_vec: list[float],
        top_k: int,
        rrf_k: int,
        w_vec: float,
        w_fts: float,
    ) -> tuple[list[ChunkHit], int]:
        rows = await self._rpc(
            "tenantrag_hybrid_rrf_search",
            {
                "p_tenant_id": ctx.tenant_id,
                "p_workspace_id": ctx.workspace_id,
                "p_clearance": ctx.clearance_level,
                "p_department": ctx.department,
                "p_query_text": query,
                "p_query_embedding": format_pgvector(query_vec),
                "p_top_k": top_k,
                "p_rrf_k": rrf_k,
                "p_w_vec": w_vec,
                "p_w_fts": w_fts,
            },
        )
        hits: list[ChunkHit] = []
        pool_count = 0
        for row in rows or []:
            pool_count = max(pool_count, int(row.get("authorized_pool_count") or 0))
            v_rank = int(row["vec_rank"]) if row.get("vec_rank") is not None else None
            f_rank = int(row["fts_rank"]) if row.get("fts_rank") is not None else None
            hits.append(
                ChunkHit(
                    id=row["id"],
                    document_id=row["document_id"],
                    tenant_id=row["tenant_id"],
                    doc_code=row["doc_code"],
                    chunk_label=chunk_suffix_label(str(row["id"])),
                    doc_title=row["doc_title"],
                    section_title=row["section_title"],
                    category=row["category"],
                    clearance_required=int(row["clearance_required"]),
                    allowed_departments=list(row["allowed_departments"]),
                    content=row["content"],
                    vec_rank=v_rank,
                    cosine_similarity=round(float(row.get("cosine_similarity") or 0.0), 6),
                    fts_rank=f_rank,
                    ts_rank=round(float(row.get("ts_rank") or 0.0), 6),
                    rrf_score=round(float(row.get("rrf_score") or 0.0), 8),
                    rrf_formula=format_rrf_formula(
                        vec_rank=v_rank,
                        fts_rank=f_rank,
                        rrf_k=rrf_k,
                        w_vec=w_vec,
                        w_fts=w_fts,
                    ),
                )
            )
        if not hits:
            # Query authorized pool count accurately when 0 hits matched
            pool_rows = await self._rpc(
                "tenantrag_count_authorized_chunks",
                {
                    "p_tenant_id": ctx.tenant_id,
                    "p_workspace_id": ctx.workspace_id,
                    "p_clearance": ctx.clearance_level,
                    "p_department": ctx.department,
                },
            )
            pool_count = int(pool_rows or 0)
        return hits, pool_count

    async def shadow_postfilter_trace(
        self,
        tenant_id: str,
        workspace_id: str,
        query_vec: list[float],
        top_k: int,
    ) -> tuple[list[dict[str, Any]], int]:
        rows = await self._rpc(
            "tenantrag_shadow_postfilter_trace",
            {
                "p_tenant_id": tenant_id,
                "p_workspace_id": workspace_id,
                "p_query_embedding": format_pgvector(query_vec),
                "p_top_k": top_k,
            },
        )
        total = 0
        out = []
        for row in rows or []:
            total = max(total, int(row.get("total_tenant_chunks") or 0))
            out.append(
                {
                    "chunk_id": row["chunk_id"],
                    "tenant_id": tenant_id,
                    "doc_code": row["doc_code"],
                    "category": row["category"],
                    "clearance_required": int(row["clearance_required"]),
                    "allowed_departments": list(row["allowed_departments"]),
                    "vec_rank": int(row["vec_rank"]),
                    "cosine_similarity": round(float(row.get("cosine_similarity") or 0.0), 6),
                }
            )
        return out, total

    async def fetch_chunks_by_ids(
        self,
        ctx: AccessContext,
        chunk_ids: list[str],
    ) -> list[ChunkRecord]:
        if not chunk_ids:
            return []
        rows = await self._rpc(
            "tenantrag_fetch_chunks_by_ids",
            {
                "p_tenant_id": ctx.tenant_id,
                "p_workspace_id": ctx.workspace_id,
                "p_clearance": ctx.clearance_level,
                "p_department": ctx.department,
                "p_chunk_ids": chunk_ids,
            },
        )
        return [
            ChunkRecord(
                id=row["id"],
                document_id=row["document_id"],
                tenant_id=row["tenant_id"],
                doc_code=row["doc_code"],
                doc_title=row["doc_title"],
                section_title=row["section_title"],
                category=row["category"],
                clearance_required=int(row["clearance_required"]),
                allowed_departments=list(row["allowed_departments"]),
                content=row["content"],
            )
            for row in rows or []
        ]

    async def list_documents(
        self,
        tenant_id: str,
        workspace_id: str,
    ) -> list[DocumentRecord]:
        rows = await self._rpc(
            "tenantrag_list_documents",
            {"p_tenant_id": tenant_id, "p_workspace_id": workspace_id},
        )
        return [
            DocumentRecord(
                id=r["id"],
                tenant_id=r["tenant_id"],
                workspace_id=r.get("workspace_id"),
                doc_code=r["doc_code"],
                title=r["title"],
                category=r["category"],
                department=r["department"],
                clearance_required=int(r["clearance_required"]),
                allowed_departments=list(r["allowed_departments"]),
                source_format=r["source_format"],
                embedding_model_id=r.get("embedding_model_id") or EMBEDDING_MODEL_ID,
                chunk_count=int(r["chunk_count"]),
                is_seeded=bool(r["is_seeded"]),
                created_at=str(r.get("created_at") or ""),
            )
            for r in rows or []
        ]

    async def ingest_document(
        self,
        workspace_id: str,
        tenant_id: str,
        document: dict[str, Any],
        chunks: list[dict[str, Any]],
    ) -> dict[str, Any]:
        pg_chunks = []
        for ch in chunks:
            pg_chunks.append(
                {
                    "id": ch["id"],
                    "doc_code": ch["doc_code"],
                    "doc_title": ch["doc_title"],
                    "section_title": ch["section_title"],
                    "category": ch["category"],
                    "clearance_required": int(ch["clearance_required"]),
                    "allowed_departments": ch["allowed_departments"],
                    "content": ch["content"],
                    "embedding": format_pgvector(ch["embedding_list"]),
                }
            )
        return await self._rpc(
            "tenantrag_ingest_document",
            {
                "p_workspace_id": workspace_id,
                "p_tenant_id": tenant_id,
                "p_document": document,
                "p_chunks": pg_chunks,
            },
        )

    async def delete_document(
        self,
        workspace_id: str,
        tenant_id: str,
        document_id: str,
    ) -> bool:
        res = await self._rpc(
            "tenantrag_delete_document",
            {
                "p_workspace_id": workspace_id,
                "p_tenant_id": tenant_id,
                "p_document_id": document_id,
            },
        )
        return bool(res)

    async def record_audit(
        self,
        workspace_id: str,
        tenant_id: str,
        persona_id: str,
        clearance_level: int,
        department: str,
        retrieval_mode: str,
        query_preview: str,
        returned_count: int,
        blocked_count: int,
        starved: bool,
        invariant_ok: bool,
        event_type: str,
        latency_ms: float,
        details: dict[str, Any] | None = None,
    ) -> int:
        res = await self._rpc(
            "tenantrag_record_audit",
            {
                "p_workspace_id": workspace_id,
                "p_tenant_id": tenant_id,
                "p_persona_id": persona_id,
                "p_clearance_level": clearance_level,
                "p_department": department,
                "p_retrieval_mode": retrieval_mode,
                "p_query_preview": query_preview[:200],
                "p_returned_count": returned_count,
                "p_blocked_count": blocked_count,
                "p_starved": starved,
                "p_invariant_ok": invariant_ok,
                "p_event_type": event_type,
                "p_latency_ms": round(latency_ms, 2),
                "p_details": details or {},
            },
        )
        return int(res or 0)

    async def get_audit_log(self, workspace_id: str, limit: int = 50) -> list[AuditLogEntry]:
        rows = await self._rpc(
            "tenantrag_get_audit_log",
            {"p_workspace_id": workspace_id, "p_limit": max(1, min(limit, 200))},
        )
        return [
            AuditLogEntry(
                id=int(r["id"]),
                workspace_id=r["workspace_id"],
                tenant_id=r["tenant_id"],
                persona_id=r["persona_id"],
                clearance_level=int(r["clearance_level"]),
                department=r["department"],
                retrieval_mode=r["retrieval_mode"],
                query_preview=r["query_preview"],
                returned_count=int(r["returned_count"]),
                blocked_count=int(r["blocked_count"]),
                starved=bool(r["starved"]),
                invariant_ok=bool(r["invariant_ok"]),
                event_type=r["event_type"],
                latency_ms=float(r["latency_ms"]),
                details=r.get("details") or {},
                created_at=str(r.get("created_at") or ""),
            )
            for r in rows or []
        ]

    async def check_rate_limit(
        self,
        bucket_key: str,
        limit: int,
        window_seconds: int,
    ) -> tuple[bool, int, str]:
        rows = await self._rpc(
            "tenantrag_check_rate_limit",
            {
                "p_bucket_key": bucket_key,
                "p_limit": limit,
                "p_window_seconds": window_seconds,
            },
        )
        if not rows:
            return True, 1, (datetime.now(UTC) + timedelta(seconds=window_seconds)).isoformat()
        row = rows[0]
        return bool(row["allowed"]), int(row["current_count"]), str(row["reset_at"])
