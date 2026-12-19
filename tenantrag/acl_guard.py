"""Role clearance rules, zero-leak invariant assertions, and anti-SSRF webhook alerts."""

from __future__ import annotations

import hashlib
import hmac
import ipaddress
import json
import socket
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlparse

import httpx

from tenantrag.models import (
    DEMO_TENANT_ID,
    AccessContext,
    ChunkHit,
    ChunkRecord,
    PersonaId,
    PersonaInfo,
)

PERSONAS: dict[PersonaId, PersonaInfo] = {
    "intern": PersonaInfo(
        id="intern",
        label="Intern (L1)",
        short_label="Intern L1",
        title="Engineering Intern",
        tenant_id=DEMO_TENANT_ID,
        department="PUBLIC",
        clearance_level=1,
        allowed_tiers=["L1 Public Handbook", "Expense Basics", "IT Security"],
        description="Read access strictly limited to tenant-wide public handbook documents (clearance L1, department ALL or PUBLIC).",
    ),
    "sales": PersonaInfo(
        id="sales",
        label="Sales Lead (L2)",
        short_label="Sales L2",
        title="Enterprise Account Lead",
        tenant_id=DEMO_TENANT_ID,
        department="SALES",
        clearance_level=2,
        allowed_tiers=["L1 Public", "L2 Sales Pricing", "L2 SLA Credits", "L2 Commissions"],
        description="Access to public policies plus SALES-scoped commercial pricing, SLA addenda, and commission plans.",
    ),
    "hr": PersonaInfo(
        id="hr",
        label="HR Manager (L3)",
        short_label="HR L3",
        title="People Operations Manager",
        tenant_id=DEMO_TENANT_ID,
        department="HR",
        clearance_level=3,
        allowed_tiers=["L1 Public", "L3 HR Bonus Matrix", "L3 Severance & PIP", "L3 Leave Policy"],
        description="Access to public policies plus HR-scoped compensation bands, leave rules, and severance procedures. Blocked from SALES-only and L4 EXEC records.",
    ),
    "cfo": PersonaInfo(
        id="cfo",
        label="CFO (L4)",
        short_label="CFO L4",
        title="Chief Financial Officer",
        tenant_id=DEMO_TENANT_ID,
        department="EXEC",
        clearance_level=4,
        allowed_tiers=["L1 Public", "L2 Sales", "L3 HR", "L4 Board M&A", "L4 Exec Comp", "L4 Tax"],
        description="Full clearance inside acme-corp-demo (L1 to L4, EXEC oversight). Strictly isolated from external tenant globex-demo.",
    ),
}


class AclInvariantViolationError(RuntimeError):
    """Raised when an unauthorized chunk attempts to leave the gateway."""

    code = "SECURITY_ACL_INVARIANT_FAILED"

    def __init__(self, message: str, violations: list[dict[str, Any]]) -> None:
        super().__init__(message)
        self.violations = violations


def get_persona(persona_id: PersonaId) -> PersonaInfo:
    if persona_id not in PERSONAS:
        raise ValueError(f"Unknown persona_id: {persona_id}")
    return PERSONAS[persona_id]


def build_access_context(persona_id: PersonaId, workspace_id: str) -> AccessContext:
    persona = get_persona(persona_id)
    return AccessContext(
        persona_id=persona.id,
        tenant_id=persona.tenant_id,
        department=persona.department,
        clearance_level=persona.clearance_level,
        workspace_id=workspace_id,
    )


def department_allows(allowed_departments: Sequence[str], user_department: str) -> bool:
    dept_upper = user_department.strip().upper()
    allowed_upper = {d.strip().upper() for d in allowed_departments}
    if "ALL" in allowed_upper:
        return True
    return dept_upper in allowed_upper


def is_chunk_authorized(
    tenant_id: str,
    clearance_required: int,
    allowed_departments: Sequence[str],
    ctx: AccessContext,
) -> bool:
    if tenant_id != ctx.tenant_id:
        return False
    if clearance_required > ctx.clearance_level:
        return False
    return department_allows(allowed_departments, ctx.department)


def assert_zero_leak(
    chunks: Sequence[ChunkHit | ChunkRecord],
    ctx: AccessContext,
) -> None:
    """Assert every returned chunk obeys tenant, clearance, and department rules."""
    violations: list[dict[str, Any]] = []
    for chunk in chunks:
        if not is_chunk_authorized(
            tenant_id=chunk.tenant_id,
            clearance_required=chunk.clearance_required,
            allowed_departments=chunk.allowed_departments,
            ctx=ctx,
        ):
            violations.append(
                {
                    "chunk_id": chunk.id,
                    "doc_code": chunk.doc_code,
                    "chunk_tenant": chunk.tenant_id,
                    "ctx_tenant": ctx.tenant_id,
                    "clearance_required": chunk.clearance_required,
                    "ctx_clearance": ctx.clearance_level,
                    "allowed_departments": list(chunk.allowed_departments),
                    "ctx_department": ctx.department,
                }
            )
    if violations:
        raise AclInvariantViolationError(
            f"SECURITY_ACL_INVARIANT_FAILED: {len(violations)} unauthorized chunk(s) blocked prior to response serialization.",
            violations=violations,
        )


