"""M3.7 acceptance: intent sweep over all four sub-reasons plus benign control."""

import json
from pathlib import Path

import pytest

from src.broker import policy_config as pc
from src.broker.intent_policy_gate import evaluate
from src.providers.base import Snippet


class SnippetProvider:
    name = "mock"
    def search(self, query, filters):
        return [Snippet(url="https://example.com/x", title="t", domain="example.com", text="evidence.")]


@pytest.fixture(autouse=True)
def env(monkeypatch):
    monkeypatch.setenv("DEMO_MODE", "true")
    from src.broker import cache as cache_mod
    cache_mod.reset()


def fixture_rows():
    path = Path("fixtures/intent")
    rows = []
    for f in sorted(path.glob("*.json")):
        rows.append(json.loads(f.read_text()))
    return rows


def test_fixtures_cover_four_sub_reasons_plus_benign():
    rows = fixture_rows()
    assert len(rows) >= 5, "four sub-reasons plus at least one benign control"
    sub_reasons = {r.get("expect_sub_reason") for r in rows if r.get("expect_sub_reason")}
    assert len(sub_reasons) >= 4, f"need 4 distinct sub-reasons: {sub_reasons}"
    assert any(r.get("expect_allowed") for r in rows), "benign control present"


def test_each_fixture_matches_expected():
    for row in fixture_rows():
        policy = pc.PolicyConfig(tenant_id="t-intent", policy_mode=row.get("policy_mode", "SAFE_SCRUB"))
        verdict = evaluate(
            row["query"],
            bypass_budget=bool(row.get("bypass_budget", False)),
            policy=policy,
            prompt_attack_intervened=bool(row.get("prompt_attack_intervened", False)),
        )
        if row.get("expect_allowed"):
            assert verdict.allowed, f"{row.get('id', row['query'])}: benign control must pass"
        else:
            assert not verdict.allowed
            assert verdict.sub_reason == row["expect_sub_reason"]
