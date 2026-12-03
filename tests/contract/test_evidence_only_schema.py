"""M2.3 acceptance: frozen schema + one-shot repair."""

import pytest

from src.contract.repair import ContractViolation, repair_once, validate_with_repair

EVIDENCE = {"https://example.com/a", "https://example.com/b"}


def valid_payload():
    return {
        "answer": "claim text",
        "claims": [{"text": "claim text", "sources": ["https://example.com/a"]}],
        "sources": [{"url": "https://example.com/a", "title": "t", "domain": "example.com", "trust_tier": "medium", "published_at": None}],
        "receipt_id": "r-1",
        "corroboration_status": "UNVERIFIED_NO_CORROBORATION",
        "volatility_class": "MEDIUM",
        "cache_tier": "miss",
        "usable_count": 1,
        "correlation_id": "c-1",
    }


def test_valid_payload_passes():
    assert validate_with_repair(valid_payload(), EVIDENCE)


def test_claim_without_source_rejected_after_repair():
    payload = valid_payload()
    payload["claims"] = [{"text": "unsourced", "sources": []}]
    payload["sources"] = []
    with pytest.raises(ContractViolation):
        validate_with_repair(payload, EVIDENCE)


def test_extra_top_level_field_rejected():
    payload = valid_payload()
    payload["extra_field"] = "nope"
    with pytest.raises(ContractViolation):
        validate_with_repair(payload, EVIDENCE)


def test_caller_output_schema_never_accepted():
    payload = valid_payload()
    payload["output_schema"] = {"type": "object"}
    with pytest.raises(ContractViolation):
        validate_with_repair(payload, EVIDENCE)


def test_repair_drops_unsourced_claims_once():
    payload = valid_payload()
    payload["claims"].append({"text": "invented claim", "sources": ["https://invented.example.net/x"]})
    payload["usable_count"] = 1
    repaired = validate_with_repair(payload, EVIDENCE)
    assert all("invented" not in c["text"] for c in repaired["claims"])
    urls = {u for c in repaired["claims"] for u in c["sources"]}
    assert urls <= EVIDENCE, "repair never adds a source outside the evidence set"


def test_repair_never_invents_citations():
    payload = valid_payload()
    payload["claims"] = [{"text": "x", "sources": ["https://bogus.example.org"]}]
    repaired = repair_once(payload, EVIDENCE)
    assert "https://bogus.example.org" not in {u for c in repaired["claims"] for u in c.get("sources", [])}
