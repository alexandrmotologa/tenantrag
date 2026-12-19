<p align="center">
  <img src="docs/images/logo.png?raw=true" alt="tenantrag Sentinel Owl Logo" width="130" style="border-radius: 24px;" />
</p>

<h1 align="center">tenantrag</h1>

<p align="center">
  <a href="https://tenantrag.vercel.app"><img src="https://img.shields.io/badge/Live-tenantrag.vercel.app-059669?style=flat-square" alt="Live Demo" /></a>
  <img src="https://img.shields.io/badge/PostgreSQL-RLS%20%2B%20pgvector-0F172A?style=flat-square" alt="PostgreSQL RLS and pgvector" />
  <img src="https://img.shields.io/badge/FastAPI-Python%203.12-0F172A?style=flat-square" alt="FastAPI Python 3.12" />
  <img src="https://img.shields.io/badge/Next.js-15%20%2B%20React%2019-0F172A?style=flat-square" alt="Next.js 15 and React 19" />
  <img src="https://img.shields.io/badge/Leak%20Suite-12%2F12%20Passed-059669?style=flat-square" alt="12/12 Leak Suite Passed" />
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-475569?style=flat-square" alt="MIT License" /></a>
</p>

<p align="center">
  Multi-tenant RAG gateway combining PostgreSQL Row-Level Security (RLS), <code>pgvector</code> HNSW semantic search, and <code>tsvector</code> GIN lexical search through Reciprocal Rank Fusion (RRF).
</p>

---

## Live demo

