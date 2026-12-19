-- tenantrag isolated schema for Supabase Postgres (testeazycode-apps)
-- Enforces fail-closed Row-Level Security (RLS) with zero SECURITY DEFINER functions.
-- Note: pgvector extension is installed in the `extensions` or `public` schema.

CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA extensions;

-- 1. Visitor workspace registry (isolates user-uploaded docs and audit logs)
CREATE TABLE IF NOT EXISTS public.tenantrag_workspaces (
  id text PRIMARY KEY,
  created_at timestamptz NOT NULL DEFAULT now(),
  last_seen_at timestamptz NOT NULL DEFAULT now()
);

-- 2. Document catalog metadata (no restricted policy body text)
CREATE TABLE IF NOT EXISTS public.tenantrag_documents (
  id text PRIMARY KEY,
  tenant_id text NOT NULL,
  workspace_id text,
  doc_code text NOT NULL,
  title text NOT NULL,
  category text NOT NULL,
  department text NOT NULL,
  clearance_required integer NOT NULL CHECK (clearance_required BETWEEN 1 AND 4),
  allowed_departments text[] NOT NULL,
  source_format text NOT NULL DEFAULT 'md' CHECK (source_format IN ('md', 'txt', 'json')),
  embedding_model_id text NOT NULL DEFAULT 'tenantrag-det-384-v1',
  chunk_count integer NOT NULL DEFAULT 0,
  is_seeded boolean NOT NULL DEFAULT false,
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_tenantrag_docs_tenant_ws
  ON public.tenantrag_documents (tenant_id, workspace_id, clearance_required);

-- 3. Authorized document chunks (strict RLS on body text, pgvector HNSW + tsvector GIN)
CREATE TABLE IF NOT EXISTS public.tenantrag_chunks (
  id text PRIMARY KEY,
  document_id text NOT NULL REFERENCES public.tenantrag_documents(id) ON DELETE CASCADE,
  tenant_id text NOT NULL,
  workspace_id text,
  doc_code text NOT NULL,
  doc_title text NOT NULL,
  section_title text NOT NULL,
  category text NOT NULL,
  clearance_required integer NOT NULL CHECK (clearance_required BETWEEN 1 AND 4),
  allowed_departments text[] NOT NULL,
  content text NOT NULL,
  fts_tokens tsvector GENERATED ALWAYS AS (
    to_tsvector(
      'simple',
      coalesce(doc_code, '') || ' ' ||
      coalesce(doc_title, '') || ' ' ||
      coalesce(section_title, '') || ' ' ||
      coalesce(content, '')
    )
  ) STORED,
  embedding extensions.vector(384) NOT NULL,
  is_seeded boolean NOT NULL DEFAULT false,
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_tenantrag_chunks_hnsw
  ON public.tenantrag_chunks
  USING hnsw (embedding extensions.vector_cosine_ops)
  WITH (m = 16, ef_construction = 64);

CREATE INDEX IF NOT EXISTS idx_tenantrag_chunks_fts_gin
  ON public.tenantrag_chunks
  USING gin (fts_tokens);

CREATE INDEX IF NOT EXISTS idx_tenantrag_chunks_acl
  ON public.tenantrag_chunks (tenant_id, clearance_required, workspace_id);

CREATE INDEX IF NOT EXISTS idx_tenantrag_chunks_depts_gin
  ON public.tenantrag_chunks
  USING gin (allowed_departments);

CREATE INDEX IF NOT EXISTS idx_tenantrag_chunks_doc_id
  ON public.tenantrag_chunks (document_id);

-- 4. Redacted vector-only shadow index for safe LIMIT-K post-filter starvation demos
-- Contains zero policy text. Exists solely so the demo can measure global vector slot crowding
-- without weakening RLS on tenantrag_chunks or introducing SECURITY DEFINER functions.
CREATE TABLE IF NOT EXISTS public.tenantrag_chunk_shadow_index (
  chunk_id text PRIMARY KEY REFERENCES public.tenantrag_chunks(id) ON DELETE CASCADE,
  document_id text NOT NULL REFERENCES public.tenantrag_documents(id) ON DELETE CASCADE,
  tenant_id text NOT NULL,
  workspace_id text,
  doc_code text NOT NULL,
  category text NOT NULL,
  clearance_required integer NOT NULL CHECK (clearance_required BETWEEN 1 AND 4),
  allowed_departments text[] NOT NULL,
  embedding extensions.vector(384) NOT NULL,
  is_seeded boolean NOT NULL DEFAULT false
);

CREATE INDEX IF NOT EXISTS idx_tenantrag_shadow_hnsw
  ON public.tenantrag_chunk_shadow_index
  USING hnsw (embedding extensions.vector_cosine_ops)
  WITH (m = 16, ef_construction = 64);

CREATE INDEX IF NOT EXISTS idx_tenantrag_shadow_tenant_ws
  ON public.tenantrag_chunk_shadow_index (tenant_id, workspace_id);

CREATE INDEX IF NOT EXISTS idx_tenantrag_shadow_doc_id
  ON public.tenantrag_chunk_shadow_index (document_id);

-- 5. Security audit log (scoped by workspace_id)
CREATE TABLE IF NOT EXISTS public.tenantrag_audit_log (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  workspace_id text NOT NULL,
  tenant_id text NOT NULL,
  persona_id text NOT NULL,
  clearance_level integer NOT NULL,
  department text NOT NULL,
  retrieval_mode text NOT NULL,
  query_preview text NOT NULL,
  returned_count integer NOT NULL DEFAULT 0,
  blocked_count integer NOT NULL DEFAULT 0,
  starved boolean NOT NULL DEFAULT false,
  invariant_ok boolean NOT NULL DEFAULT true,
  event_type text NOT NULL,
  latency_ms numeric(10, 2) NOT NULL DEFAULT 0,
  details jsonb NOT NULL DEFAULT '{}'::jsonb,
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_tenantrag_audit_ws_created
  ON public.tenantrag_audit_log (workspace_id, created_at DESC);

-- 6. Rate limiting counters (scoped by bucket_key)
CREATE TABLE IF NOT EXISTS public.tenantrag_rate_limits (
  bucket_key text PRIMARY KEY,
  request_count integer NOT NULL DEFAULT 0,
  window_reset_at timestamptz NOT NULL,
  updated_at timestamptz NOT NULL DEFAULT now()
);

-- Enable Row-Level Security on every table
ALTER TABLE public.tenantrag_workspaces ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.tenantrag_documents ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.tenantrag_chunks ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.tenantrag_chunk_shadow_index ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.tenantrag_audit_log ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.tenantrag_rate_limits ENABLE ROW LEVEL SECURITY;

-- Grants for PostgREST roles (RLS strictly governs row visibility)
GRANT SELECT, INSERT, UPDATE ON public.tenantrag_workspaces TO anon, authenticated;
GRANT SELECT, INSERT, DELETE ON public.tenantrag_documents TO anon, authenticated;
GRANT SELECT, INSERT, DELETE ON public.tenantrag_chunks TO anon, authenticated;
GRANT SELECT, INSERT, DELETE ON public.tenantrag_chunk_shadow_index TO anon, authenticated;
GRANT SELECT, INSERT ON public.tenantrag_audit_log TO anon, authenticated;
GRANT USAGE, SELECT ON SEQUENCE public.tenantrag_audit_log_id_seq TO anon, authenticated;
GRANT SELECT, INSERT, UPDATE ON public.tenantrag_rate_limits TO anon, authenticated;

-- Workspaces policies (scoped strictly to current app.workspace_id)
DROP POLICY IF EXISTS tenantrag_workspaces_select ON public.tenantrag_workspaces;
CREATE POLICY tenantrag_workspaces_select ON public.tenantrag_workspaces
  FOR SELECT TO anon, authenticated
  USING (id = (SELECT NULLIF(current_setting('app.workspace_id', true), '')));

DROP POLICY IF EXISTS tenantrag_workspaces_insert ON public.tenantrag_workspaces;
CREATE POLICY tenantrag_workspaces_insert ON public.tenantrag_workspaces
  FOR INSERT TO anon, authenticated
  WITH CHECK (id = (SELECT NULLIF(current_setting('app.workspace_id', true), '')));

DROP POLICY IF EXISTS tenantrag_workspaces_update ON public.tenantrag_workspaces;
CREATE POLICY tenantrag_workspaces_update ON public.tenantrag_workspaces
  FOR UPDATE TO anon, authenticated
  USING (id = (SELECT NULLIF(current_setting('app.workspace_id', true), '')))
  WITH CHECK (id = (SELECT NULLIF(current_setting('app.workspace_id', true), '')));

-- Documents metadata policies (tenant + workspace isolation; no body content stored here)
DROP POLICY IF EXISTS tenantrag_documents_select ON public.tenantrag_documents;
CREATE POLICY tenantrag_documents_select ON public.tenantrag_documents
  FOR SELECT TO anon, authenticated
  USING (
    tenant_id = (SELECT NULLIF(current_setting('app.tenant_id', true), ''))
    AND (
      is_seeded = true
      OR workspace_id = (SELECT NULLIF(current_setting('app.workspace_id', true), ''))
    )
  );

DROP POLICY IF EXISTS tenantrag_documents_insert ON public.tenantrag_documents;
CREATE POLICY tenantrag_documents_insert ON public.tenantrag_documents
  FOR INSERT TO anon, authenticated
  WITH CHECK (
    is_seeded = false
    AND tenant_id = (SELECT NULLIF(current_setting('app.tenant_id', true), ''))
    AND workspace_id = (SELECT NULLIF(current_setting('app.workspace_id', true), ''))
  );

DROP POLICY IF EXISTS tenantrag_documents_delete ON public.tenantrag_documents;
CREATE POLICY tenantrag_documents_delete ON public.tenantrag_documents
  FOR DELETE TO anon, authenticated
  USING (
    is_seeded = false
    AND tenant_id = (SELECT NULLIF(current_setting('app.tenant_id', true), ''))
    AND workspace_id = (SELECT NULLIF(current_setting('app.workspace_id', true), ''))
  );

-- Chunks policies (FAIL-CLOSED: unset GUCs yield 0 rows)
DROP POLICY IF EXISTS tenantrag_chunks_select ON public.tenantrag_chunks;
CREATE POLICY tenantrag_chunks_select ON public.tenantrag_chunks
  FOR SELECT TO anon, authenticated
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
  );

DROP POLICY IF EXISTS tenantrag_chunks_insert ON public.tenantrag_chunks;
CREATE POLICY tenantrag_chunks_insert ON public.tenantrag_chunks
  FOR INSERT TO anon, authenticated
  WITH CHECK (
    is_seeded = false
    AND tenant_id = (SELECT NULLIF(current_setting('app.tenant_id', true), ''))
    AND workspace_id = (SELECT NULLIF(current_setting('app.workspace_id', true), ''))
  );

DROP POLICY IF EXISTS tenantrag_chunks_delete ON public.tenantrag_chunks;
CREATE POLICY tenantrag_chunks_delete ON public.tenantrag_chunks
  FOR DELETE TO anon, authenticated
  USING (
    is_seeded = false
    AND tenant_id = (SELECT NULLIF(current_setting('app.tenant_id', true), ''))
    AND workspace_id = (SELECT NULLIF(current_setting('app.workspace_id', true), ''))
  );

-- Shadow index policies (tenant + workspace isolation; zero body text)
DROP POLICY IF EXISTS tenantrag_shadow_select ON public.tenantrag_chunk_shadow_index;
CREATE POLICY tenantrag_shadow_select ON public.tenantrag_chunk_shadow_index
  FOR SELECT TO anon, authenticated
  USING (
    tenant_id = (SELECT NULLIF(current_setting('app.tenant_id', true), ''))
    AND (
      is_seeded = true
      OR workspace_id = (SELECT NULLIF(current_setting('app.workspace_id', true), ''))
    )
  );

DROP POLICY IF EXISTS tenantrag_shadow_insert ON public.tenantrag_chunk_shadow_index;
CREATE POLICY tenantrag_shadow_insert ON public.tenantrag_chunk_shadow_index
  FOR INSERT TO anon, authenticated
  WITH CHECK (
    is_seeded = false
    AND tenant_id = (SELECT NULLIF(current_setting('app.tenant_id', true), ''))
    AND workspace_id = (SELECT NULLIF(current_setting('app.workspace_id', true), ''))
  );

DROP POLICY IF EXISTS tenantrag_shadow_delete ON public.tenantrag_chunk_shadow_index;
CREATE POLICY tenantrag_shadow_delete ON public.tenantrag_chunk_shadow_index
  FOR DELETE TO anon, authenticated
  USING (
    is_seeded = false
    AND tenant_id = (SELECT NULLIF(current_setting('app.tenant_id', true), ''))
    AND workspace_id = (SELECT NULLIF(current_setting('app.workspace_id', true), ''))
  );

-- Audit log policies (workspace scoped)
DROP POLICY IF EXISTS tenantrag_audit_select ON public.tenantrag_audit_log;
CREATE POLICY tenantrag_audit_select ON public.tenantrag_audit_log
  FOR SELECT TO anon, authenticated
  USING (workspace_id = (SELECT NULLIF(current_setting('app.workspace_id', true), '')));

DROP POLICY IF EXISTS tenantrag_audit_insert ON public.tenantrag_audit_log;
CREATE POLICY tenantrag_audit_insert ON public.tenantrag_audit_log
  FOR INSERT TO anon, authenticated
  WITH CHECK (workspace_id = (SELECT NULLIF(current_setting('app.workspace_id', true), '')));

-- Rate limits policies (single bucket scoped)
DROP POLICY IF EXISTS tenantrag_rate_select ON public.tenantrag_rate_limits;
CREATE POLICY tenantrag_rate_select ON public.tenantrag_rate_limits
  FOR SELECT TO anon, authenticated
  USING (bucket_key = (SELECT NULLIF(current_setting('app.rate_bucket', true), '')));

DROP POLICY IF EXISTS tenantrag_rate_insert ON public.tenantrag_rate_limits;
CREATE POLICY tenantrag_rate_insert ON public.tenantrag_rate_limits
  FOR INSERT TO anon, authenticated
  WITH CHECK (bucket_key = (SELECT NULLIF(current_setting('app.rate_bucket', true), '')));

DROP POLICY IF EXISTS tenantrag_rate_update ON public.tenantrag_rate_limits;
CREATE POLICY tenantrag_rate_update ON public.tenantrag_rate_limits
  FOR UPDATE TO anon, authenticated
  USING (bucket_key = (SELECT NULLIF(current_setting('app.rate_bucket', true), '')))
  WITH CHECK (bucket_key = (SELECT NULLIF(current_setting('app.rate_bucket', true), '')));

-- =====================================================================
-- SECURITY INVOKER RPC FUNCTIONS (zero SECURITY DEFINER in public)
-- =====================================================================

-- RPC 1: Single-transaction pre-filtered RLS hybrid RRF search
CREATE OR REPLACE FUNCTION public.tenantrag_hybrid_rrf_search(
  p_tenant_id text,
  p_workspace_id text,
  p_clearance integer,
  p_department text,
  p_query_text text,
  p_query_embedding extensions.vector(384),
  p_top_k integer DEFAULT 5,
  p_rrf_k integer DEFAULT 60,
  p_w_vec double precision DEFAULT 1.0,
  p_w_fts double precision DEFAULT 1.0
)
RETURNS TABLE (
  id text,
  document_id text,
  tenant_id text,
  doc_code text,
  doc_title text,
  section_title text,
  category text,
  clearance_required integer,
  allowed_departments text[],
  content text,
  vec_rank integer,
  cosine_similarity double precision,
  fts_rank integer,
  ts_rank double precision,
  rrf_score double precision,
  authorized_pool_count integer
)
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = public, extensions
AS $$
DECLARE
  v_top_k integer := LEAST(GREATEST(coalesce(p_top_k, 5), 1), 10);
  v_rrf_k integer := LEAST(GREATEST(coalesce(p_rrf_k, 60), 10), 120);
  v_w_vec double precision := LEAST(GREATEST(coalesce(p_w_vec, 1.0), 0.0), 2.0);
  v_w_fts double precision := LEAST(GREATEST(coalesce(p_w_fts, 1.0), 0.0), 2.0);
  v_pool_count integer := 0;
  v_tsq tsquery;
  v_tsq_expr text;
BEGIN
  IF (v_w_vec + v_w_fts) <= 0 THEN
    v_w_vec := 1.0;
    v_w_fts := 1.0;
  END IF;

  -- Transaction-local RLS session context (equivalent to SET LOCAL)
  PERFORM set_config('app.tenant_id', coalesce(p_tenant_id, ''), true);
  PERFORM set_config('app.workspace_id', coalesce(p_workspace_id, ''), true);
  PERFORM set_config('app.clearance', LEAST(GREATEST(coalesce(p_clearance, 0), 0), 4)::text, true);
  PERFORM set_config('app.department', upper(coalesce(p_department, '')), true);

  SELECT count(*)::integer INTO v_pool_count FROM public.tenantrag_chunks;

  -- Build safe OR-joined 'simple' tsquery keeping legal codes (§, 14, ustg) and dropping filler words
  SELECT string_agg(tok, ' | ')
  INTO v_tsq_expr
  FROM (
    SELECT DISTINCT m[1] AS tok
    FROM regexp_matches(lower(coalesce(p_query_text, '')), '([a-z0-9]+|§)', 'g') AS m
    WHERE (length(m[1]) >= 2 OR m[1] ~ '^[0-9§]$')
      AND m[1] NOT IN (
        'the', 'and', 'for', 'are', 'but', 'not', 'you', 'all', 'can', 'had', 'her', 'was',
        'one', 'our', 'out', 'has', 'his', 'how', 'man', 'new', 'now', 'old', 'see', 'two',
        'way', 'who', 'did', 'its', 'let', 'put', 'say', 'she', 'too', 'use', 'what', 'when',
        'where', 'which', 'with', 'from', 'that', 'this', 'have', 'does', 'about', 'into',
        'more', 'will', 'your', 'they', 'their', 'there', 'been', 'were', 'would', 'could'
      )
    LIMIT 24
  ) clean_tokens;

  IF v_tsq_expr IS NOT NULL AND length(v_tsq_expr) > 0 THEN
    -- Replace hyphens with & inside lexeme parsing via plainto_tsquery fallback safety
    BEGIN
      v_tsq := to_tsquery('simple', v_tsq_expr);
    EXCEPTION WHEN OTHERS THEN
      v_tsq := plainto_tsquery('simple', coalesce(p_query_text, ''));
    END;
  ELSE
    v_tsq := plainto_tsquery('simple', coalesce(p_query_text, ''));
  END IF;

  RETURN QUERY
  WITH vec_matches AS (
    SELECT
      c.id AS chunk_id,
      row_number() OVER (ORDER BY c.embedding <=> p_query_embedding ASC, c.id ASC)::integer AS r_vec,
      GREATEST(0.0, LEAST(1.0, (1.0 - (c.embedding <=> p_query_embedding))))::double precision AS cos_sim
    FROM public.tenantrag_chunks c
    ORDER BY c.embedding <=> p_query_embedding ASC, c.id ASC
    LIMIT 20
  ),
  fts_matches AS (
    SELECT
      c.id AS chunk_id,
      row_number() OVER (
        ORDER BY ts_rank_cd(c.fts_tokens, v_tsq) DESC, c.id ASC
      )::integer AS r_fts,
      ts_rank_cd(c.fts_tokens, v_tsq)::double precision AS lex_rank
    FROM public.tenantrag_chunks c
    WHERE v_tsq IS NOT NULL
      AND numnode(v_tsq) > 0
      AND c.fts_tokens @@ v_tsq
    ORDER BY ts_rank_cd(c.fts_tokens, v_tsq) DESC, c.id ASC
    LIMIT 20
  ),
  fused AS (
    SELECT
      coalesce(v.chunk_id, f.chunk_id) AS chunk_id,
      v.r_vec,
      coalesce(v.cos_sim, 0.0) AS cos_sim,
      f.r_fts,
      coalesce(f.lex_rank, 0.0) AS lex_rank,
      (
        CASE WHEN v.r_vec IS NOT NULL THEN v_w_vec / (v_rrf_k + v.r_vec)::double precision ELSE 0.0 END +
        CASE WHEN f.r_fts IS NOT NULL THEN v_w_fts / (v_rrf_k + f.r_fts)::double precision ELSE 0.0 END
      ) AS score
    FROM vec_matches v
    FULL OUTER JOIN fts_matches f ON f.chunk_id = v.chunk_id
  )
  SELECT
    c.id,
    c.document_id,
    c.tenant_id,
    c.doc_code,
    c.doc_title,
    c.section_title,
    c.category,
    c.clearance_required,
    c.allowed_departments,
    c.content,
    fu.r_vec AS vec_rank,
    fu.cos_sim AS cosine_similarity,
    fu.r_fts AS fts_rank,
    fu.lex_rank AS ts_rank,
    fu.score AS rrf_score,
    v_pool_count AS authorized_pool_count
  FROM fused fu
  JOIN public.tenantrag_chunks c ON c.id = fu.chunk_id
  ORDER BY fu.score DESC, fu.cos_sim DESC, c.id ASC
  LIMIT v_top_k;
END;
$$;

-- RPC 2: Shadow vector top-K trace (returns ZERO body text; shows post-filter crowding)
CREATE OR REPLACE FUNCTION public.tenantrag_shadow_postfilter_trace(
  p_tenant_id text,
  p_workspace_id text,
  p_query_embedding extensions.vector(384),
  p_top_k integer DEFAULT 5
)
RETURNS TABLE (
  chunk_id text,
  doc_code text,
  category text,
  clearance_required integer,
  allowed_departments text[],
  vec_rank integer,
  cosine_similarity double precision,
  total_tenant_chunks integer
)
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = public, extensions
AS $$
DECLARE
  v_top_k integer := LEAST(GREATEST(coalesce(p_top_k, 5), 1), 10);
  v_total integer := 0;
BEGIN
  PERFORM set_config('app.tenant_id', coalesce(p_tenant_id, ''), true);
  PERFORM set_config('app.workspace_id', coalesce(p_workspace_id, ''), true);

  SELECT count(*)::integer INTO v_total FROM public.tenantrag_chunk_shadow_index;

  RETURN QUERY
  SELECT
    s.chunk_id,
    s.doc_code,
    s.category,
    s.clearance_required,
    s.allowed_departments,
    row_number() OVER (ORDER BY s.embedding <=> p_query_embedding ASC, s.chunk_id ASC)::integer AS vec_rank,
    GREATEST(0.0, LEAST(1.0, (1.0 - (s.embedding <=> p_query_embedding))))::double precision AS cosine_similarity,
    v_total AS total_tenant_chunks
  FROM public.tenantrag_chunk_shadow_index s
  ORDER BY s.embedding <=> p_query_embedding ASC, s.chunk_id ASC
  LIMIT v_top_k;
END;
$$;

-- RPC 3: Fetch authorized chunks by explicit IDs (under strict RLS)
CREATE OR REPLACE FUNCTION public.tenantrag_fetch_chunks_by_ids(
  p_tenant_id text,
  p_workspace_id text,
  p_clearance integer,
  p_department text,
  p_chunk_ids text[]
)
RETURNS TABLE (
  id text,
  document_id text,
  tenant_id text,
  doc_code text,
  doc_title text,
  section_title text,
  category text,
  clearance_required integer,
  allowed_departments text[],
  content text
)
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = public, extensions
AS $$
BEGIN
  PERFORM set_config('app.tenant_id', coalesce(p_tenant_id, ''), true);
  PERFORM set_config('app.workspace_id', coalesce(p_workspace_id, ''), true);
  PERFORM set_config('app.clearance', LEAST(GREATEST(coalesce(p_clearance, 0), 0), 4)::text, true);
  PERFORM set_config('app.department', upper(coalesce(p_department, '')), true);

  RETURN QUERY
  SELECT
    c.id,
    c.document_id,
    c.tenant_id,
    c.doc_code,
    c.doc_title,
    c.section_title,
    c.category,
    c.clearance_required,
    c.allowed_departments,
    c.content
  FROM public.tenantrag_chunks c
  WHERE c.id = ANY(coalesce(p_chunk_ids, ARRAY[]::text[]));
END;
$$;

-- RPC 4: Verify fail-closed RLS returns 0 rows when app.* GUCs are unset
CREATE OR REPLACE FUNCTION public.tenantrag_verify_fail_closed()
RETURNS integer
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = public, extensions
AS $$
DECLARE
  v_count integer := 0;
BEGIN
  PERFORM set_config('app.tenant_id', '', true);
  PERFORM set_config('app.workspace_id', '', true);
  PERFORM set_config('app.clearance', '', true);
  PERFORM set_config('app.department', '', true);

  SELECT count(*)::integer INTO v_count FROM public.tenantrag_chunks;
  RETURN v_count;
END;
$$;

-- RPC 4b: Count authorized chunks under RLS for accurate pool metrics on 0-hit queries
CREATE OR REPLACE FUNCTION public.tenantrag_count_authorized_chunks(
  p_tenant_id text,
  p_workspace_id text,
  p_clearance integer,
  p_department text
)
RETURNS integer
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = public, extensions
AS $$
DECLARE
  v_count integer := 0;
BEGIN
  PERFORM set_config('app.tenant_id', coalesce(p_tenant_id, ''), true);
  PERFORM set_config('app.workspace_id', coalesce(p_workspace_id, ''), true);
  PERFORM set_config('app.clearance', LEAST(GREATEST(coalesce(p_clearance, 0), 0), 4)::text, true);
  PERFORM set_config('app.department', upper(coalesce(p_department, '')), true);

  SELECT count(*)::integer INTO v_count FROM public.tenantrag_chunks;
  RETURN v_count;
END;
$$;

-- RPC 5: List document metadata matrix (shows authorized vs locked badges without body text)
CREATE OR REPLACE FUNCTION public.tenantrag_list_documents(
  p_tenant_id text,
  p_workspace_id text
)
RETURNS TABLE (
  id text,
  tenant_id text,
  workspace_id text,
  doc_code text,
  title text,
  category text,
  department text,
  clearance_required integer,
  allowed_departments text[],
  source_format text,
  embedding_model_id text,
  chunk_count integer,
  is_seeded boolean,
  created_at timestamptz
)
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = public, extensions
AS $$
BEGIN
  PERFORM set_config('app.tenant_id', coalesce(p_tenant_id, ''), true);
  PERFORM set_config('app.workspace_id', coalesce(p_workspace_id, ''), true);

  RETURN QUERY
  SELECT
    d.id,
    d.tenant_id,
    d.workspace_id,
    d.doc_code,
    d.title,
    d.category,
    d.department,
    d.clearance_required,
    d.allowed_departments,
    d.source_format,
    d.embedding_model_id,
    d.chunk_count,
    d.is_seeded,
    d.created_at
  FROM public.tenantrag_documents d
  ORDER BY d.is_seeded DESC, d.clearance_required ASC, d.doc_code ASC;
END;
$$;

-- RPC 6: Ingest custom document + chunks + shadow vectors atomically under workspace scope
CREATE OR REPLACE FUNCTION public.tenantrag_ingest_document(
  p_workspace_id text,
  p_tenant_id text,
  p_document jsonb,
  p_chunks jsonb
)
RETURNS jsonb
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = public, extensions
AS $$
DECLARE
  v_doc_id text := p_document->>'id';
  v_chunk jsonb;
  v_count integer := 0;
  v_depts text[];
BEGIN
  PERFORM set_config('app.workspace_id', coalesce(p_workspace_id, ''), true);
  PERFORM set_config('app.tenant_id', coalesce(p_tenant_id, ''), true);

  INSERT INTO public.tenantrag_workspaces (id, last_seen_at)
  VALUES (p_workspace_id, now())
  ON CONFLICT (id) DO UPDATE SET last_seen_at = now();

  SELECT ARRAY(SELECT jsonb_array_elements_text(p_document->'allowed_departments')) INTO v_depts;

  INSERT INTO public.tenantrag_documents (
    id, tenant_id, workspace_id, doc_code, title, category, department,
    clearance_required, allowed_departments, source_format, embedding_model_id,
    chunk_count, is_seeded
  )
  VALUES (
    v_doc_id,
    p_tenant_id,
    p_workspace_id,
    p_document->>'doc_code',
    p_document->>'title',
    p_document->>'category',
    p_document->>'department',
    (p_document->>'clearance_required')::integer,
    v_depts,
    p_document->>'source_format',
    coalesce(p_document->>'embedding_model_id', 'tenantrag-det-384-v1'),
    jsonb_array_length(p_chunks),
    false
  );

  FOR v_chunk IN SELECT * FROM jsonb_array_elements(p_chunks)
  LOOP
    INSERT INTO public.tenantrag_chunks (
      id, document_id, tenant_id, workspace_id, doc_code, doc_title, section_title,
      category, clearance_required, allowed_departments, content, embedding, is_seeded
    )
    VALUES (
      v_chunk->>'id',
      v_doc_id,
      p_tenant_id,
      p_workspace_id,
      v_chunk->>'doc_code',
      v_chunk->>'doc_title',
      v_chunk->>'section_title',
      v_chunk->>'category',
      (v_chunk->>'clearance_required')::integer,
      ARRAY(SELECT jsonb_array_elements_text(v_chunk->'allowed_departments')),
      v_chunk->>'content',
      (v_chunk->>'embedding')::extensions.vector(384),
      false
    );

    INSERT INTO public.tenantrag_chunk_shadow_index (
      chunk_id, document_id, tenant_id, workspace_id, doc_code, category,
      clearance_required, allowed_departments, embedding, is_seeded
    )
    VALUES (
      v_chunk->>'id',
      v_doc_id,
      p_tenant_id,
      p_workspace_id,
      v_chunk->>'doc_code',
      v_chunk->>'category',
      (v_chunk->>'clearance_required')::integer,
      ARRAY(SELECT jsonb_array_elements_text(v_chunk->'allowed_departments')),
      (v_chunk->>'embedding')::extensions.vector(384),
      false
    );

    v_count := v_count + 1;
  END LOOP;

  RETURN jsonb_build_object('document_id', v_doc_id, 'chunks_inserted', v_count);
END;
$$;

-- RPC 7: Delete custom workspace document
CREATE OR REPLACE FUNCTION public.tenantrag_delete_document(
  p_workspace_id text,
  p_tenant_id text,
  p_document_id text
)
RETURNS boolean
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = public, extensions
AS $$
DECLARE
  v_deleted integer := 0;
BEGIN
  PERFORM set_config('app.workspace_id', coalesce(p_workspace_id, ''), true);
  PERFORM set_config('app.tenant_id', coalesce(p_tenant_id, ''), true);

  DELETE FROM public.tenantrag_documents
  WHERE id = p_document_id AND is_seeded = false;

  GET DIAGNOSTICS v_deleted = ROW_COUNT;
  RETURN v_deleted > 0;
END;
$$;

-- RPC 8: Record & fetch workspace-scoped audit log
CREATE OR REPLACE FUNCTION public.tenantrag_record_audit(
  p_workspace_id text,
  p_tenant_id text,
  p_persona_id text,
  p_clearance_level integer,
  p_department text,
  p_retrieval_mode text,
  p_query_preview text,
  p_returned_count integer,
  p_blocked_count integer,
  p_starved boolean,
  p_invariant_ok boolean,
  p_event_type text,
  p_latency_ms numeric,
  p_details jsonb DEFAULT '{}'::jsonb
)
RETURNS bigint
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = public, extensions
AS $$
DECLARE
  v_id bigint;
BEGIN
  PERFORM set_config('app.workspace_id', coalesce(p_workspace_id, ''), true);

  INSERT INTO public.tenantrag_workspaces (id, last_seen_at)
  VALUES (p_workspace_id, now())
  ON CONFLICT (id) DO UPDATE SET last_seen_at = now();

  INSERT INTO public.tenantrag_audit_log (
    workspace_id, tenant_id, persona_id, clearance_level, department,
    retrieval_mode, query_preview, returned_count, blocked_count,
    starved, invariant_ok, event_type, latency_ms, details
  )
  VALUES (
    p_workspace_id, p_tenant_id, p_persona_id, p_clearance_level, p_department,
    p_retrieval_mode, left(coalesce(p_query_preview, ''), 200), p_returned_count,
    p_blocked_count, p_starved, p_invariant_ok, p_event_type, p_latency_ms,
    coalesce(p_details, '{}'::jsonb)
  )
  RETURNING id INTO v_id;

  RETURN v_id;
END;
$$;

CREATE OR REPLACE FUNCTION public.tenantrag_get_audit_log(
  p_workspace_id text,
  p_limit integer DEFAULT 50
)
RETURNS TABLE (
  id bigint,
  workspace_id text,
  tenant_id text,
  persona_id text,
  clearance_level integer,
  department text,
  retrieval_mode text,
  query_preview text,
  returned_count integer,
  blocked_count integer,
  starved boolean,
  invariant_ok boolean,
  event_type text,
  latency_ms numeric,
  details jsonb,
  created_at timestamptz
)
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = public, extensions
AS $$
BEGIN
  PERFORM set_config('app.workspace_id', coalesce(p_workspace_id, ''), true);

  RETURN QUERY
  SELECT
    a.id, a.workspace_id, a.tenant_id, a.persona_id, a.clearance_level,
    a.department, a.retrieval_mode, a.query_preview, a.returned_count,
    a.blocked_count, a.starved, a.invariant_ok, a.event_type, a.latency_ms,
    a.details, a.created_at
  FROM public.tenantrag_audit_log a
  ORDER BY a.created_at DESC, a.id DESC
  LIMIT LEAST(GREATEST(coalesce(p_limit, 50), 1), 200);
END;
$$;

-- RPC 9: Atomic rate-limit window check
CREATE OR REPLACE FUNCTION public.tenantrag_check_rate_limit(
  p_bucket_key text,
  p_limit integer,
  p_window_seconds integer
)
RETURNS TABLE (
  allowed boolean,
  current_count integer,
  reset_at timestamptz
)
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = public, extensions
AS $$
DECLARE
  v_now timestamptz := now();
  v_next_reset timestamptz := v_now + make_interval(secs => GREATEST(coalesce(p_window_seconds, 60), 1));
  v_count integer;
  v_reset timestamptz;
BEGIN
  PERFORM set_config('app.rate_bucket', coalesce(p_bucket_key, ''), true);

  INSERT INTO public.tenantrag_rate_limits (bucket_key, request_count, window_reset_at, updated_at)
  VALUES (p_bucket_key, 1, v_next_reset, v_now)
  ON CONFLICT (bucket_key) DO UPDATE
  SET
    request_count = CASE
      WHEN public.tenantrag_rate_limits.window_reset_at <= v_now THEN 1
      ELSE public.tenantrag_rate_limits.request_count + 1
    END,
    window_reset_at = CASE
      WHEN public.tenantrag_rate_limits.window_reset_at <= v_now THEN v_next_reset
      ELSE public.tenantrag_rate_limits.window_reset_at
    END,
    updated_at = v_now
  RETURNING public.tenantrag_rate_limits.request_count, public.tenantrag_rate_limits.window_reset_at
  INTO v_count, v_reset;

  RETURN QUERY SELECT (v_count <= p_limit), v_count, v_reset;
END;
$$;
