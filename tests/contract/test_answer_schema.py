"""Contract tests for the answer envelope schema (M0.3)."""


from src.contract.validator import validate_answer

VALID_ANSWER = {
    "answer": "The 2026 model release added a larger context window.",
    "claims": [
        {
            "text": "The 2026 model release added a larger context window.",
            "sources": ["https://example.com/release-notes"],
        }
    ],
    "sources": [
        {
            "url": "https://example.com/release-notes",
            "title": "2026 release notes",
            "domain": "example.com",
            "trust_tier": "medium",
            "published_at": None,
        }
    ],
    "receipt_id": "rcpt-test-0001",
    "corroboration_status": "UNVERIFIED_NO_CORROBORATION",
    "volatility_class": "MEDIUM",
    "cache_tier": "miss",
    "usable_count": 1,
    "correlation_id": "corr-test-0001",
}


def test_valid_answer_passes():
    assert validate_answer(VALID_ANSWER) == []


def test_missing_receipt_id_rejected():
    payload = {k: v for k, v in VALID_ANSWER.items() if k != "receipt_id"}
    errors = validate_answer(payload)
    assert errors, "missing receipt_id must be rejected"
    assert any("receipt_id" in e for e in errors)


def test_extra_property_rejected():
    payload = {**VALID_ANSWER, "output_schema": {"type": "object"}}
    errors = validate_answer(payload)
    assert errors, "additionalProperties must be false (OD-32)"


def test_claim_without_source_rejected():
    payload = dict(VALID_ANSWER)
    payload["claims"] = [{"text": "unsourced claim", "sources": []}]
    errors = validate_answer(payload)
    assert errors, "a claim must cite at least one URL (R-017/R-019)"


def test_claims_must_be_nonempty():
    payload = dict(VALID_ANSWER)
    payload["claims"] = []
    assert validate_answer(payload)
