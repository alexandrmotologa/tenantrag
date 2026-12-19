# tenantrag

Live deployment: [tenantrag.vercel.app](https://tenantrag.vercel.app)

Multi-tenant RAG gateway combining PostgreSQL Row-Level Security (RLS), `pgvector` HNSW semantic search, and `tsvector` GIN lexical search through Reciprocal Rank Fusion (RRF).

The application contrasts two retrieval paths side by side across four employee personas (`Intern L1`, `Sales Lead L2`, `HR Manager L3`, `CFO L4`):

- **Unsafe Post-Filter Demo:** runs a global top-K vector scan across a tenant before discarding unauthorized slots in Python, showing real `LIMIT K` starvation (`0` to `1` surviving chunks) and redacted risk positions without exposing restricted body text.
- **Hardened RLS Hybrid RRF:** sets transaction-local `app.tenant_id`, `app.workspace_id`, `app.clearance`, and `app.department` before PostgreSQL evaluates RLS policies, then fuses the top 20 authorized vector matches and top 20 authorized lexical matches via RRF (`k = 60`).

## Ecosystem positioning

An audit of the local `B:\workgit` workspace confirms zero functional overlap with neighboring projects:

| Project | Focus | Overlap with `tenantrag` |
| --- | --- | --- |
| `searchcraft` | Embedded SQLite FTS5 and vector command palette widget | None (no multi-tenant RBAC or Postgres RLS) |
| `guardmesh` | Go HTTP reverse proxy for PII masking and EU AI Act checks | None (no vector/lexical hybrid retrieval) |
| `ragdoctor` | Offline KB contradiction, dead-chunk, and chunking auditor | None (static audit, no runtime ACL gateway) |
| `ragfuzz` | Go adversarial RAG fuzzer and stress tester | None (external fuzzing harness) |
| `sqlrag` | Dual-plane `sqlglot` AST SQL router plus entity-scoped RAG | None (relational query routing, no L1..L4 RLS arena) |
| `temporag` | Bi-temporal `tstzrange` versioned RAG and policy diffs | None (time-travel validity, no RBAC isolation) |
| `tenantrag` | Multi-tenant RLS pre-filtered `pgvector + tsvector` RRF gateway | Primary focus of this repository |

## Core features

- **Live retrieval arena (`/`):** sticky persona clearance bar (`Intern L1`, `Sales Lead L2`, `HR Manager L3`, `CFO L4`), retrieval mode switch (`Unsafe Post-Filter Demo` vs. `Hardened RLS Hybrid RRF`), per-chunk `Vector Rank | Lexical Rank | RRF Fusion` breakdown, blocked/starved slot counter, SQL RLS predicate inspector, and grounded verbatim answer synthesis.
- **Document clearance matrix (`/corpus`):** inspect seeded enterprise policies across `acme-corp-demo` (`Public Handbook`, `Sales Pricing`, `HR Salary & Leave`, `Board M&A & CFO Comp`) plus isolated `globex-demo` tenant records, and upload custom `.md`, `.txt`, or `.json` documents (up to 4 MB / 20,000 chars) scoped to the visitor's workspace.
- **Security audit and leak suite (`/audit`):** run an automated 12-assertion cross-role and cross-tenant verification suite, inspect query latencies and audit events, and export reports as A4 print, Markdown (`.md`), or RFC-4180 CSV (`.csv`) with formula-injection protection.
- **Deterministic fallback:** works with or without `GEMINI_API_KEY`. When the key is missing or rate limits trip (8 AI requests per 2 minutes / 35 per day per hashed IP / 150 per day globally), answer synthesis falls back to grounded verbatim citation summaries.

## Architecture and documentation

- [Architecture overview](docs/ARCHITECTURE.md)
- [RLS policies and hybrid RRF math](docs/RLS_AND_HYBRID_RRF.md)
- [Supabase PostgreSQL schema](docs/supabase_schema.sql)
- [Master plan](MASTER_PLAN.md)

## Quick start (local)

Requirements: Python 3.12+ and Node.js 20+. Local mode uses SQLite WAL automatically with zero external database setup.

```bash
# 1. Backend setup
python -m venv .venv
.venv\Scripts\activate  # On Unix: source .venv/bin/activate
pip install -r requirements.txt

# 2. Environment file (optional; defaults to SQLite local mode)
cp .env.example .env

# 3. Start FastAPI backend on port 8000
uvicorn tenantrag.server:app --reload --port 8000
```

In a second terminal:

```bash
# 4. Frontend setup and dev server on port 3000
npm install
npm run dev
```

Open `http://localhost:3000`. Next.js proxies `/api/*` requests to `http://127.0.0.1:8000/api/*` in local development.

## Verification

```bash
# Python tests and lint
pytest -v
ruff check tenantrag api tests

# Frontend typecheck, lint, and production build
npm run typecheck
npm run lint
npm run build
```

## Security controls

- Fail-closed RLS on `public.tenantrag_chunks`: unset `app.*` settings return `0` rows.
- Server-side ACL invariant check asserts tenant, clearance, and department on every citation before HTTP serialization (`500 SECURITY_ACL_INVARIANT_FAILED` on violation).
- Zero `SECURITY DEFINER` functions in `public`; all RPCs run as `SECURITY INVOKER` with `SET search_path = public, extensions`.
- Query length cap of `600` chars, upload caps of `4 MB` and `20,000` chars, binary/null-byte rejection.
- Optional outbound alert webhook (`TENANTRAG_WEBHOOK_URL`) enforces HTTPS public URLs, DNS private/metadata IP blocking (anti-SSRF), disabled redirects, and optional HMAC-SHA256 signing.

## License

MIT. See [LICENSE](LICENSE).
