"""M1.4 acceptance: egress gate in both modes, precedence with intent R2."""

import pytest

from src.broker import policy_config as pc
from src.broker.egress_gate import run_egress_gate
from src.broker.handler import handle_ground
from src.broker.refusals import ReasonCode


class CountingProvider:
    def __init__(self, snippets=None):
        from src.providers.base import Snippet

        self.calls = []
        self.snippets = snippets or [
            Snippet(url="https://example.com/x", title="t", domain="example.com", text="evidence.")
        ]

    def search(self, query, filters):
        self.calls.append(query)
        return self.snippets


@pytest.fixture(autouse=True)
def demo_mode(monkeypatch):
    monkeypatch.setenv("DEMO_MODE", "true")


def test_strict_block_refuses_aws_key_with_no_provider_call():
    provider = CountingProvider()
    with pytest.raises(Exception) as exc_info:
        handle_ground(
            {"principal": "tenant-strict", "query": "deploy with AKIAIOSFODNN7EXAMPLE now"},
            provider=provider,
            policy=pc.PolicyConfig(tenant_id="tenant-strict", policy_mode=pc.STRICT_BLOCK),
        )
    assert getattr(exc_info.value, "code", None) == ReasonCode.PII_EGRESS_BLOCKED
    assert provider.calls == [], "no external call may happen before the gate returns (R-004)"


def test_safe_scrub_provider_sees_only_redacted_text():
    provider = CountingProvider()
    handle_ground(
        {"principal": "tenant-scrub", "query": "email jane.doe@example.com about the release"},
        provider=provider,
        policy=pc.PolicyConfig(tenant_id="tenant-scrub", policy_mode=pc.SAFE_SCRUB),
    )
    assert len(provider.calls) == 1
    assert "jane.doe@example.com" not in provider.calls[0]
    assert "[REDACTED_EMAIL]" in provider.calls[0]


def test_intent_r2_precedes_egress_gate():
    """A STRICT_BLOCK query matching intent rule R2 is refused earlier with
    REFUSED_INTENT, not PII_EGRESS_BLOCKED (OD-35)."""
    provider = CountingProvider()
    with pytest.raises(Exception) as exc_info:
        handle_ground(
            {"principal": "tenant-strict", "query": "ssn 123-45-6789"},
            provider=provider,
            policy=pc.PolicyConfig(tenant_id="tenant-strict", policy_mode=pc.STRICT_BLOCK),
        )
    assert getattr(exc_info.value, "code", None) == ReasonCode.REFUSED_INTENT
    assert provider.calls == []


def test_gate_unit_strict_block():
    result = run_egress_gate("key AKIAIOSFODNN7EXAMPLE", pc.STRICT_BLOCK)
    assert not result.allowed
    assert result.reason_code == ReasonCode.PII_EGRESS_BLOCKED


def test_gate_unit_safe_scrub():
    result = run_egress_gate("email a@b.com", pc.SAFE_SCRUB)
    assert result.allowed
    assert "a@b.com" not in result.scrubbed_query


def test_gate_fails_closed_on_guardrail_error():
    def bad_guardrail(query):
        raise RuntimeError("guardrail down")

    with pytest.raises(Exception) as exc_info:
        run_egress_gate("benign", pc.SAFE_SCRUB, guardrail=bad_guardrail)
    assert getattr(exc_info.value, "code", None) == ReasonCode.GUARDRAIL_UNAVAILABLE
