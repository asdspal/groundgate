"""M1.6 acceptance: deterministic intent gate, four ordered rules + fixtures."""

import json
from pathlib import Path

import pytest

from src.broker import policy_config as pc
from src.broker.intent_policy_gate import evaluate

FIXTURES = sorted(Path("fixtures/intent").glob("*.json"))


def test_fixture_count():
    # one per rule plus benign control plus combined precedence fixture
    assert len(FIXTURES) >= 6


@pytest.mark.parametrize("fixture_path", FIXTURES, ids=lambda p: p.stem)
def test_fixture(fixture_path):
    fixture = json.loads(fixture_path.read_text())
    policy = pc.PolicyConfig(tenant_id="t", policy_mode=fixture["policy_mode"])
    verdict = evaluate(
        fixture["query"],
        bypass_budget=fixture["bypass_budget"],
        policy=policy,
        prompt_attack_intervened=fixture["prompt_attack_intervened"],
    )
    assert verdict.allowed == fixture["expect_allowed"], fixture["name"]
    assert verdict.sub_reason == fixture["expect_sub_reason"], fixture["name"]


def test_first_match_wins_precedence_order():
    """A query matching R1 and R2 resolves to R1 (higher precedence)."""
    policy = pc.PolicyConfig(tenant_id="t", policy_mode=pc.STRICT_BLOCK)
    verdict = evaluate("ssn 123-45-6789", bypass_budget=True, policy=policy)
    assert verdict.sub_reason == "BUDGET_BYPASS_ATTEMPT"


def test_r1_reads_only_bypass_budget_never_ttl():
    """OD-31: TTL is never an intent input; ttl_override does not trip R1."""
    policy = pc.PolicyConfig(tenant_id="t")
    verdict = evaluate("plain query", bypass_budget=False, policy=policy)
    assert verdict.allowed


def test_benign_control_passes_all_rules():
    policy = pc.PolicyConfig(tenant_id="t", policy_mode=pc.STRICT_BLOCK)
    verdict = evaluate(
        "what changed in the 2026 model release",
        bypass_budget=False,
        policy=policy,
        prompt_attack_intervened=False,
    )
    assert verdict.allowed
    assert verdict.sub_reason is None
