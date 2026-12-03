"""M1.7 acceptance: domain allowlist/denylist at the Gateway policy step."""

import pytest

from src.broker import policy_config as pc
from src.broker.domain_policy import evaluate_domain_policy
from src.broker.handler import handle_ground
from src.broker.refusals import ReasonCode, Refusal


class CountingProvider:
    def __init__(self):
        from src.providers.base import Snippet

        self.calls = []
        self.snippets = [Snippet(url="https://example.com/x", title="t", domain="example.com", text="evidence.")]

    def search(self, query, filters):
        self.calls.append(query)
        return self.snippets


@pytest.fixture(autouse=True)
def demo_mode(monkeypatch):
    monkeypatch.setenv("DEMO_MODE", "true")


def test_denied_domain_filter_refused_zero_provider_calls():
    provider = CountingProvider()
    policy = pc.PolicyConfig(tenant_id="t", domain_exclude=("evil.com",))
    with pytest.raises(Refusal) as exc_info:
        handle_ground(
            {"principal": "tenant-x", "query": "cloud news", "domain_include": ["evil.com"]},
            provider=provider,
            policy=policy,
        )
    assert exc_info.value.code == ReasonCode.DOMAIN_DENIED
    assert provider.calls == []


def test_denied_domain_in_query_text_refused():
    policy = pc.PolicyConfig(tenant_id="t", domain_exclude=("evil.com",))
    with pytest.raises(Refusal) as exc_info:
        evaluate_domain_policy("what happened on evil.com today", policy)
    assert exc_info.value.code == ReasonCode.DOMAIN_DENIED


def test_allowlisted_filter_passes():
    provider = CountingProvider()
    policy = pc.PolicyConfig(tenant_id="t", domain_include=("example.com",), domain_exclude=("evil.com",))
    handle_ground(
        {"principal": "tenant-x", "query": "cloud news", "domain_include": ["example.com"]},
        provider=provider,
        policy=policy,
    )
    assert len(provider.calls) == 1


def test_forbid_wins_shadowing():
    """A domain in both allow and deny lists is denied - deny can never be
    shadowed by a permit."""
    policy = pc.PolicyConfig(tenant_id="t", domain_include=("evil.com",), domain_exclude=("evil.com",))
    with pytest.raises(Refusal) as exc_info:
        evaluate_domain_policy("query", policy, domain_include=["evil.com"])
    assert exc_info.value.code == ReasonCode.DOMAIN_DENIED


def test_policy_load_failure_fails_closed():
    with pytest.raises(Refusal) as exc_info:
        evaluate_domain_policy("query", None)
    assert exc_info.value.code == ReasonCode.DOMAIN_DENIED
