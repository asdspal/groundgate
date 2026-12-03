"""M1.2 acceptance: taxonomy mapping and audit writer."""

import pytest

from src.broker.audit import write_audit_row
from src.broker.refusals import CODE_TO_HTTP, ReasonCode, error_envelope, http_status

EXPECTED = {
    "INVALID_QUERY": 400, "PII_EGRESS_BLOCKED": 403, "DOMAIN_DENIED": 403,
    "BUDGET_EXCEEDED": 403, "TTL_OVERRIDE_FORBIDDEN": 403, "REFUSED_INTENT": 403,
    "CONTRACT_VIOLATION": 403, "THROTTLED": 429, "PROVIDER_UNAVAILABLE": 503,
    "REFUSED_UNAUTHORIZED_ADMIN": 403, "NO_USABLE_EVIDENCE": 422,
    "INTENT_GATE_UNAVAILABLE": 503, "RECEIPT_SIGNING_FAILED": 500, "GUARDRAIL_UNAVAILABLE": 503,
}


class MemRepo:
    def __init__(self):
        self.rows = []

    def put(self, record):
        self.rows.append(record)


def test_fourteen_codes_match_srd():
    assert len(list(ReasonCode)) == 14
    for name, status in EXPECTED.items():
        assert http_status(ReasonCode[name]) == status


def test_shared_statuses_do_not_collapse():
    forbidden = [c for c, s in CODE_TO_HTTP.items() if s == 403]
    assert len(forbidden) == 7
    assert len(set(forbidden)) == 7


def test_unknown_code_raises():
    with pytest.raises(TypeError):
        http_status("NOT_A_CODE")


def test_refusal_writes_exactly_one_audit_row():
    repo = MemRepo()
    write_audit_row(repo, {"reason_code": ReasonCode.THROTTLED, "correlation_id": "c-1"})
    assert len(repo.rows) == 1
    assert repo.rows[0]["reason_code"] == ReasonCode.THROTTLED
    assert repo.rows[0]["correlation_id"] == "c-1"


def test_audit_rejects_unknown_reason_code():
    with pytest.raises(ValueError):
        write_audit_row(MemRepo(), {"reason_code": "INVENTED"})


def test_error_envelope_shape():
    env = error_envelope(ReasonCode.THROTTLED, "bucket empty", "c-9")
    assert env["code"] == "THROTTLED"
    assert env["correlation_id"] == "c-9"
    assert set(env) == {"code", "message", "reason", "correlation_id", "retry_after"}
