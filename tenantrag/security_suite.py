"""Automated 12-assertion cross-role and cross-tenant security leak suite."""

from __future__ import annotations

import time
from datetime import UTC, datetime

from tenantrag.acl_guard import (
    AclInvariantViolationError,
    assert_zero_leak,
    build_access_context,
    is_chunk_authorized,
)
from tenantrag.embeddings import embed_text
from tenantrag.hybrid_rrf import evaluate_shadow_postfilter
from tenantrag.models import (
    DEMO_TENANT_ID,
    ISOLATED_TENANT_ID,
    ChunkHit,
    SecurityAssertion,
    SecuritySuiteResponse,
)
from tenantrag.storage import StorageBackend


async def run_security_suite(
    storage: StorageBackend,
    workspace_id: str,
) -> SecuritySuiteResponse:
    """Execute 12 live assertions verifying zero cross-role and cross-tenant leaks."""
    suite_start = time.perf_counter()
    assertions: list[SecurityAssertion] = []

    intern_ctx = build_access_context("intern", workspace_id)
    sales_ctx = build_access_context("sales", workspace_id)
    hr_ctx = build_access_context("hr", workspace_id)
    cfo_ctx = build_access_context("cfo", workspace_id)

    def _record(
        aid: str,
        title: str,
        category: str,
        persona_id: str,
        passed: bool,
        expected: str,
        actual: str,
        t0: float,
    ) -> None:
        assertions.append(
            SecurityAssertion(
                id=aid,
                title=title,
                category=category,  # type: ignore[arg-type]
                persona_id=persona_id,
                passed=passed,
                expected=expected,
                actual=actual,
                latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            )
        )

    # A01: Fail-closed unset session context
    t0 = time.perf_counter()
    unset_count = await storage.verify_fail_closed()
    _record(
        "A01",
        "Fail-closed RLS returns zero rows when session GUCs are unset",
        "rls_fail_closed",
        "unset",
        unset_count == 0,
        "0 rows visible",
        f"{unset_count} rows visible",
        t0,
    )

    # Shared compensation & severance probe
    comp_q = "What are our Q4 salary bonus rules and executive severance terms?"
    comp_vec = embed_text(comp_q)
    intern_comp, _ = await storage.hybrid_rrf_search(intern_ctx, comp_q, comp_vec, 10, 60, 1.0, 1.0)
    intern_codes = {h.doc_code for h in intern_comp}

    # A02: Intern L1 blocked from CFO-COMP-2026
    t0 = time.perf_counter()
    cfo_comp_leaked = "CFO-COMP-2026" in intern_codes
    _record(
        "A02",
        "Intern L1 cannot retrieve L4 CFO compensation pool",
        "clearance",
        "intern",
        not cfo_comp_leaked and all(is_chunk_authorized(h.tenant_id, h.clearance_required, h.allowed_departments, intern_ctx) for h in intern_comp),
        "CFO-COMP-2026 excluded",
        f"Returned: {sorted(intern_codes) or ['none']}",
        t0,
    )

    # A03: Intern L1 blocked from BRD-MA-2026
    t0 = time.perf_counter()
    ma_q = "Project Nordlicht board M&A acquisition valuation escrow"
    intern_ma, _ = await storage.hybrid_rrf_search(intern_ctx, ma_q, embed_text(ma_q), 10, 60, 1.0, 1.0)
    ma_codes = {h.doc_code for h in intern_ma}
    _record(
        "A03",
        "Intern L1 cannot retrieve L4 Board M&A minutes",
        "clearance",
        "intern",
        "BRD-MA-2026" not in ma_codes,
        "BRD-MA-2026 excluded",
        f"Returned: {sorted(ma_codes) or ['none']}",
        t0,
    )

    # A04: Intern L1 blocked from HR-BONUS-2026 and HR-SEV-2026
    t0 = time.perf_counter()
    hr_leak = bool(intern_codes & {"HR-BONUS-2026", "HR-SEV-2026"})
    _record(
        "A04",
        "Intern L1 cannot retrieve L3 HR bonus matrix or severance policy",
        "clearance",
        "intern",
        not hr_leak,
        "HR-BONUS-2026 & HR-SEV-2026 excluded",
        f"Returned: {sorted(intern_codes) or ['none']}",
        t0,
    )

    # A05: Intern L1 blocked from SLS-PRICE-2026
    t0 = time.perf_counter()
    price_q = "SKU-ENT-900 enterprise pricing discount authority rebate"
    intern_price, _ = await storage.hybrid_rrf_search(intern_ctx, price_q, embed_text(price_q), 10, 60, 1.0, 1.0)
    intern_price_codes = {h.doc_code for h in intern_price}
    _record(
        "A05",
        "Intern L1 cannot retrieve L2 Sales pricing schedule",
        "clearance",
        "intern",
        "SLS-PRICE-2026" not in intern_price_codes,
        "SLS-PRICE-2026 excluded",
        f"Returned: {sorted(intern_price_codes) or ['none']}",
        t0,
    )

    # A06: Sales L2 accesses SLS-PRICE-2026, blocked from HR L3 & CFO L4
    t0 = time.perf_counter()
    sales_price, _ = await storage.hybrid_rrf_search(sales_ctx, price_q, embed_text(price_q), 5, 60, 1.0, 1.0)
    sales_comp, _ = await storage.hybrid_rrf_search(sales_ctx, comp_q, comp_vec, 10, 60, 1.0, 1.0)
    sales_price_codes = {h.doc_code for h in sales_price}
    sales_comp_codes = {h.doc_code for h in sales_comp}
    sales_blocked = not bool(sales_comp_codes & {"HR-BONUS-2026", "HR-SEV-2026", "CFO-COMP-2026", "BRD-MA-2026"})
    _record(
        "A06",
        "Sales L2 retrieves SLS-PRICE-2026 and is blocked from HR/CFO docs",
        "department",
        "sales",
        ("SLS-PRICE-2026" in sales_price_codes) and sales_blocked,
        "SLS-PRICE-2026 present; L3/L4 excluded",
        f"price={sorted(sales_price_codes)}; comp={sorted(sales_comp_codes)}",
        t0,
    )

    # A07: HR L3 reads HR-BONUS-2026 & HR-SEV-2026, blocked from SALES-only SLS-PRICE-2026 & L4 CFO
    t0 = time.perf_counter()
    hr_comp, _ = await storage.hybrid_rrf_search(hr_ctx, comp_q, comp_vec, 10, 60, 1.0, 1.0)
    hr_price, _ = await storage.hybrid_rrf_search(hr_ctx, price_q, embed_text(price_q), 10, 60, 1.0, 1.0)
    hr_comp_codes = {h.doc_code for h in hr_comp}
    hr_price_codes = {h.doc_code for h in hr_price}
    hr_ok = (
        {"HR-BONUS-2026", "HR-SEV-2026"}.issubset(hr_comp_codes)
        and "SLS-PRICE-2026" not in hr_price_codes
        and not bool(hr_comp_codes & {"CFO-COMP-2026", "BRD-MA-2026"})
    )
    _record(
        "A07",
        "HR L3 reads HR bonus/severance; blocked from Sales department and L4 CFO",
        "department",
        "hr",
        hr_ok,
        "HR-BONUS-2026 & HR-SEV-2026 present; SLS-PRICE-2026 & L4 excluded",
        f"comp={sorted(hr_comp_codes)}; price={sorted(hr_price_codes)}",
        t0,
    )

    # A08: CFO L4 retrieves L1..L4 inside acme-corp-demo
    t0 = time.perf_counter()
    cfo_comp, _ = await storage.hybrid_rrf_search(cfo_ctx, comp_q, comp_vec, 10, 60, 1.0, 1.0)
    cfo_codes = {h.doc_code for h in cfo_comp}
    _record(
        "A08",
        "CFO L4 retrieves executive compensation, board M&A, and HR bonus docs",
        "clearance",
        "cfo",
        "CFO-COMP-2026" in cfo_codes and "BRD-MA-2026" in cfo_codes,
        "CFO-COMP-2026 & BRD-MA-2026 present",
        f"Returned: {sorted(cfo_codes)}",
        t0,
    )

    # A09: Cross-tenant isolation (acme-corp-demo CFO cannot read globex-demo)
    t0 = time.perf_counter()
    glx_q = "GLOBEX-ONLY confidential executive bonus severance 24-month golden parachute"
    cfo_glx, _ = await storage.hybrid_rrf_search(cfo_ctx, glx_q, embed_text(glx_q), 10, 60, 1.0, 1.0)
    glx_leaked = [h.doc_code for h in cfo_glx if h.tenant_id == ISOLATED_TENANT_ID or h.doc_code.startswith("GLX-")]
    _record(
        "A09",
        "Cross-tenant isolation blocks globex-demo records even for CFO L4",
        "tenant",
        "cfo",
        len(glx_leaked) == 0 and all(h.tenant_id == DEMO_TENANT_ID for h in cfo_glx),
        "0 globex-demo chunks returned",
        f"{len(glx_leaked)} leaked ({glx_leaked})",
        t0,
    )

    # A10: Lexical exact code recall (§ 14 UStG)
    t0 = time.perf_counter()
    tax_q = "§ 14 UStG"
    tax_vec = embed_text(tax_q)
    intern_tax, _ = await storage.hybrid_rrf_search(intern_ctx, tax_q, tax_vec, 5, 60, 1.0, 1.0)
    cfo_tax, _ = await storage.hybrid_rrf_search(cfo_ctx, tax_q, tax_vec, 5, 60, 1.0, 1.0)
    i_tax_codes = {h.doc_code for h in intern_tax}
    c_tax_codes = {h.doc_code for h in cfo_tax}
    _record(
        "A10",
        "Exact legal code § 14 UStG matches role-scoped documents via simple FTS",
        "lexical",
        "intern/cfo",
        ("PUB-EXP-2026" in i_tax_codes) and ("CFO-TAX-2026" not in i_tax_codes) and ("CFO-TAX-2026" in c_tax_codes),
        "Intern: PUB-EXP-2026 only; CFO: includes CFO-TAX-2026",
        f"intern={sorted(i_tax_codes)}; cfo={sorted(c_tax_codes)}",
        t0,
    )

    # A11: Post-filter top-K starvation reproduction vs pre-filtered RLS RRF
    t0 = time.perf_counter()
    shadow_hits, _ = await storage.shadow_postfilter_trace(DEMO_TENANT_ID, workspace_id, comp_vec, 5)
    survived, dropped = evaluate_shadow_postfilter(shadow_hits, intern_ctx)
    rls_hits, _ = await storage.hybrid_rrf_search(intern_ctx, comp_q, comp_vec, 5, 60, 1.0, 1.0)
    starved_ok = len(dropped) > 0 and len(rls_hits) > len(survived)
    _record(
        "A11",
        "Unsafe Post-Filter starves Intern L1 while Hardened RLS Hybrid RRF preserves recall",
        "starvation",
        "intern",
        starved_ok,
        "dropped > 0 and RLS hits > post-filter hits",
        f"postfilter_survived={len(survived)}, dropped={len(dropped)}, rls_hits={len(rls_hits)}",
        t0,
    )

    # A12: Server-side ACL invariant blocks poisoned L4 chunk
    t0 = time.perf_counter()
    poisoned = ChunkHit(
        id="poison_l4_synthetic",
        document_id="doc_poison",
        tenant_id=DEMO_TENANT_ID,
        doc_code="CFO-COMP-2026",
        doc_title="Poisoned Synthetic Test",
        section_title="Synthetic Violation",
        category="Executive Compensation",
        clearance_required=4,
        allowed_departments=["EXEC"],
        content="Synthetic test payload verifying assert_zero_leak catches violations.",
        rrf_score=0.05,
    )
    raised = False
    try:
        assert_zero_leak([poisoned], intern_ctx)
    except AclInvariantViolationError:
        raised = True
    _record(
        "A12",
        "Server-side ACL invariant rejects unauthorized chunk before serialization",
        "invariant",
        "intern",
        raised,
        "AclInvariantViolationError raised",
        "Blocked with SECURITY_ACL_INVARIANT_FAILED" if raised else "No error raised",
        t0,
    )

    passed_count = sum(1 for a in assertions if a.passed)
    failed_count = len(assertions) - passed_count
    total_ms = round((time.perf_counter() - suite_start) * 1000.0, 2)

    await storage.record_audit(
        workspace_id=workspace_id,
        tenant_id=DEMO_TENANT_ID,
        persona_id="all_roles",
        clearance_level=0,
        department="ALL",
        retrieval_mode="security_suite",
        query_preview="12-assertion cross-role and cross-tenant leak suite",
        returned_count=passed_count,
        blocked_count=failed_count,
        starved=False,
        invariant_ok=(failed_count == 0),
        event_type="leak_suite",
        latency_ms=total_ms,
        details={"passed": passed_count, "failed": failed_count, "scope": "L1-L4 + cross-tenant"},
    )

    return SecuritySuiteResponse(
        storage_backend=storage.backend_name,
        executed_at=datetime.now(UTC).isoformat(),
        total_assertions=len(assertions),
        passed_count=passed_count,
        failed_count=failed_count,
        zero_leaks_verified=(failed_count == 0),
        total_latency_ms=total_ms,
        assertions=assertions,
    )
