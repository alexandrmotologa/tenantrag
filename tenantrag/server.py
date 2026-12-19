"""FastAPI gateway for tenantrag."""

from __future__ import annotations

import csv
import hashlib
import io
import secrets
import time
import uuid
from datetime import UTC, datetime
from functools import lru_cache
from typing import Any

from fastapi import FastAPI, File, Form, HTTPException, Query, Request, Response, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, PlainTextResponse

from tenantrag import __version__
from tenantrag.acl_guard import (
    PERSONAS,
    AclInvariantViolationError,
    assert_zero_leak,
    build_access_context,
    build_rls_predicate_sql,
    build_set_local_statements,
    get_persona,
    is_chunk_authorized,
    send_security_alert,
)
from tenantrag.ai_client import synthesize_answer
from tenantrag.chunker import (
    MAX_UPLOAD_BYTES,
    DocumentValidationError,
    chunk_document,
    normalize_document_text,
    parse_document_bytes,
)
from tenantrag.config import Settings, get_settings
from tenantrag.embeddings import embed_text
from tenantrag.hybrid_rrf import chunk_suffix_label, compute_rrf_score, evaluate_shadow_postfilter
from tenantrag.models import (
    DEMO_TENANT_ID,
    EMBEDDING_MODEL_ID,
    AuditLogEntry,
    ChunkHit,
    DocumentRecord,
    HealthResponse,
    IngestRequest,
    ModeComparisonSummary,
    PersonaId,
    PersonaInfo,
    QueryRequest,
    QueryResponse,
    RlsSqlTrace,
    SecuritySuiteResponse,
)
from tenantrag.security_suite import run_security_suite
from tenantrag.storage import SQLiteStorage, StorageBackend, SupabaseStorage

_WORKSPACE_COOKIE = "tenantrag_ws"
MAX_WORKSPACE_DOCS = 20


@lru_cache(maxsize=1)
def _cached_settings() -> Settings:
    return get_settings()


@lru_cache(maxsize=1)
def _cached_storage() -> StorageBackend:
    settings = _cached_settings()
    if settings.use_supabase:
        return SupabaseStorage(settings.supabase_url, settings.supabase_anon_key)
    return SQLiteStorage(settings.sqlite_path)


