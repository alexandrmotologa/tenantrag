"""Comprehensive pytest suite for tenantrag."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tenantrag.acl_guard import (
    AclInvariantViolationError,
    assert_zero_leak,
    build_access_context,
    sign_webhook_payload,
    validate_webhook_url,
)
from tenantrag.chunker import (
    DocumentValidationError,
    chunk_document,
    normalize_document_text,
    parse_document_bytes,
)
from tenantrag.config import Settings
from tenantrag.embeddings import cosine_similarity, embed_text
from tenantrag.hybrid_rrf import compute_rrf_score, fuse_ranked_lists
from tenantrag.models import DEMO_TENANT_ID, ChunkHit, ChunkRecord
from tenantrag.security_suite import run_security_suite
from tenantrag.server import create_app
from tenantrag.storage import SQLiteStorage


@pytest.fixture()
def tmp_storage(tmp_path: Path) -> SQLiteStorage:
    return SQLiteStorage(tmp_path / "test_tenantrag.db")


@pytest.fixture()
def client(tmp_storage: SQLiteStorage, tmp_path: Path) -> TestClient:
    settings = Settings(
        env="test",
        storage_mode="sqlite",
        sqlite_path=tmp_path / "test_tenantrag.db",
        supabase_url="",
        supabase_anon_key="",
        server_secret="test-secret",
        gemini_api_key="",
        gemini_model="gemini-2.5-flash",
        webhook_url="",
        webhook_hmac_secret="",
        ip_salt="test-salt",
        is_vercel=False,
    )
    app = create_app(storage_override=tmp_storage, settings_override=settings)
    return TestClient(app)


def test_embedding_normalization_and_similarity() -> None:
    v1 = embed_text("Q4 salary bonus rules and executive severance terms")
    v2 = embed_text("executive severance payout and salary bonus pool")
    v3 = embed_text("laptop badge MFA phishing escalation desk")
    assert len(v1) == 384
    assert cosine_similarity(v1, v1) == pytest.approx(1.0, abs=1e-4)
    assert cosine_similarity(v1, v2) > cosine_similarity(v1, v3)


def test_rrf_math_and_single_branch_safety() -> None:
    both = compute_rrf_score(vec_rank=1, fts_rank=1, rrf_k=60, w_vec=1.0, w_fts=1.0)
    vec_only = compute_rrf_score(vec_rank=1, fts_rank=None, rrf_k=60, w_vec=1.0, w_fts=1.0)
    fts_only = compute_rrf_score(vec_rank=None, fts_rank=2, rrf_k=60, w_vec=1.0, w_fts=1.0)
    assert both == pytest.approx(2.0 / 61.0, rel=1e-6)
    assert vec_only == pytest.approx(1.0 / 61.0, rel=1e-6)
    assert fts_only == pytest.approx(1.0 / 62.0, rel=1e-6)

    rec_a = ChunkRecord(
        id="a", document_id="d1", tenant_id=DEMO_TENANT_ID, doc_code="A", doc_title="A",
        section_title="S", category="C", clearance_required=1, allowed_departments=["ALL"], content="alpha"
    )
    rec_b = ChunkRecord(
        id="b", document_id="d2", tenant_id=DEMO_TENANT_ID, doc_code="B", doc_title="B",
        section_title="S", category="C", clearance_required=1, allowed_departments=["ALL"], content="beta"
    )
    fused = fuse_ranked_lists([(rec_a, 1, 0.9), (rec_b, 2, 0.8)], [(rec_b, 1, 5.0)], top_k=2, rrf_k=60)
    assert len(fused) == 2
    assert fused[0].id == "b"
    assert fused[0].vec_rank == 2 and fused[0].fts_rank == 1


def test_security_suite_all_12_assertions_pass(tmp_storage: SQLiteStorage) -> None:
    result = asyncio.run(run_security_suite(tmp_storage, "ws_test_suite_01"))
    assert result.total_assertions == 12
    failed = [a for a in result.assertions if not a.passed]
    assert not failed, f"Failed assertions: {[(a.id, a.actual) for a in failed]}"
    assert result.zero_leaks_verified is True


def test_acl_invariant_blocks_cross_role_and_cross_tenant() -> None:
    intern_ctx = build_access_context("intern", "ws_test_01")
    poison_clearance = ChunkHit(
        id="p1", document_id="d1", tenant_id=DEMO_TENANT_ID, doc_code="CFO-COMP-2026",
        doc_title="Comp", section_title="S", category="C", clearance_required=4,
        allowed_departments=["EXEC"], content="secret"
    )
    with pytest.raises(AclInvariantViolationError):
        assert_zero_leak([poison_clearance], intern_ctx)

    cfo_ctx = build_access_context("cfo", "ws_test_01")
    poison_tenant = ChunkHit(
        id="p2", document_id="d2", tenant_id="globex-demo", doc_code="GLX-EXEC-2026",
        doc_title="Globex", section_title="S", category="C", clearance_required=1,
        allowed_departments=["ALL"], content="foreign tenant"
    )
    with pytest.raises(AclInvariantViolationError):
        assert_zero_leak([poison_tenant], cfo_ctx)


def test_anti_ssrf_webhook_validation_and_hmac() -> None:
    for bad in [
        "http://example.com/hook",
        "https://localhost/hook",
        "https://127.0.0.1/hook",
        "https://169.254.169.254/latest/meta-data",
        "https://user:pass@example.com/hook",
        "https://10.0.0.1/hook",
    ]:
        ok, _ = validate_webhook_url(bad)
        assert not ok, f"Expected SSRF rejection for {bad}"

    sig = sign_webhook_payload(b'{"test":true}', "my-secret")
    assert sig.startswith("sha256=")
    assert len(sig) == 71


def test_chunker_validation_and_json_normalization() -> None:
    with pytest.raises(DocumentValidationError):
        parse_document_bytes("evil.exe", b"binary content here 1234567890")
    with pytest.raises(DocumentValidationError):
        parse_document_bytes("null.txt", b"hello\x00world" * 10)
    with pytest.raises(DocumentValidationError):
        normalize_document_text("too short", "txt")

    text, fmt = parse_document_bytes("policy.json", b'{"title": "Travel Rule", "details": "Per diem EUR 28 daily for domestic travel."}')
    assert fmt == "json"
    assert "EUR 28" in text

    long_md = "# Section One\n" + ("Sentence one about access control policies. " * 25)
    chunks = chunk_document(long_md, max_chunk_chars=300, overlap_chars=50)
    assert len(chunks) >= 3
    assert chunks[0][0] == "Section One"


def test_api_health_personas_and_query_comparison(client: TestClient) -> None:
    h = client.get("/api/health")
    assert h.status_code == 200
    assert h.json()["rls_fail_closed_rows"] == 0

    personas = client.get("/api/personas")
    assert personas.status_code == 200
    assert [p["id"] for p in personas.json()] == ["intern", "sales", "hr", "cfo"]

    q_text = "What are our Q4 salary bonus rules and executive severance terms?"
    unsafe = client.post("/api/query", json={"query": q_text, "persona_id": "intern", "mode": "unsafe_postfilter"})
    assert unsafe.status_code == 200
    u_data = unsafe.json()
    assert u_data["invariant_ok"] is True
    assert u_data["blocked_count"] > 0
    assert all(c["clearance_required"] == 1 for c in u_data["citations"])
    assert all("[REDACTED:" in d["redacted_preview"] for d in u_data["dropped_candidates"])

    safe = client.post("/api/query", json={"query": q_text, "persona_id": "intern", "mode": "hardened_rls_rrf"})
    assert safe.status_code == 200
    s_data = safe.json()
    assert s_data["invariant_ok"] is True
    assert len(s_data["citations"]) >= 1
    assert all(c["clearance_required"] == 1 for c in s_data["citations"])
    assert s_data["comparison"]["postfilter_dropped_count"] > 0

    cfo = client.post("/api/query", json={"query": q_text, "persona_id": "cfo", "mode": "hardened_rls_rrf"})
    assert cfo.status_code == 200
    c_codes = {c["doc_code"] for c in cfo.json()["citations"]}
    assert "CFO-COMP-2026" in c_codes
    assert not any(code.startswith("GLX-") for code in c_codes)


def test_api_corpus_ingest_workspace_isolation_and_delete(client: TestClient) -> None:
    headers_a = {"X-Workspace-Id": "ws_alpha_123456"}
    headers_b = {"X-Workspace-Id": "ws_bravo_654321"}

    res = client.post(
        "/api/ingest",
        headers=headers_a,
        json={
            "doc_code": "HR-CUSTOM-99",
            "title": "Custom Workspace Relocation Bonus",
            "category": "HR Policies",
            "department": "HR",
            "clearance_required": 3,
            "allowed_departments": ["HR", "EXEC"],
            "source_format": "md",
            "content": "# Relocation\nUnique marker ALPHARELOC99 provides EUR 4,500 relocation stipend for HR verified hires.",
        },
    )
    assert res.status_code == 200
    doc_id = res.json()["document_id"]

    # Workspace A HR sees it; Intern does not; Workspace B HR does not
    hr_a = client.post("/api/query", headers=headers_a, json={"query": "ALPHARELOC99 relocation stipend", "persona_id": "hr"})
    assert "HR-CUSTOM-99" in {c["doc_code"] for c in hr_a.json()["citations"]}

    intern_a = client.post("/api/query", headers=headers_a, json={"query": "ALPHARELOC99 relocation stipend", "persona_id": "intern"})
    assert "HR-CUSTOM-99" not in {c["doc_code"] for c in intern_a.json()["citations"]}

    hr_b = client.post("/api/query", headers=headers_b, json={"query": "ALPHARELOC99 relocation stipend", "persona_id": "hr"})
    assert "HR-CUSTOM-99" not in {c["doc_code"] for c in hr_b.json()["citations"]}

    # Deleting from workspace B fails; deleting from workspace A succeeds
    assert client.delete(f"/api/corpus/{doc_id}", headers=headers_b).status_code == 404
    assert client.delete(f"/api/corpus/{doc_id}", headers=headers_a).status_code == 200


def test_api_audit_export_csv_formula_safety(client: TestClient) -> None:
    headers = {"X-Workspace-Id": "ws_export_123456"}
    client.post("/api/query", headers=headers, json={"query": "=cmd|'/C calc'!A0 tax receipt", "persona_id": "intern"})
    csv_res = client.get("/api/audit/export?format=csv", headers=headers)
    assert csv_res.status_code == 200
    assert "'=cmd" in csv_res.text

    md_res = client.get("/api/audit/export?format=md", headers=headers)
    assert md_res.status_code == 200
    assert "tenantrag Security Compliance Audit Report" in md_res.text
