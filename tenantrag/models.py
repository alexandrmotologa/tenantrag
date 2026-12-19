"""Pydantic data models for the tenantrag API and storage layer."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator, model_validator

RetrievalMode = Literal["hardened_rls_rrf", "unsafe_postfilter"]
PersonaId = Literal["intern", "sales", "hr", "cfo"]
Department = Literal["ALL", "PUBLIC", "SALES", "HR", "FINANCE", "EXEC"]
SourceFormat = Literal["md", "txt", "json"]

VALID_DEPARTMENTS: frozenset[str] = frozenset({"ALL", "PUBLIC", "SALES", "HR", "FINANCE", "EXEC"})
DEMO_TENANT_ID = "acme-corp-demo"
ISOLATED_TENANT_ID = "globex-demo"
EMBEDDING_MODEL_ID = "tenantrag-det-384-v1"
EMBEDDING_DIM = 384


class PersonaInfo(BaseModel):
    id: PersonaId
    label: str
    short_label: str
    title: str
    tenant_id: str
    department: str
    clearance_level: int = Field(ge=1, le=4)
    allowed_tiers: list[str]
    description: str


class AccessContext(BaseModel):
    persona_id: str
    tenant_id: str
    department: str
    clearance_level: int = Field(ge=0, le=4)
    workspace_id: str = "default"


class ChunkRecord(BaseModel):
    id: str
    document_id: str
    tenant_id: str
    workspace_id: str | None = None
    doc_code: str
    doc_title: str
    section_title: str
    category: str
    clearance_required: int = Field(ge=1, le=4)
    allowed_departments: list[str]
    content: str
    is_seeded: bool = False


class ChunkHit(BaseModel):
    id: str
    document_id: str
    tenant_id: str
    doc_code: str
    chunk_label: str = ""
    doc_title: str
    section_title: str
    category: str
    clearance_required: int = Field(ge=1, le=4)
    allowed_departments: list[str]
    content: str
    vec_rank: int | None = None
    cosine_similarity: float = 0.0
    fts_rank: int | None = None
    ts_rank: float = 0.0
    rrf_score: float = 0.0
    rrf_formula: str = ""


class DroppedCandidate(BaseModel):
    chunk_id: str
    doc_code: str
    chunk_label: str = ""
    category: str
    clearance_required: int = Field(ge=1, le=4)
    allowed_departments: list[str]
    vec_rank: int
    cosine_similarity: float
    reason: str
    redacted_preview: str


class RlsSqlTrace(BaseModel):
    engine: str
    mode: RetrievalMode
    set_local_statements: list[str]
    rls_predicate: str
    cte_summary: str
    authorized_pool_count: int
    total_tenant_chunks: int
    blocked_pool_count: int


class ModeComparisonSummary(BaseModel):
    hardened_returned_count: int
    hardened_authorized_pool: int
    postfilter_survived_count: int
    postfilter_dropped_count: int
    postfilter_starved: bool
    starvation_delta: int
    top_hardened_codes: list[str]
    top_postfilter_codes: list[str]


class QueryRequest(BaseModel):
    query: str = Field(min_length=2, max_length=600)
    persona_id: PersonaId = "intern"
    mode: RetrievalMode = "hardened_rls_rrf"
    top_k: int = Field(default=5, ge=1, le=10)
    rrf_k: int = Field(default=60, ge=10, le=120)
    w_vec: float = Field(default=1.0, ge=0.0, le=2.0)
    w_fts: float = Field(default=1.0, ge=0.0, le=2.0)
    use_ai: bool = True
    include_comparison: bool = True

    @field_validator("query")
    @classmethod
    def strip_query(cls, value: str) -> str:
        cleaned = " ".join(value.replace("\x00", "").strip().split())
        if len(cleaned) < 2:
            raise ValueError("Query must contain at least 2 printable characters.")
        return cleaned

    @model_validator(mode="after")
    def validate_weights(self) -> QueryRequest:
        if (self.w_vec + self.w_fts) <= 0.0:
            raise ValueError("At least one of w_vec or w_fts must be greater than zero.")
        return self


class QueryResponse(BaseModel):
    query: str
    persona: PersonaInfo
    mode: RetrievalMode
    top_k: int
    rrf_k: int
    w_vec: float
    w_fts: float
    embedding_model_id: str = EMBEDDING_MODEL_ID
    answer: str
    synthesis_mode: Literal[
        "gemini",
        "deterministic_fallback",
        "deterministic_rate_limited",
        "deterministic_starved",
        "deterministic_empty",
    ]
    citations: list[ChunkHit]
    dropped_candidates: list[DroppedCandidate]
    blocked_count: int
    blocked_metric_kind: Literal["pool_excluded", "topk_dropped"] = "pool_excluded"
    starved: bool
    invariant_ok: bool
    rls_trace: RlsSqlTrace
    comparison: ModeComparisonSummary | None = None
    latency_ms: float
    storage_backend: str


class DocumentRecord(BaseModel):
    id: str
    tenant_id: str
    workspace_id: str | None = None
    doc_code: str
    title: str
    category: str
    department: str
    clearance_required: int = Field(ge=1, le=4)
    allowed_departments: list[str]
    source_format: SourceFormat = "md"
    embedding_model_id: str = EMBEDDING_MODEL_ID
    chunk_count: int
    is_seeded: bool = False
    authorized_for_persona: bool = False
    created_at: str = ""


class IngestRequest(BaseModel):
    doc_code: str = Field(min_length=2, max_length=32, pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]*$")
    title: str = Field(min_length=3, max_length=140)
    category: str = Field(min_length=2, max_length=64)
    department: str = "PUBLIC"
    clearance_required: int = Field(default=1, ge=1, le=4)
    allowed_departments: list[str] = Field(default_factory=lambda: ["ALL"])
    source_format: SourceFormat = "md"
    content: str = Field(min_length=20, max_length=20000)

    @field_validator("department")
    @classmethod
    def normalize_department(cls, value: str) -> str:
        norm = value.strip().upper()
        if norm not in VALID_DEPARTMENTS or norm == "ALL":
            raise ValueError("department must be one of PUBLIC, SALES, HR, FINANCE, EXEC.")
        return norm

    @field_validator("allowed_departments")
    @classmethod
    def normalize_allowed_departments(cls, values: list[str]) -> list[str]:
        cleaned = sorted({v.strip().upper() for v in values if v.strip()})
        if not cleaned:
            raise ValueError("allowed_departments must contain at least one department.")
        invalid = [v for v in cleaned if v not in VALID_DEPARTMENTS]
        if invalid:
            raise ValueError(f"Invalid departments: {', '.join(invalid)}")
        return cleaned


class SecurityAssertion(BaseModel):
    id: str
    title: str
    category: Literal["rls_fail_closed", "clearance", "department", "tenant", "lexical", "starvation", "invariant"]
    persona_id: str
    passed: bool
    expected: str
    actual: str
    latency_ms: float


class SecuritySuiteResponse(BaseModel):
    storage_backend: str
    executed_at: str
    total_assertions: int
    passed_count: int
    failed_count: int
    zero_leaks_verified: bool
    total_latency_ms: float
    assertions: list[SecurityAssertion]


class AuditLogEntry(BaseModel):
    id: int
    workspace_id: str
    tenant_id: str
    persona_id: str
    clearance_level: int
    department: str
    retrieval_mode: str
    query_preview: str
    returned_count: int
    blocked_count: int
    starved: bool
    invariant_ok: bool
    event_type: str
    latency_ms: float
    details: dict[str, Any] = Field(default_factory=dict)
    created_at: str


class HealthResponse(BaseModel):
    status: Literal["ok"]
    service: str = "tenantrag"
    version: str
    storage_backend: str
    embedding_model_id: str = EMBEDDING_MODEL_ID
    embedding_dim: int = EMBEDDING_DIM
    ai_enabled: bool
    webhook_configured: bool
    rls_fail_closed_rows: int
