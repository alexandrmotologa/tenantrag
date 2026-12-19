# `tenantrag`: Architecture, Engineering and Vercel Deployment Master Plan

> Multi-tenant RBAC & PostgreSQL Row-Level Security (RLS) hybrid RAG gateway combining `pgvector` semantic similarity and `tsvector` lexical search via Reciprocal Rank Fusion (RRF).
> Target positioning: Applied AI & Security Engineer, PostgreSQL / pgvector Architect, Full-Stack Python + Next.js Developer.
> Ecosystem synergy: Solves **B2B GDPR permission isolation and pre-filtered `pgvector + tsvector` hybrid search**, maintaining 0% overlap with [searchcraft](https://github.com/alexandrmotologa/searchcraft) (embedded SQLite FTS5 widget), [guardmesh](https://github.com/alexandrmotologa/guardmesh) (HTTP PII proxy), and [ragdoctor](https://github.com/alexandrmotologa/ragdoctor) (offline knowledge-rot auditor).

## 1. Executive Summary and Strategic Positioning

### 1.1 Real-World Business Problem
When an enterprise SaaS startup ingests company HR policies, board minutes, customer contracts, and public docs into a shared vector store, standard RAG architectures break down on access control:
1. **Cross-role data leakage:** Naive vector search ranks top-k chunks purely by semantic similarity (`embedding <=> query`), pulling confidential CFO compensation decks or HR disciplinary notes into an Intern's or Sales Rep's prompt context.
2. **Post-filter `top-K` starvation:** Developers who try fetching `LIMIT 5` from `pgvector` first and filtering by `allowed_roles` afterward in Python end up discarding 4 or all 5 rows, leaving the LLM with `0` context even though eligible documents exist in the database.
3. **Pure semantic search misses exact IDs/terms:** Searching purely by embedding misses exact tax codes (`§ 14 UStG`), internal error codes, or SKU identifiers unless paired with PostgreSQL full-text search (`tsvector`).

### 1.2 Ecosystem Positioning (0% Overlap)
Positioned against related retrieval, database, and security repositories with zero functional duplication:
- [searchcraft](https://github.com/alexandrmotologa/searchcraft): Embedded single-binary SQLite FTS5 + vector search widget with no multi-tenant RBAC, no Postgres RLS, and no permission-leak comparisons.
- [guardmesh](https://github.com/alexandrmotologa/guardmesh): Go reverse proxy that masks PII and classifies EU AI Act risk levels; it does not run vector/FTS retrieval.
- [ragdoctor](https://github.com/alexandrmotologa/ragdoctor): Offline knowledge-base contradiction detector, dead-chunk coverage analyzer, and A/B chunking simulator.
- [ragfuzz](https://github.com/alexandrmotologa/ragfuzz): Go adversarial fuzzer and semantic stress-tester for RAG pipelines.
- [sqlrag](https://github.com/alexandrmotologa/sqlrag): Dual-plane query router combining `sqlglot` AST-verified read-only SQL with entity-scoped `pgvector` RAG across accounts, invoices, and incidents.
- [temporag](https://github.com/alexandrmotologa/temporag): Bi-temporal versioned RAG using `tstzrange`/`daterange` + `GiST` time-travel retrieval and policy diffs.
- [vectorgate](https://github.com/alexandrmotologa/vectorgate) / [vectorsync](https://github.com/alexandrmotologa/vectorsync): Semantic LLM caching reverse proxy and CDC content-hash delta deduplication pipeline.
- [embdb](https://github.com/alexandrmotologa/embdb) / [hnswprobe](https://github.com/alexandrmotologa/hnswprobe) / [multihop](https://github.com/alexandrmotologa/multihop) / [chunkcraft](https://github.com/alexandrmotologa/chunkcraft): Embedded Go HNSW+BM25 DB, HNSW index decay profiler, SQLite multi-hop retriever, and chunking benchmark studio.
- [authlens](https://github.com/alexandrmotologa/authlens) / [pg-lockguard](https://github.com/alexandrmotologa/pg-lockguard) / [queryproof](https://github.com/alexandrmotologa/queryproof) / [needlescope](https://github.com/alexandrmotologa/needlescope) / [poisonprobe](https://github.com/alexandrmotologa/poisonprobe): Local OIDC/JWT inspector, PostgreSQL DDL lock linter, Text-to-SQL falsifier, long-context attention profiler, and fine-tuning dataset poisoning auditor.
- `tenantrag` (this project): Implements **security-by-design multi-tenant RAG inside PostgreSQL**. It combines **PostgreSQL `pgvector` (`HNSW`) + `tsvector` (`GIN`)** via **Single-Transaction CTE Reciprocal Rank Fusion (RRF)** protected by **Row-Level Security (`RLS`) + Pre-Filtered ACLs** in Python 3.12 (`FastAPI`) + Next.js 15. It includes an interactive **Live Security Comparison Toggle (`Unsafe Post-Filter Demo` vs. `RLS Pre-Filtered Hybrid RRF`)** across 4 employee personas (`Intern L1`, `Sales Lead L2`, `HR Manager L3`, `CFO L4`), cross-tenant isolation (`acme-corp-demo` vs. `globex-demo`), and an automated 12-assertion leak test suite.

### 1.3 Portfolio, GitHub and LinkedIn Positioning
- GitHub metadata coupling (14 topics across 4 dimensions):
  - Primary Domain: `rag-security`, `multi-tenant`, `pgvector`, `gdpr-compliance`
  - Protocols / Formats: `postgresql-rls`, `hybrid-search`, `tsvector`, `json-schema`
  - Engineering Patterns: `reciprocal-rank-fusion`, `pre-filtering`, `access-control`
  - Stack / Category: `python`, `fastapi`, `nextjs`
- 90-second demo hook: Ask *"What are our Q4 salary bonus rules and executive severance terms?"* as **`Intern L1`** under **Unsafe Post-Filter Demo** mode (see `0` chunks survive `LIMIT 5` starvation because restricted L3/L4 chunks occupy the top vector slots), switch immediately to **RLS Pre-Filtered Hybrid RRF** (see Postgres restrict candidate scanning to authorized tiers *before* computing RRF fusion and return safe grounded answers), then switch persona to **`CFO L4`** and see `executive_comp` and `board_minutes` chunks appear with the exact SQL `RLS` predicate.

## 2. System Architecture

```
+-----------------------------------------------------------------------+
|          Next.js Multi-Tenant RBAC Console (src/app/)                 |
|   Persona Switcher (Intern | Sales | HR | CFO) + Mode Toggle          |
+-----------------------------------------------------------------------+
                                   |
                         REST JSON + Verified Role Context
                                   v
+-----------------------------------------------------------------------+
|          Python 3.12 FastAPI Hybrid RAG Gateway (tenantrag/)          |
|                                                                       |
|  +-----------------------------+     +-----------------------------+  |
|  | Role & Clearance Enforcer   |---->| Pre-Filter vs Post-Filter   |  |
|  | - Maps persona -> tenantId, |     | Execution Engine            |  |
|  |   department, clearanceLvl  |     | - Naive: vector LIMIT K ->  |  |
|  | - Sets PostgreSQL session   |     |   filter in app (starves!)  |  |
|  |   `SET LOCAL app.role = ..` |     | - Hardened: CTE RLS + WHERE |  |
|  +-----------------------------+     +-----------------------------+  |
|                                                    |                  |
|                                                    v                  |
|  +-----------------------------------------------------------------+  |
|  |     PostgreSQL Hybrid RRF Fusion (`pgvector` + `tsvector`)      |  |
|  |  - Semantic rank (pgvector <=>) + Lexical rank (ts_rank_cd)     |  |
|  |  - RRF = 1/(k + rank_vec) + 1/(k + rank_bm25), k=60             |  |
|  +-----------------------------------------------------------------+  |
+-------------------------------------|---------------------------------+
                                      |
                                      v
+-----------------------------------------------------------------------+
|     Supabase Postgres (`tenantrag_*` w/ RLS Policies, HNSW & GIN)     |
+-----------------------------------------------------------------------+
```

## 3. Mathematical, Algorithmic and Security Rules

### 3.1 Single-Query Hybrid RRF Formula (PostgreSQL CTE)
Inside one parameterized PostgreSQL transaction protected by RLS (`tenant_id = current_setting('app.tenant_id')` AND `clearance_required <= current_setting('app.clearance')::int`):
- **Semantic CTE (`vec_matches`):** Top 20 authorized chunks ranked by `1 - (embedding <=> $queryVec)` via `HNSW` index (`vector_cosine_ops`).
- **Lexical CTE (`fts_matches`):** Top 20 authorized chunks ranked by `ts_rank_cd(fts_tokens, plainto_tsquery('simple', $query))` via `GIN` index (`to_tsvector`).
- **Reciprocal Rank Fusion (`RRF`, $k = 60$):**
  $$\text{RRF}(c) = \frac{w_{\text{vec}}}{60 + r_{\text{vec}}(c)} + \frac{w_{\text{fts}}}{60 + r_{\text{fts}}(c)}$$
  Top `LIMIT 5` fused chunks pass cleanly to answer synthesis, preserving full `top-5` density **after** authorization without ever dropping below `K` due to unauthorized candidates crowding the top ranks.

### 3.2 Redaction & Anti-Leak Invariant
- Server response asserts deterministically prior to returning JSON to the client that every chunk in `citations[]` satisfies `chunk.clearanceRequired <= activePersona.clearanceLevel` AND `(chunk.allowedDepartments.includes("ALL") || chunk.allowedDepartments.includes(activePersona.department))`. Any violation aborts the response (`500 SECURITY_ACL_INVARIANT_FAILED`) and records an audit alert.

### 3.3 Security & Cost Guardrails
- Query input capped at `600` chars; uploaded company policy docs (`MD/TXT/JSON`) capped at `4 MB` / `20,000` chars; binary/null-byte payloads rejected.
- Supabase rate limiting (`tenantrag_rate_limits`: 8 AI synthesis requests per 2 minutes per hashed IP, 35/day per IP, 150/day global cap) with deterministic verbatim answer synthesis fallback when exhausted or when `GEMINI_API_KEY` is absent.
- Anti-SSRF protection on optional security alert webhook (`TENANTRAG_WEBHOOK_URL`): HTTPS public URLs only, DNS resolution check rejecting private, loopback, link-local, multicast, reserved, and cloud metadata IPs, redirects disabled, optional HMAC-SHA256 signature (`X-TenantRAG-Signature`).

### 3.4 Edge Cases and Hardening Specifications
1. **Zero `SECURITY DEFINER` Exposure & Shadow Starvation Index**: `tenantrag_chunks` holds policy body text behind strict fail-closed RLS (`tenant_id`, `clearance_required <= app.clearance`, `allowed_departments`). A direct query without transaction-local `app.*` GUCs returns `0` rows. To reproduce genuine `LIMIT K` post-filter starvation without weakening RLS or exposing `SECURITY DEFINER` functions in `public`, a separate `tenantrag_chunk_shadow_index` table stores zero text content (only `chunk_id`, `tenant_id`, `doc_code`, `category`, `clearance_required`, `allowed_departments`, `embedding`) for redacted slot telemetry. Production systems should avoid cross-clearance shadow embeddings because embeddings can leak information under inversion attacks.
2. **Embedding Space Alignment Invariant**: Every index declares a single `embedding_model_id` (`tenantrag-det-384-v1`), a pure-Python L2-normalized 384-dimensional vector combining domain concept axes, signed word unigram/bigram hashing, and character 3-gram/4-gram hashing. Mixing two embedding models in one HNSW index corrupts cosine distances, so queries and indexed chunks always share the same vector generator.
3. **Lexical-Only, Semantic-Only, and Empty Matches**: PostgreSQL `tsvector` uses the `'simple'` text-search configuration so exact tax codes (`§ 14 UStG`), SKU IDs (`SKU-ENT-900`), and error codes (`ERR-4092`) are never mangled by stemming. When a chunk appears in only one CTE (`vec_matches` or `fts_matches`), the missing rank contributes `0` (never `NaN` or division by zero).
4. **Cross-Tenant Boundary**: Seeded records include a second tenant (`globex-demo`) so the automated security suite verifies that even `CFO L4` inside `acme-corp-demo` never reads `globex-demo` records.
5. **Safe GUC Casting & Numeric Bounds**: PostgreSQL RLS policies validate `current_setting('app.clearance', true)` against `^[0-9]+$` before casting to `integer`, defaulting to `0` on missing/malformed values. API bounds validate `top_k` in `[1, 10]`, `rrf_k` in `[10, 120]`, and `w_vec` / `w_fts` in `[0.0, 2.0]` with `w_vec + w_fts > 0`.
6. **CSV Formula Neutralization**: `/audit` RFC-4180 CSV exports prefix cells starting with `=`, `+`, `-`, `@`, `\t`, or `\r` with a single quote (`'`).
7. **Workspace Isolation for Uploads**: Shared seeded documents live under `tenant_id = 'acme-corp-demo'` (read-only). User-uploaded documents on `/corpus` bind to the visitor's `workspace_id` cookie (`HttpOnly`, `SameSite=Lax`, `Secure` in production) and stay isolated per session.
8. **Poisoned-Row Invariant Test**: Unit tests and the `/audit` security suite include an intentional synthetic out-of-clearance candidate injection check proving the server-side ACL guard raises `500 SECURITY_ACL_INVARIANT_FAILED`, withholds the response body, and writes an audit alert.

## 4. Core Workflows, Human Gates and UI Routes

1. `/` (**Access-Controlled Hybrid RAG Arena**):
   - Sticky **Persona & Clearance Strip** (`Intern L1`, `Sales Lead L2`, `HR Manager L3`, `CFO L4`) + **Retrieval Mode Switch (`Unsafe Post-Filter Demo` vs. `Hardened RLS Hybrid RRF`)**.
   - Live side-by-side **Retrieval Trace Card** showing:
     1) **Blocked/Excluded Docs Counter** (`X restricted docs bypassed/filtered safely`),
     2) **Vector Rank vs. Lexical `tsvector` Rank vs. RRF Score** per returned chunk,
     3) **Executed PostgreSQL RLS Predicate Viewer** + Grounded Answer with verbatim citations.
2. `/corpus` (**Document Clearance Matrix & Ingestion**):
   - View/filter the seeded enterprise knowledge corpus (`Public Handbook`, `Sales Pricing`, `HR Salary & Leave Rules`, `Board M&A & CFO Comp`) with clearance badges and upload new policy docs assigning `department` + `clearanceLevel`.
3. `/audit` (**Permission Audit Log, Leak Simulation Suite & Exports**):
   - Run an automated **12-Assertion Cross-Role Leak Test** across all 4 personas inside the browser, inspect SQL latency and RRF breakdown, and export the Security Compliance Audit Report (A4 Print / `.md` / RFC-4180 `.csv`).

## 5. UX, Visual Design Identity, Accessibility and Persistence

### 5.1 Differentiated Visual Identity (Anti-Template Rule)
- **Design Genre & Palette:** *Enterprise Zero-Trust Privacy & Vector Matrix* built on Clean Alabaster (`#FAFAFA`) with Deep Security Slate (`#0F172A`), Clearance Emerald (`#059669` for Authorized), Restricted Amber (`#D97706` for Scrubbed/Filtered), and Leak-Alert Crimson (`#E11D48` when Unsafe Post-Filter demo exposes starvation/risk).
- **Typography Pairing:** `Plus Jakarta Sans` clean enterprise headers paired with `Inter` readable policy previews and `JetBrains Mono` (`tabular-nums`) for `RLS` SQL predicates, clearance levels (`L1..L4`), `ts_rank`, cosine scores, and RRF totals.
- **Distinct Home (`/`) Architecture:** Leads immediately with a **Role Clearance Matrix Switcher + Side-by-Side Security Comparison Panel** (`Vector Rank | Lexical Rank | RRF Fusion` + live `PostgreSQL RLS Predicate` strip), completely distinct from a KPI-summary homepage.

### 5.2 Hybrid Vercel Deployment & Persistence
- **Vercel Deployment:** Root Next.js (`src/app/`) frontend + Python 3.12 FastAPI serverless routes (`api/index.py` + `vercel.json` routing `/api/(.*)` -> `/api/index.py`; local dev proxy via `next.config.ts`).
- **Supabase Persistence:** Isolated `tenantrag_*` tables in Supabase Postgres using `pgvector` (`vector(384)`) + `tsvector` generated column + `GIN`/`HNSW` indexes + RLS.
- **Responsive & WCAG 2.1 AA:** Verified live on Vercel across `320px` to `1920px` (`0` overflow, `white-space: nowrap; flex-shrink: 0` on persona pills/controls) + `accesslumens` (`0` Critical/Serious).

## 6. Directory Structure

```text
tenantrag/
├── api/
│   └── index.py                             # Vercel Python FastAPI ASGI entrypoint
├── tenantrag/
│   ├── __init__.py
│   ├── server.py                            # FastAPI routes (/api/health, /api/query, /api/security-suite, /api/ingest)
│   ├── hybrid_rrf.py                        # Pre-filtered RLS CTE (pgvector + tsvector RRF) vs naive post-filter comparator
│   ├── acl_guard.py                         # Persona clearance rules & zero-leak response assertion
│   ├── ai_client.py                         # Gemini Server / BYOK + deterministic verbatim answer synthesizer
│   ├── storage.py                           # Supabase Postgres (pgvector + tsvector + RLS) + SQLite local fallback
│   └── seed.py                              # Multi-clearance enterprise docs (Public, Sales, HR, CFO/Board)
├── src/                                     # Next.js TypeScript frontend
│   ├── app/                                 # /, /corpus, /audit
│   └── components/                          # PersonaBar, RrfBreakdown, RlsSqlViewer, LeakSuiteRunner
├── docs/
│   ├── ARCHITECTURE.md
│   ├── RLS_AND_HYBRID_RRF.md
│   ├── supabase_schema.sql
│   └── images/
├── tests/                                   # pytest (zero-leak across L1..L4, RRF math, starvation reproduction, API)
├── pyproject.toml
├── requirements.txt
├── package.json
├── next.config.ts
├── vercel.json
├── .env.example
├── LICENSE
├── README.md
└── MASTER_PLAN.md
```

## 7. Implementation and Verification Roadmap

1. **Phase 1: Python Hybrid RRF Engine, ACL Enforcer & Zero-Leak Tests (`tenantrag/`, `tests/`)**
   - Build RRF rank fusion, naive-post-filter vs pre-filtered-RLS execution modes, invariant assertion (`clearanceRequired <= userClearance`), deterministic local vector + BM25 fallback, and full `pytest` coverage (`python -m venv .venv`).
2. **Phase 2: Supabase `pgvector + tsvector + RLS` Schema & FastAPI Routes**
   - Create isolated `tenantrag_*` tables with `HNSW`, `GIN tsvector`, and RLS policies in Supabase Postgres; wire `/api/query`, `/api/security-suite`, `/api/ingest`, and rate limits.
3. **Phase 3: Next.js Security Workbench UI (`src/`)**
   - Build responsive Persona Switcher, RRF rank breakdown cards, live PostgreSQL RLS SQL drawer, 12-assertion browser security suite runner, and CSV/A4 audit exports.
4. **Phase 4: Live Vercel Audit, Branding, Media & Release**
   - Verify `pytest`, `tsc --noEmit`, `eslint .`, `next build`, deploy live on Vercel, run Playwright 6-viewport responsive check + `accesslumens`, create logo/screenshots/demo GIF (`docs/images/tenantrag_demo.gif`), and update README.
