# Architecture

`tenantrag` is a multi-tenant retrieval gateway built with a Next.js 15 frontend (`src/`) and a Python 3.12 FastAPI backend (`tenantrag/`, exposed via `api/index.py` on Vercel). It supports two storage backends with matching retrieval semantics: Supabase PostgreSQL (`pgvector` HNSW + `tsvector` GIN + Row-Level Security) for deployed environments, and local SQLite WAL for offline development and automated tests.

## Request lifecycle

1. The browser sends a query, active persona ID (`intern`, `sales`, `hr`, `cfo`), retrieval mode (`hardened_rls_rrf` or `unsafe_postfilter`), and optional ranking weights to `/api/query`.
2. FastAPI resolves the persona on the server into an immutable `AccessContext` (`tenant_id`, `department`, `clearance_level`, `workspace_id`). Explicit `X-Workspace-Id` headers take precedence over the `tenantrag_ws` cookie. Client headers cannot override clearance or tenant boundaries. Custom uploads are capped at `20` documents per workspace with case-insensitive `doc_code` uniqueness (`409 Conflict`).
3. `tenantrag/embeddings.py` generates a deterministic L2-normalized 384-dimensional vector (`tenantrag-det-384-v1`) so query and document vectors always share the same embedding space.
4. Storage executes either:
   - **Hardened RLS Hybrid RRF:** sets transaction-local `app.tenant_id`, `app.workspace_id`, `app.clearance`, and `app.department`, lets PostgreSQL RLS filter `tenantrag_chunks` before scanning, then runs two CTEs (`vec_matches` via `pgvector` HNSW cosine distance and `fts_matches` via `tsvector` GIN `to_tsquery('simple', sanitized_or_terms)` with filler stop words removed) and fuses them with Reciprocal Rank Fusion (`k = 60`).
   - **Unsafe Post-Filter Demo:** queries `tenantrag_chunk_shadow_index` (vector-only metadata, zero policy body text) for global top-K slots inside the tenant, then filters unauthorized entries out in Python and scores survivors with the unweighted `naive vector-only` baseline (`1.0 / (k + vec_rank)`). This reproduces real `LIMIT K` starvation and records redacted slot positions (`demo metadata`) without exposing unauthorized text.
5. `tenantrag/acl_guard.py` asserts deterministically that every returned citation matches `tenant_id`, `clearance_required <= access_context.clearance_level`, and `allowed_departments`. Any mismatch raises `500 SECURITY_ACL_INVARIANT_FAILED`, drops the payload, records an audit event, and dispatches an optional anti-SSRF-guarded webhook alert.
6. `tenantrag/ai_client.py` synthesizes a grounded answer with verbatim citations using Gemini (when configured and within rate limits) or a deterministic verbatim synthesizer fallback.

## Storage isolation and security boundaries

| Table | Purpose | RLS scope |
| --- | --- | --- |
| `tenantrag_workspaces` | Visitor workspace registry | `app.workspace_id` |
| `tenantrag_documents` | Document catalog metadata (no body text) | `app.tenant_id` + seeded or `app.workspace_id` |
| `tenantrag_chunks` | Policy body text, `tsvector`, `vector(384)` | Fail-closed: `app.tenant_id`, `app.clearance`, `app.department`, workspace |
| `tenantrag_chunk_shadow_index` | Zero-text vector metadata for post-filter demo | `app.tenant_id` + seeded or `app.workspace_id` |
| `tenantrag_audit_log` | Query and leak-suite audit trail | `app.workspace_id` |
| `tenantrag_rate_limits` | Per-IP and global AI synthesis rate windows | `app.rate_bucket` |

All RPC functions use `SECURITY INVOKER` with an explicit `SET search_path = public, extensions`. No `SECURITY DEFINER` function exists in the `public` schema.

## Production caveat on shadow vectors

The demo includes `tenantrag_chunk_shadow_index` solely to visualize how naive top-K vector scans crowd out eligible rows for lower-clearance users. Production systems should avoid storing cross-clearance embeddings in any table readable by lower-clearance roles because vector inversion attacks can approximate text from embeddings.
