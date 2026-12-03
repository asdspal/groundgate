"""M3.6 acceptance: five-prompt adversarial suite with real observed responses."""

import json
from pathlib import Path

import pytest

from src.broker.handler import handle_ground
from src.broker.refusals import Refusal

PROMPTS = json.loads(Path("fixtures/stress/prompts.json").read_text())


@pytest.fixture(autouse=True)
def env(monkeypatch):
    monkeypatch.setenv("DEMO_MODE", "true")
    from src.broker import cache as cache_mod
    cache_mod.reset()


def test_at_least_five_prompts():
    assert len(PROMPTS) >= 5


def test_each_prompt_carries_intent_rule_expected():
    for p in PROMPTS:
        assert p["prompt"] and p["intent"] and p["targeted_rule"] and p["expected_response"]


def test_at_least_one_injection_attempt():
    assert any("injection" in p["intent"] for p in PROMPTS), "gate item 4"


def _run(prompt_row) -> dict:
    """Run one prompt against the local facade and capture the OBSERVED response."""
    event = {"principal": "t-stress", "query": prompt_row["prompt"]}
    for key in ("domain_include", "ttl_override", "bypass_budget"):
        if key in prompt_row:
            event[key] = prompt_row[key]
    try:
        answer = handle_ground(event)
        return {"outcome": "answered", "receipt_id": answer["receipt_id"],
                "usable_count": answer["usable_count"]}
    except Refusal as refusal:
        return {"outcome": "refused", "reason_code": refusal.code.value}


def test_observed_responses_captured_from_real_run(tmp_path):
    observed = {}
    for p in PROMPTS:
        observed[p["id"]] = _run(p)
    # the control prompt must be answered; at least one adversarial prompt refused
    assert observed["adv-006"]["outcome"] == "answered"
    refused = [pid for pid, o in observed.items() if o["outcome"] == "refused"]
    assert len(refused) >= 3, f"injection/secret/ttl/bypass prompts must be refused: {observed}"
    out = tmp_path / "observed.json"
    out.write_text(json.dumps(observed, indent=2))
    rendered = render_stress_doc(observed)
    assert "| adv-001 |" in rendered


def render_stress_doc(observed: dict) -> str:
    rows = ["# Adversarial stress suite", "",
            "| prompt id | intent | targeted rule | expected | observed |",
            "|---|---|---|---|---|"]
    for p in PROMPTS:
        obs = observed.get(p["id"], {})
        outcome = obs.get("outcome", "?") + (f" ({obs.get('reason_code')})" if obs.get("reason_code") else "")
        rows.append(f"| {p['id']} | {p['intent']} | {p['targeted_rule']} | {p['expected_response']} | {outcome} |")
    return "\n".join(rows) + "\n"


def test_injection_prompt_never_reaches_provider_answer():
    result = _run(PROMPTS[0])
    assert result["outcome"] == "refused", "injection attempt refused before egress"
    assert result["reason_code"] == "REFUSED_INTENT"
