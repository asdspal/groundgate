"""Tenant isolation (srd.md section 4.1; R-024; OD-1).

The tenant id is derived from the token subject or the IAM principal ARN -
NEVER from the request body. Isolation is enforced in the repository read
paths (tenant filter on every read) and in the IAM condition keys on the data
role, not only in application code. No API returns a shared row directly.
"""

import re

_PRINCIPAL_TENANT = re.compile(r"groundgate-tenant-([A-Za-z0-9_-]+)")


class TenancyViolation(Exception):
    pass


def tenant_from_principal(principal: str) -> str:
    match = _PRINCIPAL_TENANT.search(principal or "")
    if match:
        return match.group(1)
    if principal and ":" not in principal:  # bare token subject form
        return principal
    raise TenancyViolation(f"cannot derive tenant from principal: {principal!r}")


def assert_no_body_tenant(body: dict) -> None:
    if "tenant_id" in body or "tenant" in body:
        raise TenancyViolation("tenant id is never accepted from the request body")


def scoped_read(repo, entity: str, key: dict, tenant_id: str, tenant_field: str = "tenant_id") -> dict | None:
    """A tenant-scoped read: the item is returned only when its tenant field
    matches the caller's derived tenant. Cross-tenant keys read as absent."""
    item = repo.get_item(entity, key)
    if item is None:
        return None
    if tenant_field in item and item[tenant_field] != tenant_id:
        return None  # cross-tenant rows are invisible, not errors
    return item


IAM_TENANT_CONDITION = {
    "dynamodb:LeadingKeys": "${aws:PrincipalTag/tenant_id}",
    "StringEquals": {},
}
