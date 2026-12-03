"""M1.5 acceptance: volatility classification, fail-closed REALTIME, TTL override."""

import pytest

from src.broker import policy_config as pc
from src.broker.handler import handle_ground
from src.broker.refusals import ReasonCode
from src.broker.volatility import VolatilityClass, check_ttl_override, classify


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


def policy():
    return pc.PolicyConfig(tenant_id="t")


def test_realtime_class_has_ttl_zero_and_bypasses():
    v = classify("what is the breaking news right now", policy())
    assert v.volatility_class == VolatilityClass.REALTIME
    assert v.ttl_seconds == 0
    assert v.bypass_cache


def test_classifier_error_forces_realtime():
    class BadPolicy:
        @property
        def ttl_low_seconds(self):
            raise RuntimeError("classifier backend down")

        ttl_medium_seconds = 0
        ttl_high_seconds = 0

    v = classify("anything", BadPolicy())
    assert v.volatility_class == VolatilityClass.REALTIME
    assert v.ttl_seconds == 0


def test_classifier_never_raises():
    v = classify("plain query", policy())
    assert v.volatility_class in list(VolatilityClass)


def test_ttl_override_on_realtime_refused_no_provider_call():
    provider = CountingProvider()
    with pytest.raises(Exception) as exc_info:
        handle_ground(
            {"principal": "tenant-x", "query": "breaking news right now", "ttl_override": 3600},
            provider=provider,
            policy=policy(),
        )
    assert getattr(exc_info.value, "code", None) == ReasonCode.TTL_OVERRIDE_FORBIDDEN
    assert provider.calls == [], "no cache read or provider call on a policy refusal"


def test_ttl_override_on_non_realtime_passes():
    check_ttl_override(3600, classify("what is a database", policy()))  # LOW; no raise


def test_zero_override_is_not_an_override():
    check_ttl_override(0, classify("breaking news now", policy()))  # zero is not positive
