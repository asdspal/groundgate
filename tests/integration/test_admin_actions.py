"""M1.11 acceptance: confirmed purge and allowlist promotion."""

import pytest

from src.broker.admin_control_worker import (
    AdminRequest,
    InMemoryAdminStore,
    promote_allowlist_domain,
    purge_shared_cache,
)
from src.broker.refusals import ReasonCode, Refusal


class MemRepo:
    def __init__(self):
        self.rows = []

    def put(self, record):
        self.rows.append(record)


def admin_req(**kw):
    base = {
        "principal": "secops@example.com",
        "roles": ("secops_admin",),
        "confirm_action": True,
        "confirmation_reason": "incident INC-42 response",
    }
    base.update(kw)
    return AdminRequest(**base)


def test_confirmed_purge_returns_200_payload_and_audit():
    repo, store = MemRepo(), InMemoryAdminStore()
    result = purge_shared_cache(admin_req(), repo, store)
    assert result["action"] == "shared_cache_purge"
    assert result["decision"] == "ALLOW"
    assert result["audit_id"]
    assert store.purge_count == 1
    assert len(repo.rows) == 1


@pytest.mark.parametrize(
    "override",
    [
        {"confirm_action": False},
        {"confirmation_reason": ""},
        {"confirmation_reason": "   "},
        {"roles": ("caller",)},
        {"roles": ("appsec_engineer",)},
    ],
    ids=["no-confirm", "empty-reason", "blank-reason", "caller-role", "appsec-role"],
)
def test_unconfirmed_or_non_admin_purge_refused_with_audit(override):
    repo, store = MemRepo(), InMemoryAdminStore()
    with pytest.raises(Refusal) as exc_info:
        purge_shared_cache(admin_req(**override), repo, store)
    assert exc_info.value.code == ReasonCode.REFUSED_UNAUTHORIZED_ADMIN
    assert store.purge_count == 0, "nothing is purged on a refusal"
    assert len(repo.rows) == 1, "exactly one audit row even for a refusal"
    assert repo.rows[0]["decision"] == "DENY"


def test_confirmed_promote_echoes_domain_in_payload_and_audit():
    repo, store = MemRepo(), InMemoryAdminStore()
    result = promote_allowlist_domain(admin_req(domain="docs.example.com"), repo, store)
    assert result["target"] == "docs.example.com"
    assert "docs.example.com" in store.allowlist
    assert repo.rows[0]["target"] == "docs.example.com"


def test_promote_without_confirmation_refused():
    repo, store = MemRepo(), InMemoryAdminStore()
    with pytest.raises(Refusal) as exc_info:
        promote_allowlist_domain(admin_req(domain="docs.example.com", confirm_action=False), repo, store)
    assert exc_info.value.code == ReasonCode.REFUSED_UNAUTHORIZED_ADMIN
    assert "docs.example.com" not in store.allowlist


@pytest.mark.parametrize("bad", ["", "not a domain", "-bad.com", "bad..com", "no-tld"])
def test_malformed_domain_rejected_invalid_query(bad):
    repo, store = MemRepo(), InMemoryAdminStore()
    with pytest.raises(Refusal) as exc_info:
        promote_allowlist_domain(admin_req(domain=bad), repo, store)
    assert exc_info.value.code == ReasonCode.INVALID_QUERY
    assert bad not in store.allowlist