Live deployment: [tenantrag.vercel.app](https://tenantrag.vercel.app)

<p align="center">
  <img src="docs/images/tenantrag_demo.gif?raw=true" alt="tenantrag animated demo comparing Unsafe Post-Filter starvation, Hardened RLS Hybrid RRF, CFO clearance view, document corpus matrix, and 12-assertion leak suite" width="880" />
</p>

The Sentinel Owl mascot represents the gateway's dual binocular precision (vector plus lexical ranking) behind layered clearance armor (L1 to L4) guarding a hexagonal vault.

The application contrasts two retrieval paths side by side across four employee personas (`Intern L1`, `Sales Lead L2`, `HR Manager L3`, `CFO L4`):

- **Unsafe Post-Filter Demo:** runs a global top-K vector scan across a tenant before discarding unauthorized slots in Python, showing real `LIMIT K` starvation (`0` to `1` surviving chunks) and redacted risk positions (`demo metadata`) without exposing restricted body text. Surviving rows use the unweighted `naive vector-only` baseline (`1.0 / (k + vec_rank)`).
- **Hardened RLS Hybrid RRF:** sets transaction-local `app.tenant_id`, `app.workspace_id`, `app.clearance`, and `app.department` before PostgreSQL evaluates RLS policies, then fuses the top 20 authorized vector matches and top 20 authorized lexical matches via RRF (`k = 60`).

## Screenshots

| Arena: Unsafe Post-Filter (`0/5` survived) | Arena: Hardened RLS Hybrid RRF (`5/5` returned) |
| --- | --- |
| ![Unsafe Post-Filter starvation view showing 5 redacted dropped vector slots](docs/images/tenantrag_arena_unsafe.png?raw=true) | ![Hardened RLS Hybrid RRF view showing 5 authorized chunks with score math and SQL predicate](docs/images/tenantrag_arena_hardened.png?raw=true) |

| Document Clearance Matrix (`/corpus`) | Security Audit & 12-Assertion Leak Suite (`/audit`) |
| --- | --- |
| ![Document clearance matrix showing allowed and locked tiers plus upload form](docs/images/tenantrag_corpus.png?raw=true) | ![Security audit page showing 12/12 passed assertions with 0 leaks and audit log](docs/images/tenantrag_audit.png?raw=true) |

## Ecosystem positioning

`tenantrag` has zero functional overlap with neighboring companion projects:

| Project | Focus | Overlap with `tenantrag` |
| --- | --- | --- |
| [searchcraft](https://github.com/alexandrmotologa/searchcraft) | Embedded SQLite FTS5 and vector command palette widget | None (no multi-tenant RBAC or Postgres RLS) |
| [guardmesh](https://github.com/alexandrmotologa/guardmesh) | Go HTTP reverse proxy for PII masking and EU AI Act checks | None (no vector/lexical hybrid retrieval) |
| [ragdoctor](https://github.com/alexandrmotologa/ragdoctor) | Offline KB contradiction, dead-chunk, and chunking auditor | None (static audit, no runtime ACL gateway) |
| [ragfuzz](https://github.com/alexandrmotologa/ragfuzz) | Go adversarial RAG fuzzer and stress tester | None (external fuzzing harness) |
| [sqlrag](https://github.com/alexandrmotologa/sqlrag) | Dual-plane `sqlglot` AST SQL router plus entity-scoped RAG | None (relational query routing, no L1..L4 RLS arena) |
| [temporag](https://github.com/alexandrmotologa/temporag) | Bi-temporal `tstzrange` versioned RAG and policy diffs | None (time-travel validity, no RBAC isolation) |
| `tenantrag` | Multi-tenant RLS pre-filtered `pgvector + tsvector` RRF gateway | Primary focus of this repository |

## Core features

- **Live retrieval arena (`/`):** sticky persona clearance bar (`Intern L1`, `Sales Lead L2`, `HR Manager L3`, `CFO L4`), retrieval mode switch (`Unsafe Post-Filter Demo` vs. `Hardened RLS Hybrid RRF`), per-chunk `Vector Rank | Lexical Rank | RRF Fusion` breakdown with explicit `score math` formulas and `#c1`/`#c2` chunk suffixes, distinct `pool excluded` vs. `top-K dropped` counters, tunable RRF weights with `w_vec + w_fts > 0` validation (`422` on API), SQL RLS predicate inspector, and grounded verbatim answer synthesis.
- **Document clearance matrix (`/corpus`):** inspect seeded enterprise policies across `acme-corp-demo` (`Public Handbook`, `Sales Pricing`, `HR Salary & Leave`, `Board M&A & CFO Comp`) plus isolated `globex-demo` tenant records, and upload custom `.md`, `.txt`, or `.json` documents (up to `4 MB` / `20,000` chars, `20` custom docs per workspace, case-insensitive unique `doc_code`) with auto-matched `allowed_departments` and filename autofill.
- **Security audit and leak suite (`/audit`):** run an automated 12-assertion cross-role and cross-tenant verification suite (logged under `all roles`), inspect query latencies and `pool`/`drop` audit events, and export reports as `Suite JSON`, `Suite MD`, A4 print, audit Markdown (`.md`), or RFC-4180 CSV (`.csv`) with formula-injection protection.
- **Deterministic fallback:** works with or without `GEMINI_API_KEY`. When the key is missing or rate limits trip (8 AI requests per 2 minutes / 35 per day per hashed IP / 150 per day globally), answer synthesis falls back to grounded verbatim citation summaries preferring distinct document codes.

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

Verified on the live production deployment (`https://tenantrag.vercel.app`):
- Automated test suite: `pytest` 13/13 passed, `ruff` clean, `tsc` + `eslint` + `next build` clean.
- Live leak suite: 12/12 assertions passed (`0` cross-role or cross-tenant leaks).
- Responsive audit across `320px`, `375px`, `768px`, `1024px`, `1440px`, and `1920px` on `/`, `/corpus`, and `/audit`: `0` horizontal overflow, `0` wrapped buttons/tabs/badges.
- AccessLumens accessibility scan (WCAG 2.0/2.1/2.2 A/AA, keyboard, focus, `320px` reflow): `100/100` (`0` Critical, `0` Serious, `0` Moderate, `0` Minor).

## Security controls

- Fail-closed RLS on `public.tenantrag_chunks`: unset `app.*` settings return `0` rows.
- Server-side ACL invariant check asserts tenant, clearance, and department on every citation before HTTP serialization (`500 SECURITY_ACL_INVARIANT_FAILED` on violation).
- Explicit `X-Workspace-Id` headers override stale `tenantrag_ws` cookies; client headers cannot override persona clearance or tenant ID.
- Zero `SECURITY DEFINER` functions in `public`; all RPCs run as `SECURITY INVOKER` with `SET search_path = public, extensions`.
- Query length cap of `600` chars, upload caps of `4 MB`, `20,000` chars, and `20` custom docs per workspace, duplicate `doc_code` rejection (`409`), and binary/null-byte rejection.
- Optional outbound alert webhook (`TENANTRAG_WEBHOOK_URL`) enforces HTTPS public URLs, DNS private/metadata IP blocking (anti-SSRF), disabled redirects, and optional HMAC-SHA256 signing.

## License

MIT. See [LICENSE](LICENSE).
