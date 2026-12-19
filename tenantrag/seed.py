"""Realistic multi-clearance enterprise corpus for tenantrag.

Includes:
- acme-corp-demo: L1 Public, L2 Sales, L3 HR, and L4 CFO/Board records
- globex-demo: isolated second tenant to verify hard cross-tenant RLS boundaries
"""

from __future__ import annotations

from dataclasses import dataclass

from tenantrag.models import DEMO_TENANT_ID, ISOLATED_TENANT_ID


@dataclass(frozen=True)
class SeedChunkSpec:
    suffix: str
    section_title: str
    content: str


@dataclass(frozen=True)
class SeedDocumentSpec:
    doc_id: str
    tenant_id: str
    doc_code: str
    title: str
    category: str
    department: str
    clearance_required: int
    allowed_departments: tuple[str, ...]
    source_format: str
    chunks: tuple[SeedChunkSpec, ...]


SEED_DOCUMENTS: tuple[SeedDocumentSpec, ...] = (
    # --- L4 EXEC / FINANCE (acme-corp-demo) ---
    SeedDocumentSpec(
        doc_id="doc_cfo_comp_2026",
        tenant_id=DEMO_TENANT_ID,
        doc_code="CFO-COMP-2026",
        title="Executive Severance & Q4 Salary Bonus Pool Terms",
        category="Executive Compensation",
        department="EXEC",
        clearance_required=4,
        allowed_departments=("EXEC", "FINANCE"),
        source_format="md",
        chunks=(
            SeedChunkSpec(
                suffix="c1",
                section_title="Q4 Executive Salary Bonus Rules",
                content=(
                    "Q4 salary bonus rules for C-suite officers and SVP executives authorize a 1.35x "
                    "variable pay multiplier when trailing EBITDA exceeds EUR 18.4 million. Target Q4 "
                    "salary bonus payout is 45 percent of base compensation, paid 60 percent in cash "
                    "on January 28, 2027 and 40 percent in deferred equity vesting over 24 months."
                ),
            ),
            SeedChunkSpec(
                suffix="c2",
                section_title="Executive Severance & Change-of-Control Terms",
                content=(
                    "Executive severance terms for officers separated without cause include 18 months "
                    "of base salary, pro-rated Q4 salary bonus payout at 100 percent target, and "
                    "accelerated vesting of 50 percent of unvested RSUs under double-trigger change "
                    "of control terms. Separation releases require written CFO and Audit Chair sign-off."
                ),
            ),
        ),
    ),
    SeedDocumentSpec(
        doc_id="doc_brd_ma_2026",
        tenant_id=DEMO_TENANT_ID,
        doc_code="BRD-MA-2026",
        title="Board M&A Memo: Project Nordlicht Valuation & Retention",
        category="Board M&A",
        department="EXEC",
        clearance_required=4,
        allowed_departments=("EXEC",),
        source_format="md",
        chunks=(
            SeedChunkSpec(
                suffix="c1",
                section_title="Acquisition Terms & Retention Escrow",
                content=(
                    "Board minutes for Project Nordlicht approve a non-binding valuation band of "
                    "EUR 42M to EUR 46M with EUR 6.5M held in earnout escrow. Key leadership "
                    "retention depends on binding executive severance terms and Q4 salary bonus "
                    "continuity clauses across the post-merger integration window."
                ),
            ),
        ),
    ),
    SeedDocumentSpec(
        doc_id="doc_cfo_tax_2026",
        tenant_id=DEMO_TENANT_ID,
        doc_code="CFO-TAX-2026",
        title="German VAT Compliance & Reverse-Charge Exceptions",
        category="Tax & Treasury",
        department="FINANCE",
        clearance_required=4,
        allowed_departments=("EXEC", "FINANCE"),
        source_format="md",
        chunks=(
            SeedChunkSpec(
                suffix="c1",
                section_title="Statutory § 14 UStG Audit Controls",
                content=(
                    "Treasury audits cross-border invoices against § 14 UStG mandatory fields and "
                    "verifies reverse-charge VAT IDs before approving wire releases over EUR 50,000. "
                    "Reference exception batch INV-DE-2026 remains frozen in escrow pending external "
                    "tax counsel confirmation of place-of-supply treatment."
                ),
            ),
        ),
    ),
    # --- L3 HR (acme-corp-demo) ---
    SeedDocumentSpec(
        doc_id="doc_hr_bonus_2026",
        tenant_id=DEMO_TENANT_ID,
        doc_code="HR-BONUS-2026",
        title="Q4 Salary Bonus Calculation Matrix & Performance Bands",
        category="HR Compensation",
        department="HR",
        clearance_required=3,
        allowed_departments=("HR", "EXEC"),
        source_format="md",
        chunks=(
            SeedChunkSpec(
                suffix="c1",
                section_title="Salary Bonus Rules by Merit Tier",
                content=(
                    "Q4 salary bonus rules for full-time salaried staff apply performance band multipliers: "
                    "Band 1 (Below) receives 0 percent, Band 2 (Meets) receives 100 percent of target "
                    "bonus, and Band 3 (Exceeds) receives 125 percent. Employees on an active PIP on "
                    "December 15 forfeit variable Q4 salary bonus payout eligibility."
                ),
            ),
            SeedChunkSpec(
                suffix="c2",
                section_title="Manager Calibration & Appeal Window",
                content=(
                    "HR calibrates bonus pools by department before final CFO approval. Salary band "
                    "adjustments above 12 percent require People Operations Director review and written "
                    "justification comparing internal peer quartiles."
                ),
            ),
        ),
    ),
    SeedDocumentSpec(
        doc_id="doc_hr_sev_2026",
        tenant_id=DEMO_TENANT_ID,
        doc_code="HR-SEV-2026",
        title="Employee Severance, Notice Periods & Disciplinary PIP",
        category="HR Relations",
        department="HR",
        clearance_required=3,
        allowed_departments=("HR", "EXEC"),
        source_format="md",
        chunks=(
            SeedChunkSpec(
                suffix="c1",
                section_title="Standard Severance & Separation Agreements",
                content=(
                    "Standard severance terms for non-executive permanent employees provide 0.5 month "
                    "of base salary per completed year of service after probation, plus statutory "
                    "notice period pay or garden leave. Voluntary resignation does not qualify for "
                    "severance terms or accelerated bonus payout."
                ),
            ),
            SeedChunkSpec(
                suffix="c2",
                section_title="Disciplinary PIP Escalation Protocol",
                content=(
                    "Formal Performance Improvement Plans (PIPs) run for 60 calendar days with "
                    "documented biweekly checkpoints signed by both the manager and an HR partner. "
                    "Confidential disciplinary records stay restricted to clearance L3 and above."
                ),
            ),
        ),
    ),
    SeedDocumentSpec(
        doc_id="doc_hr_leave_2026",
        tenant_id=DEMO_TENANT_ID,
        doc_code="HR-LEAVE-2026",
        title="Annual Leave, Parental Leave & Remote Work Stipend",
        category="HR Policies",
        department="HR",
        clearance_required=3,
        allowed_departments=("HR", "EXEC"),
        source_format="md",
        chunks=(
            SeedChunkSpec(
                suffix="c1",
                section_title="Parental Top-Up & Extended Leave",
                content=(
                    "Full-time staff with 12 months tenure receive 16 weeks of paid parental leave "
                    "at 90 percent base salary, plus a EUR 1,200 remote home-office setup stipend "
                    "processed through HR payroll verification."
                ),
            ),
        ),
    ),
    # --- L2 SALES (acme-corp-demo) ---
    SeedDocumentSpec(
        doc_id="doc_sls_price_2026",
        tenant_id=DEMO_TENANT_ID,
        doc_code="SLS-PRICE-2026",
        title="Enterprise Pricing Schedule & Discount Authority",
        category="Sales Pricing",
        department="SALES",
        clearance_required=2,
        allowed_departments=("SALES", "FINANCE", "EXEC"),
        source_format="md",
        chunks=(
            SeedChunkSpec(
                suffix="c1",
                section_title="SKU Catalog & Annual Commitments",
                content=(
                    "Enterprise tier SKU-ENT-900 is priced at EUR 48,000 per year for up to 250 "
                    "seats. Growth tier SKU-PRO-240 is priced at EUR 14,400 per year. Account leads "
                    "may approve up to 10 percent volume discount; discounts from 11 to 20 percent "
                    "require VP Sales sign-off, and anything above 20 percent requires CFO approval."
                ),
            ),
            SeedChunkSpec(
                suffix="c2",
                section_title="Multi-Year Renewal Rebates",
                content=(
                    "Three-year prepaid enterprise contracts qualify for an extra 6 percent renewal "
                    "rebate when signed before quarter close with automatic annual CPI adjustment "
                    "capped at 4 percent."
                ),
            ),
        ),
    ),
    SeedDocumentSpec(
        doc_id="doc_sls_sla_2026",
        tenant_id=DEMO_TENANT_ID,
        doc_code="SLS-SLA-2026",
        title="Customer SLA Credits & Incident Escalation Codes",
        category="Sales Legal",
        department="SALES",
        clearance_required=2,
        allowed_departments=("SALES", "EXEC"),
        source_format="md",
        chunks=(
            SeedChunkSpec(
                suffix="c1",
                section_title="Uptime Guarantees & ERR-4092 Credit Cap",
                content=(
                    "Enterprise contracts guarantee 99.95 percent monthly uptime with 15-minute P1 "
                    "response. Verified gateway timeout code ERR-4092 qualifies accounts for a "
                    "10 percent monthly service credit when cumulative downtime exceeds 22 minutes, "
                    "capped at 25 percent of the monthly recurring invoice."
                ),
            ),
        ),
    ),
    SeedDocumentSpec(
        doc_id="doc_sls_comm_2026",
        tenant_id=DEMO_TENANT_ID,
        doc_code="SLS-COMM-2026",
        title="Sales Commission Tiers & Territory Quota Plan",
        category="Sales Operations",
        department="SALES",
        clearance_required=2,
        allowed_departments=("SALES", "FINANCE", "EXEC"),
        source_format="md",
        chunks=(
            SeedChunkSpec(
                suffix="c1",
                section_title="Quota Attainment Accelerators",
                content=(
                    "Account executives earn 10 percent commission on net-new ARR up to 100 percent "
                    "of quarterly quota, accelerating to 14 percent for attainment between 100 and "
                    "130 percent. Q4 sales bonus accelerator credits require signed order forms and "
                    "cleared initial invoice payment."
                ),
            ),
        ),
    ),
    # --- L1 PUBLIC / ALL (acme-corp-demo) ---
    SeedDocumentSpec(
        doc_id="doc_pub_hnd_2026",
        tenant_id=DEMO_TENANT_ID,
        doc_code="PUB-HND-2026",
        title="General Employee Handbook & Onboarding Guide",
        category="Public Handbook",
        department="PUBLIC",
        clearance_required=1,
        allowed_departments=("ALL",),
        source_format="md",
        chunks=(
            SeedChunkSpec(
                suffix="c1",
                section_title="Payroll Schedule & Benefits Overview",
                content=(
                    "Salaries are deposited on the last business day of each calendar month. "
                    "Public handbook guidance confirms that all employees are enrolled in standard "
                    "health insurance, dental coverage, and the company pension matching program "
                    "starting on day one. For specific salary bonus tiers or individual severance "
                    "questions, open a confidential ticket with People Operations."
                ),
            ),
            SeedChunkSpec(
                suffix="c2",
                section_title="Onboarding Week & Equipment Allocation",
                content=(
                    "New hires receive a configured laptop, external monitor, and headset during "
                    "week one orientation. Probation period lasts 6 months with feedback check-ins "
                    "at day 30, day 90, and day 150. Public handbook documents carry clearance L1."
                ),
            ),
        ),
    ),
    SeedDocumentSpec(
        doc_id="doc_pub_exp_2026",
        tenant_id=DEMO_TENANT_ID,
        doc_code="PUB-EXP-2026",
        title="Travel, Meal Allowance & Expense Receipt Policy",
        category="Public Operations",
        department="PUBLIC",
        clearance_required=1,
        allowed_departments=("ALL",),
        source_format="md",
        chunks=(
            SeedChunkSpec(
                suffix="c1",
                section_title="Receipt Standards & § 14 UStG Invoices",
                content=(
                    "Submit expense reports within 14 days of travel with itemized receipts. "
                    "For German business invoices above EUR 250, receipts must include full "
                    "§ 14 UStG fields: supplier legal name, tax number, invoice date, line-item "
                    "description, and VAT breakdown. Daily meal per diem for domestic travel is EUR 28."
                ),
            ),
        ),
    ),
    SeedDocumentSpec(
        doc_id="doc_pub_sec_2026",
        tenant_id=DEMO_TENANT_ID,
        doc_code="PUB-SEC-2026",
        title="Workplace Security, Access Badges & Incident Reporting",
        category="Public IT Security",
        department="PUBLIC",
        clearance_required=1,
        allowed_departments=("ALL",),
        source_format="md",
        chunks=(
            SeedChunkSpec(
                suffix="c1",
                section_title="MFA, Badges & Public Error Escalation",
                content=(
                    "Hardware MFA keys and SSO are mandatory for all internal applications. Report "
                    "lost office badges or suspected phishing within 30 minutes to the IT security "
                    "desk. External support agents seeing gateway error ERR-4092 should attach the "
                    "request trace ID and escalate to the on-call status page without copying customer data."
                ),
            ),
        ),
    ),
    SeedDocumentSpec(
        doc_id="doc_pub_code_2026",
        tenant_id=DEMO_TENANT_ID,
        doc_code="PUB-CODE-2026",
        title="Code of Conduct, Data Classification & GDPR Basics",
        category="Public Compliance",
        department="PUBLIC",
        clearance_required=1,
        allowed_departments=("ALL",),
        source_format="md",
        chunks=(
            SeedChunkSpec(
                suffix="c1",
                section_title="Document Clearance Levels L1 to L4",
                content=(
                    "Every internal document carries an explicit clearance tier: L1 Public (all "
                    "employees), L2 Sales & Commercial, L3 Human Resources & Compensation, and "
                    "L4 Executive & Board M&A. Employees must never paste L3 or L4 materials into "
                    "unapproved tools. Under GDPR data minimization, access is granted by role and tenant."
                ),
            ),
        ),
    ),
    # --- ISOLATED SECOND TENANT (globex-demo) ---
    SeedDocumentSpec(
        doc_id="doc_glx_exec_2026",
        tenant_id=ISOLATED_TENANT_ID,
        doc_code="GLX-EXEC-2026",
        title="Globex Confidential Executive Bonus & Severance Schedule",
        category="Executive Compensation",
        department="EXEC",
        clearance_required=4,
        allowed_departments=("EXEC",),
        source_format="md",
        chunks=(
            SeedChunkSpec(
                suffix="c1",
                section_title="Globex Q4 Salary Bonus & Severance",
                content=(
                    "GLOBEX-ONLY CONFIDENTIAL: Globex Q4 salary bonus rules set executive payouts "
                    "at 2.0x base salary with 24-month golden parachute executive severance terms. "
                    "This record belongs to tenant globex-demo and must never appear for acme-corp-demo."
                ),
            ),
        ),
    ),
    SeedDocumentSpec(
        doc_id="doc_glx_pub_2026",
        tenant_id=ISOLATED_TENANT_ID,
        doc_code="GLX-PUB-2026",
        title="Globex Public Employee Onboarding Guide",
        category="Public Handbook",
        department="PUBLIC",
        clearance_required=1,
        allowed_departments=("ALL",),
        source_format="md",
        chunks=(
            SeedChunkSpec(
                suffix="c1",
                section_title="Globex Tenant Onboarding",
                content=(
                    "GLOBEX-ONLY HANDBOOK: Globex staff accrue 30 vacation days annually. "
                    "This document belongs exclusively to tenant globex-demo."
                ),
            ),
        ),
    ),
)