def create_app(storage_override: StorageBackend | None = None, settings_override: Settings | None = None) -> FastAPI:
    app = FastAPI(
        title="tenantrag API",
        version=__version__,
        description="Multi-tenant RLS hybrid RAG gateway combining pgvector HNSW and tsvector GIN via RRF.",
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
        allow_credentials=True,
        allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "X-Workspace-Id"],
    )

    def get_active_settings() -> Settings:
        return settings_override or _cached_settings()

    def get_active_storage() -> StorageBackend:
        return storage_override or _cached_storage()

    def resolve_workspace_id(request: Request, response: Response) -> str:
        # Prefer explicit X-Workspace-Id header so API clients are not shadowed by a stale cookie jar
        header_raw = request.headers.get("X-Workspace-Id", "")
        cookie_raw = request.cookies.get(_WORKSPACE_COOKIE, "")
        for candidate in (header_raw, cookie_raw):
            cleaned = "".join(ch for ch in candidate if ch.isalnum() or ch in {"_", "-"})[:48]
            if len(cleaned) >= 12:
                return cleaned
        new_id = f"ws_{secrets.token_hex(12)}"
        settings = get_active_settings()
        response.set_cookie(
            key=_WORKSPACE_COOKIE,
            value=new_id,
            max_age=60 * 60 * 24 * 30,
            httponly=True,
            samesite="lax",
            secure=settings.is_production,
        )
        return new_id

    def hash_client_ip(request: Request, salt: str) -> str:
        forwarded = request.headers.get("x-forwarded-for", "")
        ip = forwarded.split(",")[0].strip() if forwarded else (request.client.host if request.client else "unknown")
        return hashlib.sha256(f"{salt}:{ip}".encode()).hexdigest()[:24]

    async def check_ai_rate_limits(storage: StorageBackend, request: Request, settings: Settings) -> bool:
        ip_hash = hash_client_ip(request, settings.ip_salt)
        ok_burst, _, _ = await storage.check_rate_limit(f"tenantrag:ai:2m:{ip_hash}", 8, 120)
        if not ok_burst:
            return False
        ok_day, _, _ = await storage.check_rate_limit(f"tenantrag:ai:day:{ip_hash}", 35, 86400)
        if not ok_day:
            return False
        ok_global, _, _ = await storage.check_rate_limit("tenantrag:ai:global:day", 150, 86400)
        return ok_global

    def _csv_safe(value: Any) -> str:
        text = str(value)
        if text and text[0] in {"=", "+", "-", "@", "\t", "\r"}:
            return "'" + text
        return text

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        resp = await call_next(request)
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["X-Frame-Options"] = "DENY"
        resp.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        return resp

    @app.get("/api/health", response_model=HealthResponse)
    async def health() -> HealthResponse:
        settings = get_active_settings()
        storage = get_active_storage()
        fail_closed_rows = await storage.verify_fail_closed()
        return HealthResponse(
            status="ok",
            version=__version__,
            storage_backend=storage.backend_name,
            ai_enabled=bool(settings.gemini_api_key),
            webhook_configured=bool(settings.webhook_url),
            rls_fail_closed_rows=fail_closed_rows,
        )

    @app.get("/api/personas", response_model=list[PersonaInfo])
    async def list_personas() -> list[PersonaInfo]:
        return list(PERSONAS.values())

    @app.post("/api/query", response_model=QueryResponse)
    async def run_query(
        payload: QueryRequest,
        request: Request,
        response: Response,
    ) -> QueryResponse | JSONResponse:
        t0 = time.perf_counter()
        settings = get_active_settings()
        storage = get_active_storage()
        workspace_id = resolve_workspace_id(request, response)
        persona = get_persona(payload.persona_id)
        ctx = build_access_context(payload.persona_id, workspace_id)
        query_vec = embed_text(payload.query)

        # Always compute RLS pre-filtered hybrid RRF for pool count & side-by-side comparison
        rls_hits, auth_pool = await storage.hybrid_rrf_search(
            ctx=ctx,
            query=payload.query,
            query_vec=query_vec,
            top_k=payload.top_k,
            rrf_k=payload.rrf_k,
            w_vec=payload.w_vec,
            w_fts=payload.w_fts,
        )

        # Compute shadow top-K post-filter trace (zero body text from restricted docs)
        shadow_top_k, total_tenant_chunks = await storage.shadow_postfilter_trace(
            tenant_id=ctx.tenant_id,
            workspace_id=workspace_id,
            query_vec=query_vec,
            top_k=payload.top_k,
        )
        survived_shadow, dropped_candidates = evaluate_shadow_postfilter(shadow_top_k, ctx)

        comparison = None
        if payload.include_comparison:
            starvation_delta = max(0, len(rls_hits) - len(survived_shadow))
            comparison = ModeComparisonSummary(
                hardened_returned_count=len(rls_hits),
                hardened_authorized_pool=auth_pool,
                postfilter_survived_count=len(survived_shadow),
                postfilter_dropped_count=len(dropped_candidates),
                postfilter_starved=(len(survived_shadow) < min(payload.top_k, auth_pool) and len(dropped_candidates) > 0),
                starvation_delta=starvation_delta,
                top_hardened_codes=[h.doc_code for h in rls_hits],
                top_postfilter_codes=[str(s["doc_code"]) for s in survived_shadow],
            )

        if payload.mode == "hardened_rls_rrf":
            active_hits = rls_hits
            active_dropped = []
            blocked_count = max(0, total_tenant_chunks - auth_pool)
            blocked_metric_kind = "pool_excluded"
            starved = False
            cte_summary = (
                f"WITH vec_matches AS (LIMIT 20 HNSW <=>), fts_matches AS (LIMIT 20 GIN 'simple') "
                f"FULL OUTER JOIN -> RRF(k={payload.rrf_k}, w_vec={payload.w_vec}, w_fts={payload.w_fts}) "
                f"LIMIT {payload.top_k}"
            )
            rls_predicate = build_rls_predicate_sql()
            set_local = build_set_local_statements(ctx)
        else:
            # Unsafe post-filter path: fetch ONLY surviving authorized IDs through RLS for body text
            survived_ids = [str(s["chunk_id"]) for s in survived_shadow]
            survived_records = await storage.fetch_chunks_by_ids(ctx, survived_ids)
            rec_by_id = {rec.id: rec for rec in survived_records}
            active_hits = []
            for row in survived_shadow:
                cid = str(row["chunk_id"])
                rec = rec_by_id.get(cid)
                if rec is None:
                    continue
                v_rank = int(row["vec_rank"])
                active_hits.append(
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
                        vec_rank=v_rank,
                        cosine_similarity=round(float(row["cosine_similarity"]), 6),
                        fts_rank=None,
                        ts_rank=0.0,
                        rrf_score=compute_rrf_score(v_rank, None, payload.rrf_k, 1.0, 0.0),
                        rrf_formula=f"naive vector-only: 1.0/({payload.rrf_k}+{v_rank})",
                    )
                )
            active_dropped = dropped_candidates
            blocked_count = len(active_dropped)
            blocked_metric_kind = "topk_dropped"
            starved = len(active_hits) < min(payload.top_k, auth_pool) and blocked_count > 0
            cte_summary = (
                f"NAIVE: SELECT id, embedding <=> $q FROM tenant_chunks LIMIT {payload.top_k} "
                f"-> Python post-filter discarded {blocked_count}/{payload.top_k} slot(s)"
            )
            rls_predicate = (
                "-- MISSING clearance & department filter BEFORE LIMIT K!\n"
                f"WHERE tenant_id = '{ctx.tenant_id}'\n"
                f"ORDER BY embedding <=> $query_vec LIMIT {payload.top_k};\n"
                "-- Post-filter runs in application memory AFTER top-K truncation."
            )
            set_local = [f"-- Simulated app-layer filter only for {persona.label}"]

        # Mandatory deterministic zero-leak assertion before returning JSON
        try:
            assert_zero_leak(active_hits, ctx)
        except AclInvariantViolationError as exc:
            latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            await storage.record_audit(
                workspace_id=workspace_id,
                tenant_id=ctx.tenant_id,
                persona_id=ctx.persona_id,
                clearance_level=ctx.clearance_level,
                department=ctx.department,
                retrieval_mode=payload.mode,
                query_preview=payload.query,
                returned_count=0,
                blocked_count=len(exc.violations),
                starved=False,
                invariant_ok=False,
                event_type="acl_invariant_violation",
                latency_ms=latency_ms,
                details={"violations": exc.violations},
            )
            if settings.webhook_url:
                await send_security_alert(
                    settings.webhook_url,
                    settings.webhook_hmac_secret,
                    "SECURITY_ACL_INVARIANT_FAILED",
                    {"persona_id": ctx.persona_id, "violations": len(exc.violations)},
                )
            return JSONResponse(
                status_code=500,
                content={
                    "error": exc.code,
                    "message": "Response aborted by server-side ACL invariant guard.",
                },
            )

        rate_limited = False
        allow_ai = payload.use_ai and bool(settings.gemini_api_key) and bool(active_hits)
        if allow_ai:
            allowed_now = await check_ai_rate_limits(storage, request, settings)
            if not allowed_now:
                rate_limited = True
                allow_ai = False

        answer, synthesis_mode = await synthesize_answer(
            query=payload.query,
            persona=persona,
            hits=active_hits,
            blocked_count=blocked_count,
            starved=starved,
            gemini_api_key=settings.gemini_api_key,
            gemini_model=settings.gemini_model,
            allow_ai=allow_ai,
            rate_limited=rate_limited,
        )

        latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        await storage.record_audit(
            workspace_id=workspace_id,
            tenant_id=ctx.tenant_id,
            persona_id=ctx.persona_id,
            clearance_level=ctx.clearance_level,
            department=ctx.department,
            retrieval_mode=payload.mode,
            query_preview=payload.query,
            returned_count=len(active_hits),
            blocked_count=blocked_count,
            starved=starved,
            invariant_ok=True,
            event_type="query",
            latency_ms=latency_ms,
            details={
                "synthesis_mode": synthesis_mode,
                "blocked_metric_kind": blocked_metric_kind,
                "returned_codes": [h.doc_code for h in active_hits],
                "dropped_codes": [d.doc_code for d in active_dropped],
            },
        )

        return QueryResponse(
            query=payload.query,
            persona=persona,
            mode=payload.mode,
            top_k=payload.top_k,
            rrf_k=payload.rrf_k,
            w_vec=payload.w_vec,
            w_fts=payload.w_fts,
            embedding_model_id=EMBEDDING_MODEL_ID,
            answer=answer,
            synthesis_mode=synthesis_mode,  # type: ignore[arg-type]
            citations=active_hits,
            dropped_candidates=active_dropped,
            blocked_count=blocked_count,
            blocked_metric_kind=blocked_metric_kind,  # type: ignore[arg-type]
            starved=starved,
            invariant_ok=True,
            rls_trace=RlsSqlTrace(
                engine=storage.backend_name,
                mode=payload.mode,
                set_local_statements=set_local,
                rls_predicate=rls_predicate,
                cte_summary=cte_summary,
                authorized_pool_count=auth_pool,
                total_tenant_chunks=total_tenant_chunks,
                blocked_pool_count=max(0, total_tenant_chunks - auth_pool),
            ),
            comparison=comparison,
            latency_ms=latency_ms,
            storage_backend=storage.backend_name,
        )

    @app.get("/api/corpus", response_model=list[DocumentRecord])
    async def list_corpus(
        request: Request,
        response: Response,
        persona_id: PersonaId = Query(default="intern"),
    ) -> list[DocumentRecord]:
        storage = get_active_storage()
        workspace_id = resolve_workspace_id(request, response)
        ctx = build_access_context(persona_id, workspace_id)
        docs = await storage.list_documents(DEMO_TENANT_ID, workspace_id)
        out: list[DocumentRecord] = []
        for doc in docs:
            doc.authorized_for_persona = is_chunk_authorized(
                doc.tenant_id, doc.clearance_required, doc.allowed_departments, ctx
            )
            out.append(doc)
        return out

    async def _do_ingest(
        storage: StorageBackend,
        workspace_id: str,
        req: IngestRequest,
    ) -> dict[str, Any]:
        existing_docs = await storage.list_documents(DEMO_TENANT_ID, workspace_id)
        workspace_docs = [d for d in existing_docs if not d.is_seeded]
        if len(workspace_docs) >= MAX_WORKSPACE_DOCS:
            raise HTTPException(
                status_code=409,
                detail=f"Workspace document limit reached ({MAX_WORKSPACE_DOCS} custom documents). Delete an existing upload first.",
            )
        target_code = req.doc_code.upper()
        if any(d.doc_code.upper() == target_code for d in existing_docs):
            raise HTTPException(
                status_code=409,
                detail=f"A document with code '{target_code}' already exists in this workspace.",
            )

        normalized = normalize_document_text(req.content, req.source_format)
        chunks_spec = chunk_document(normalized)
        doc_id = f"doc_usr_{uuid.uuid4().hex[:12]}"
        document = {
            "id": doc_id,
            "tenant_id": DEMO_TENANT_ID,
            "workspace_id": workspace_id,
            "doc_code": req.doc_code.upper(),
            "title": req.title.strip(),
            "category": req.category.strip(),
            "department": req.department.upper(),
            "clearance_required": req.clearance_required,
            "allowed_departments": req.allowed_departments,
            "source_format": req.source_format,
            "embedding_model_id": EMBEDDING_MODEL_ID,
        }
        chunks_payload = []
        for idx, (section_title, content) in enumerate(chunks_spec, start=1):
            full_text = f"{document['doc_code']} {document['title']} {section_title} {content}"
            chunks_payload.append(
                {
                    "id": f"{doc_id}_c{idx}",
                    "doc_code": document["doc_code"],
                    "doc_title": document["title"],
                    "section_title": section_title,
                    "category": document["category"],
                    "clearance_required": document["clearance_required"],
                    "allowed_departments": document["allowed_departments"],
                    "content": content,
                    "embedding_list": embed_text(full_text),
                }
            )
        result = await storage.ingest_document(workspace_id, DEMO_TENANT_ID, document, chunks_payload)
        await storage.record_audit(
            workspace_id=workspace_id,
            tenant_id=DEMO_TENANT_ID,
            persona_id="corpus_admin",
            clearance_level=req.clearance_required,
            department=req.department,
            retrieval_mode="ingest",
            query_preview=f"Ingested {document['doc_code']}: {document['title']}",
            returned_count=len(chunks_payload),
            blocked_count=0,
            starved=False,
            invariant_ok=True,
            event_type="ingest",
            latency_ms=0.0,
            details={"document_id": doc_id, "clearance_required": req.clearance_required},
        )
        return {
            "document_id": result.get("document_id", doc_id),
            "doc_code": document["doc_code"],
            "chunks_inserted": result.get("chunks_inserted", len(chunks_payload)),
            "clearance_required": document["clearance_required"],
            "allowed_departments": document["allowed_departments"],
        }

    @app.post("/api/ingest")
    async def ingest_json(
        payload: IngestRequest,
        request: Request,
        response: Response,
    ) -> dict[str, Any]:
        storage = get_active_storage()
        workspace_id = resolve_workspace_id(request, response)
        try:
            return await _do_ingest(storage, workspace_id, payload)
        except DocumentValidationError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/ingest/upload")
    async def ingest_file(
        request: Request,
        response: Response,
        file: UploadFile = File(...),
        doc_code: str = Form(...),
        title: str = Form(...),
        category: str = Form(...),
        department: str = Form("PUBLIC"),
        clearance_required: int = Form(1),
        allowed_departments: str = Form("ALL"),
    ) -> dict[str, Any]:
        storage = get_active_storage()
        workspace_id = resolve_workspace_id(request, response)
        raw = await file.read(MAX_UPLOAD_BYTES + 1)
        try:
            normalized, fmt = parse_document_bytes(file.filename or "document.txt", raw)
            depts = [d.strip().upper() for d in allowed_departments.split(",") if d.strip()]
            req = IngestRequest(
                doc_code=doc_code.strip(),
                title=title.strip(),
                category=category.strip(),
                department=department.strip(),
                clearance_required=clearance_required,
                allowed_departments=depts or ["ALL"],
                source_format=fmt,
                content=normalized,
            )
            return await _do_ingest(storage, workspace_id, req)
        except (DocumentValidationError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.delete("/api/corpus/{document_id}")
    async def delete_corpus_doc(
        document_id: str,
        request: Request,
        response: Response,
    ) -> dict[str, Any]:
        storage = get_active_storage()
        workspace_id = resolve_workspace_id(request, response)
        deleted = await storage.delete_document(workspace_id, DEMO_TENANT_ID, document_id)
        if not deleted:
            raise HTTPException(status_code=404, detail="Document not found or is a protected seeded record.")
        return {"deleted": True, "document_id": document_id}

    @app.post("/api/security-suite", response_model=SecuritySuiteResponse)
    async def security_suite(request: Request, response: Response) -> SecuritySuiteResponse:
        storage = get_active_storage()
        settings = get_active_settings()
        workspace_id = resolve_workspace_id(request, response)
        result = await run_security_suite(storage, workspace_id)
        if not result.zero_leaks_verified and settings.webhook_url:
            await send_security_alert(
                settings.webhook_url,
                settings.webhook_hmac_secret,
                "LEAK_SUITE_FAILURE",
                {"failed_count": result.failed_count, "total": result.total_assertions},
            )
        return result

    @app.get("/api/audit", response_model=list[AuditLogEntry])
    async def get_audit(
        request: Request,
        response: Response,
        limit: int = Query(default=50, ge=1, le=200),
    ) -> list[AuditLogEntry]:
        storage = get_active_storage()
        workspace_id = resolve_workspace_id(request, response)
        return await storage.get_audit_log(workspace_id, limit=limit)

    @app.get("/api/audit/export")
    async def export_audit(
        request: Request,
        response: Response,
        format: str = Query(default="csv", pattern="^(csv|md)$"),
    ) -> Response:
        storage = get_active_storage()
        workspace_id = resolve_workspace_id(request, response)
        entries = await storage.get_audit_log(workspace_id, limit=200)
        generated_at = datetime.now(UTC).isoformat()

        if format == "csv":
            buf = io.StringIO()
            writer = csv.writer(buf, lineterminator="\r\n")
            writer.writerow(
                [
                    "id",
                    "created_at",
                    "event_type",
                    "persona_id",
                    "clearance_level",
                    "department",
                    "tenant_id",
                    "retrieval_mode",
                    "returned_count",
                    "blocked_count",
                    "starved",
                    "invariant_ok",
                    "latency_ms",
                    "query_preview",
                ]
            )
            for e in entries:
                writer.writerow(
                    [
                        e.id,
                        _csv_safe(e.created_at),
                        _csv_safe(e.event_type),
                        _csv_safe(e.persona_id),
                        e.clearance_level,
                        _csv_safe(e.department),
                        _csv_safe(e.tenant_id),
                        _csv_safe(e.retrieval_mode),
                        e.returned_count,
                        e.blocked_count,
                        e.starved,
                        e.invariant_ok,
                        e.latency_ms,
                        _csv_safe(e.query_preview),
                    ]
                )
            return PlainTextResponse(
                content=buf.getvalue(),
                media_type="text/csv; charset=utf-8",
                headers={
                    "Content-Disposition": 'attachment; filename="tenantrag-audit-report.csv"',
                    "X-Content-Type-Options": "nosniff",
                },
            )

        lines = [
            "# tenantrag Security Compliance Audit Report",
            "",
            f"- Generated at: `{generated_at}`",
            f"- Storage backend: `{storage.backend_name}`",
            f"- Total entries: `{len(entries)}`",
            "",
            "| Time (UTC) | Event | Persona | Mode | Returned | Blocked | Starved | Invariant | Latency (ms) | Query |",
            "| --- | --- | --- | --- | ---: | ---: | --- | --- | ---: | --- |",
        ]
        for e in entries:
            safe_q = e.query_preview.replace("|", "\\|").replace("\n", " ")
            lines.append(
                f"| {e.created_at} | {e.event_type} | {e.persona_id} (L{e.clearance_level}) | "
                f"{e.retrieval_mode} | {e.returned_count} | {e.blocked_count} | "
                f"{'yes' if e.starved else 'no'} | {'ok' if e.invariant_ok else 'failed'} | "
                f"{e.latency_ms:.2f} | {safe_q} |"
            )
        return PlainTextResponse(
            content="\n".join(lines) + "\n",
            media_type="text/markdown; charset=utf-8",
            headers={
                "Content-Disposition": 'attachment; filename="tenantrag-audit-report.md"',
                "X-Content-Type-Options": "nosniff",
            },
        )

    return app


app = create_app()