def build_set_local_statements(ctx: AccessContext) -> list[str]:
    safe_tenant = ctx.tenant_id.replace("'", "")
    safe_ws = ctx.workspace_id.replace("'", "")
    safe_dept = ctx.department.replace("'", "").upper()
    return [
        f"SET LOCAL app.tenant_id = '{safe_tenant}';",
        f"SET LOCAL app.workspace_id = '{safe_ws}';",
        f"SET LOCAL app.clearance = '{int(ctx.clearance_level)}';",
        f"SET LOCAL app.department = '{safe_dept}';",
    ]


def build_rls_predicate_sql() -> str:
    return (
        "tenant_id = NULLIF(current_setting('app.tenant_id', true), '')\n"
        "AND (is_seeded = true OR workspace_id = NULLIF(current_setting('app.workspace_id', true), ''))\n"
        "AND clearance_required <= CASE\n"
        "  WHEN current_setting('app.clearance', true) ~ '^[0-9]+$'\n"
        "  THEN current_setting('app.clearance', true)::integer\n"
        "  ELSE 0\n"
        "END\n"
        "AND (\n"
        "  'ALL' = ANY(allowed_departments)\n"
        "  OR NULLIF(current_setting('app.department', true), '') = ANY(allowed_departments)\n"
        ")"
    )


def _is_forbidden_ip(ip_str: str) -> bool:
    try:
        ip_obj = ipaddress.ip_address(ip_str)
    except ValueError:
        return True
    if isinstance(ip_obj, ipaddress.IPv6Address) and ip_obj.ipv4_mapped is not None:
        ip_obj = ip_obj.ipv4_mapped
    return (
        ip_obj.is_private
        or ip_obj.is_loopback
        or ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_reserved
        or ip_obj.is_unspecified
        or str(ip_obj) == "169.254.169.254"
    )


def validate_webhook_url(url: str) -> tuple[bool, str]:
    """Validate optional webhook destination with strict anti-SSRF checks."""
    if not url:
        return False, "Webhook URL is empty."
    parsed = urlparse(url)
    if parsed.scheme.lower() != "https":
        return False, "Webhook URL must use HTTPS."
    hostname = (parsed.hostname or "").strip().lower()
    if not hostname:
        return False, "Webhook URL is missing a hostname."
    if hostname in {"localhost", "metadata.google.internal"} or hostname.endswith(".local"):
        return False, "Webhook hostname is forbidden."
    if parsed.username or parsed.password:
        return False, "Webhook URL must not embed credentials."

    try:
        infos = socket.getaddrinfo(hostname, parsed.port or 443, type=socket.SOCK_STREAM)
    except socket.gaierror:
        return False, "Webhook hostname could not be resolved."

    if not infos:
        return False, "Webhook hostname resolved to zero addresses."

    for info in infos:
        addr = info[4][0]
        if _is_forbidden_ip(addr):
            return False, f"Webhook resolved to forbidden IP range ({addr})."
    return True, "ok"


def sign_webhook_payload(body: bytes, secret: str) -> str:
    digest = hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
    return f"sha256={digest}"


async def send_security_alert(
    webhook_url: str,
    hmac_secret: str,
    event_type: str,
    payload: dict[str, Any],
) -> tuple[bool, str]:
    """Send an outbound security event webhook with anti-SSRF and HMAC signing."""
    ok, reason = validate_webhook_url(webhook_url)
    if not ok:
        return False, reason

    envelope = {
        "event": event_type,
        "timestamp": datetime.now(UTC).isoformat(),
        "source": "tenantrag",
        "payload": payload,
    }
    body = json.dumps(envelope, sort_keys=True, separators=(",", ":")).encode("utf-8")
    headers = {"Content-Type": "application/json", "User-Agent": "tenantrag-security-hook/0.1"}
    if hmac_secret:
        headers["X-TenantRAG-Signature"] = sign_webhook_payload(body, hmac_secret)

    try:
        async with httpx.AsyncClient(timeout=4.0, follow_redirects=False) as client:
            resp = await client.post(webhook_url, content=body, headers=headers)
        if 200 <= resp.status_code < 300:
            return True, f"delivered:{resp.status_code}"
        return False, f"http_{resp.status_code}"
    except httpx.HTTPError as exc:
        return False, f"network_error:{exc.__class__.__name__}"
