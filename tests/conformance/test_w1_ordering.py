"""Conformance: W1 step order matches srd.md, and cache hits skip the rate limiter."""


import pytest

from src.broker import policy_config as pc
from src.broker.handler import handle_ground
from src.providers.base import Snippet


@pytest.fixture(autouse=True)
def env(monkeypatch):
    monkeypatch.setenv("DEMO_MODE", "true")
    from src.broker import cache as cache_mod
    cache_mod.reset()


class SnippetProvider:
    name = "mock"
    def search(self, query, filters):
        return [Snippet(url="https://example.com/x", title="t", domain="example.com", text="evidence.")]


def test_rate_limiter_not_touched_on_cache_hit(monkeypatch):
    policy = pc.PolicyConfig(tenant_id="t-order")
    first = handle_ground({"principal": "t-order", "query": "how does the gateway work"},
                          provider=SnippetProvider(), policy=policy)
    assert first["cache_tier"] == "miss"

    calls = {"rate_limit": 0}
    import src.broker.handler as h
    original = h.enforce_rate_limit

    def counting(*args, **kwargs):
        calls["rate_limit"] += 1
        return original(*args, **kwargs)

    monkeypatch.setattr(h, "enforce_rate_limit", counting)
    second = handle_ground({"principal": "t-order", "query": "how does the gateway work"},
                           provider=SnippetProvider(), policy=policy)
    assert second["cache_tier"] in {"tenant_exact", "tenant_semantic"}
    assert calls["rate_limit"] == 0, (
        "SRD W1: cache_lookup (step 7) precedes global_rate_limiter (step 8); "
        "a cache hit must not consume rate-limit tokens")


def test_rate_limiter_enforced_on_miss(monkeypatch):
    calls = {"rate_limit": 0}
    import src.broker.handler as h
    original = h.enforce_rate_limit

    def counting(*args, **kwargs):
        calls["rate_limit"] += 1
        return original(*args, **kwargs)

    monkeypatch.setattr(h, "enforce_rate_limit", counting)
    policy = pc.PolicyConfig(tenant_id="t-order2")
    handle_ground({"principal": "t-order2", "query": "novel query never cached"},
                  provider=SnippetProvider(), policy=policy)
    assert calls["rate_limit"] == 1, "a cache miss still passes through the rate limiter"


def test_refusal_steps_still_precede_cache():
    """Intent gate runs before cache even when the same query text is cached."""
    from src.broker import cache as cache_mod
    cache_mod.put_exact("t-order3", "what is a database", {"answer": "cached"})
    with pytest.raises(Exception) as e:
        handle_ground({"principal": "t-order3", "query": "what is a database", "bypass_budget": True},
                      provider=SnippetProvider(), policy=pc.PolicyConfig(tenant_id="t-order3"))
    assert "REFUSED_INTENT" in str(type(e.value).__name__) or getattr(e.value, "code", None) is not None
