"""M1.12 acceptance: two personas with distinct permissions + full role matrix."""

from src.broker.personas import PERMISSIONS, ROUTE_PERMISSIONS, can


def test_platform_engineer_reads_and_writes_policy():
    roles = ("platform_engineer",)
    assert can(roles, "policy:read")
    assert can(roles, "policy:write")


def test_platform_engineer_cannot_read_audit_surface():
    roles = ("platform_engineer",)
    assert not can(roles, "receipts:read")
    assert not can(roles, "refusals:read")
    assert not can(roles, "audit:read")


def test_appsec_engineer_reads_receipts_and_refusals():
    roles = ("appsec_engineer",)
    assert can(roles, "receipts:read")
    assert can(roles, "refusals:read")


def test_appsec_engineer_cannot_write_policy():
    roles = ("appsec_engineer",)
    assert not can(roles, "policy:write")
    assert not can(roles, "policy:read")


def test_caller_invokes_ground_but_cannot_read_audit():
    roles = ("caller",)
    assert can(roles, "ground:invoke")
    assert not can(roles, "receipts:read")
    assert not can(roles, "refusals:read")
    assert not can(roles, "policy:read")


def test_secops_admin_cannot_invoke_ground():
    roles = ("secops_admin",)
    assert not can(roles, "ground:invoke")
    assert can(roles, "admin:purge")
    assert can(roles, "admin:promote")


def test_missing_role_is_default_deny():
    assert not can((), "health:read")
    assert not can(("nonexistent-role",), "health:read")
    assert not can(None or (), "ground:invoke")


def test_route_permission_bindings_cover_admin_surface():
    assert ROUTE_PERMISSIONS["POST /admin/cache/purge"] == "admin:purge"
    assert ROUTE_PERMISSIONS["POST /admin/allowlist/promote"] == "admin:promote"


def test_role_matrix_has_five_roles():
    assert set(PERMISSIONS) == {"caller", "platform_engineer", "appsec_engineer", "secops_admin", "operator"}
