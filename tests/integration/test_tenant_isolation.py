"""M2.11 acceptance: tenant isolation on every read/write path."""

import pytest

from src.broker.tenancy import (
    TenancyViolation,
    assert_no_body_tenant,
    scoped_read,
    tenant_from_principal,
)


class FakeRepo:
    def __init__(self, items):
        self.items = items
    def get_item(self, entity, key):
        return self.items.get((entity, tuple(sorted(key.items()))))


def test_tenant_derived_from_principal_not_body():
    assert tenant_from_principal("arn:aws:iam::123:role/groundgate-tenant-acme") == "acme"
    assert tenant_from_principal("acme") == "acme"
    with pytest.raises(TenancyViolation):
        tenant_from_principal("arn:aws:iam::123:role/unrelated-role")


def test_body_tenant_rejected():
    with pytest.raises(TenancyViolation):
        assert_no_body_tenant({"query": "q", "tenant_id": "other-tenant"})
    assert_no_body_tenant({"query": "q"})  # clean body passes


def test_cross_tenant_read_invisible():
    repo = FakeRepo({
        ("tenant_cache", (("cache_key", "k1"), ("tenant_id", "tenant-a"))):
            {"tenant_id": "tenant-a", "cache_key": "k1", "extract": "private"},
    })
    assert scoped_read(repo, "tenant_cache", {"tenant_id": "tenant-a", "cache_key": "k1"}, "tenant-a")
    assert scoped_read(repo, "tenant_cache", {"tenant_id": "tenant-a", "cache_key": "k1"}, "tenant-b") is None


def test_cross_tenant_budget_row_invisible():
    repo = FakeRepo({
        ("budget_ledger", (("tenant_id", "tenant-a"),)):
            {"tenant_id": "tenant-a", "spent": 12.0},
    })
    assert scoped_read(repo, "budget_ledger", {"tenant_id": "tenant-a"}, "tenant-b") is None


def test_cross_tenant_receipt_invisible():
    repo = FakeRepo({
        ("grounding_receipt", (("receipt_id", "r1"),)):
            {"receipt_id": "r1", "tenant_id": "tenant-a"},
    })
    assert scoped_read(repo, "grounding_receipt", {"receipt_id": "r1"}, "tenant-b") is None
    assert scoped_read(repo, "grounding_receipt", {"receipt_id": "r1"}, "tenant-a")


def test_shared_read_only_through_broker_cache():
    import inspect

    import src.broker.cache as cache_mod
    assert hasattr(cache_mod, "lookup"), "the shared tier is reachable only through the broker lookup"
    public = [n for n, _ in inspect.getmembers(cache_mod) if not n.startswith("_")]
    assert "scan_shared" not in public or not callable(getattr(cache_mod, "scan_shared", None))
