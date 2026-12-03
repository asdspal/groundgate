"""Role-to-permission map (srd.md section 7; R-041).

Default-deny: a missing role cannot do anything. The admin role cannot invoke
`ground`. Tenant id is never taken from the body - it comes from the token
subject or IAM principal.
"""

PERMISSIONS: dict[str, frozenset] = {
    "caller": frozenset({"ground:invoke", "health:read"}),
    "platform_engineer": frozenset({"policy:read", "policy:write", "health:read"}),
    "appsec_engineer": frozenset({"receipts:read", "refusals:read", "audit:read", "health:read"}),
    "secops_admin": frozenset({"admin:purge", "admin:promote", "audit:read", "health:read"}),
    "operator": frozenset({"health:read", "breakers:read", "metrics:read"}),
}


def can(roles: tuple | list, permission: str) -> bool:
    """Default-deny: permission granted only if some role explicitly carries it."""
    if not roles:
        return False
    return any(permission in PERMISSIONS.get(role, frozenset()) for role in roles)


def require(roles: tuple | list, permission: str) -> None:
    from src.broker.refusals import ReasonCode, Refusal

    if not can(roles, permission):
        raise Refusal(
            ReasonCode.REFUSED_UNAUTHORIZED_ADMIN if permission.startswith("admin") else ReasonCode.INVALID_QUERY,
            f"roles {tuple(roles)} lack permission {permission}",
        )


ROUTE_PERMISSIONS = {
    "POST /v1/ground": "ground:invoke",
    "POST /mcp": "ground:invoke",
    "GET /v1/policy": "policy:read",
    "PUT /v1/policy": "policy:write",
    "GET /v1/audit/receipts": "receipts:read",
    "GET /v1/audit/refusals": "refusals:read",
    "POST /admin/cache/purge": "admin:purge",
    "POST /admin/allowlist/promote": "admin:promote",
    "GET /v1/health": "health:read",
    "GET /v1/health/ready": "health:read",
    "GET /console/policy": "policy:read",
    "GET /console/receipts": "receipts:read",
    "GET /console/refusals": "refusals:read",
    "GET /console/health": "health:read",
}
