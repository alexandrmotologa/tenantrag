# Row-Level Security and Hybrid Reciprocal Rank Fusion

## Why post-filtering fails

A common RAG implementation runs a global nearest-neighbor search (`ORDER BY embedding <=> query LIMIT 5`) and filters out unauthorized rows in application code afterward. Two failures follow:

1. **Data leakage on misconfiguration:** if the application filter misses a department check, omits a tenant predicate, or runs after prompt assembly, restricted documents enter the LLM context.
2. **Top-K starvation:** when a lower-clearance user asks about a topic dominated by executive or HR documents (for example, salary bonuses or severance terms), restricted rows occupy all 5 top vector slots. Removing them afterward leaves `0` chunks even when eligible handbook documents exist in the table.

## Fail-closed PostgreSQL RLS predicate

Every `SELECT` against `public.tenantrag_chunks` is evaluated against the transaction-local session context set inside the RPC transaction:

```sql
USING (
  tenant_id = (SELECT NULLIF(current_setting('app.tenant_id', true), ''))
  AND (
    is_seeded = true
    OR workspace_id = (SELECT NULLIF(current_setting('app.workspace_id', true), ''))
  )
  AND clearance_required <= (
    SELECT CASE
      WHEN current_setting('app.clearance', true) ~ '^[0-9]+$'
      THEN current_setting('app.clearance', true)::integer
      ELSE 0
    END
  )
  AND (
    'ALL' = ANY(allowed_departments)
    OR (SELECT NULLIF(current_setting('app.department', true), '')) = ANY(allowed_departments)
  )
)
```

- Missing or empty `app.*` variables evaluate to `NULL` or `0`, so direct queries without a role context return `0` rows.
- Non-numeric `app.clearance` strings evaluate to `0` instead of raising a cast exception.
- `SELECT` wrappers around `current_setting(...)` allow PostgreSQL to cache the session setting once per statement rather than re-evaluating it per row.

## Hybrid RRF formula

Inside one PostgreSQL transaction after RLS is applied:

- `vec_matches` takes the top 20 authorized chunks ranked by cosine similarity (`1 - (embedding <=> query_vec)`) using the HNSW index (`vector_cosine_ops`).
- `fts_matches` takes the top 20 authorized chunks ranked by `ts_rank_cd(fts_tokens, to_tsquery('simple', sanitized_or_terms))` using the GIN index. Using the `simple` dictionary keeps exact identifiers such as `ERR-4092` and `SKU-ENT-900` intact without English stemming, while dropping filler stop words so natural-language questions retain lexical recall.
- **Tokenizer note (`§` symbol):** the local SQLite FTS5 fallback uses `tokenchars '§_-'`, so `§` stays attached to tokens. PostgreSQL's default `'simple'` parser treats `§` as punctuation and indexes `14` and `ustg` separately. Queries containing `§ 14 UStG` match in both engines, though exact punctuation token boundaries differ.
- `fused` performs a `FULL OUTER JOIN` on `chunk_id` and scores each candidate:

```text
RRF(c) = w_vec / (k + r_vec(c)) + w_fts / (k + r_fts(c))
```

Default parameters are `k = 60`, `w_vec = 1.0`, `w_fts = 1.0`, and `top_k = 5`. If a chunk matches only one branch, the missing branch contributes `0.0`.

- **Zero-weight handling:** the FastAPI gateway rejects `w_vec + w_fts <= 0` with `422 Unprocessable Entity`. As a defensive safeguard for direct database callers, the PostgreSQL RPC clamps invalid all-zero weights back to `w_vec = 1.0, w_fts = 1.0`.
- **Unsafe Post-Filter scoring:** when comparing against naive vector-only post-filtering, surviving rows are scored with the unweighted vector baseline `1.0 / (k + r_vec)` rather than hybrid RRF weights, so setting `w_vec = 0` for the hardened test never zeroes out the baseline comparison.

## Demo metadata disclosure on dropped candidates

In `unsafe_postfilter` mode, restricted rows removed after the global top-K vector scan are exposed in `dropped_candidates` using non-sensitive shadow index metadata only (`doc_code`, `chunk_label`, `category`, `clearance_required`, `allowed_departments`, `vec_rank`, and cosine similarity). No restricted chunk body text is stored in the shadow table or returned to the client.

## Server-side anti-leak invariant

Before returning JSON from `/api/query`, `tenantrag/acl_guard.py` checks every citation independently of SQL:

- `chunk.tenant_id == access_context.tenant_id`
- `chunk.clearance_required <= access_context.clearance_level`
- `"ALL" in chunk.allowed_departments or access_context.department in chunk.allowed_departments`

Any failure aborts the HTTP response with `500 SECURITY_ACL_INVARIANT_FAILED`, withholds chunk text, logs an audit entry, and triggers the optional security webhook.

## Embedding alignment invariant

Every vector in `tenantrag_chunks` is tagged with `embedding_model_id = 'tenantrag-det-384-v1'`, a pure-Python L2-normalized 384-dimensional representation combining concept axes, word unigram/bigram hashing, and character n-grams. Queries use the same generator so SQLite and Supabase `pgvector` produce consistent cosine rankings with zero ML runtime bloat on serverless functions.
