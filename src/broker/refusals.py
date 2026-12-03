"""Unified refusal taxonomy (srd.md section 7; OD-17, OD-25, OD-34).

Fourteen codes; keyed on the code, never on the HTTP status (two pairs share 403/503).
"""

from enum import StrEnum


class ReasonCode(StrEnum):
    INVALID_QUERY = "INVALID_QUERY"
    PII_EGRESS_BLOCKED = "PII_EGRESS_BLOCKED"
    DOMAIN_DENIED = "DOMAIN_DENIED"
    BUDGET_EXCEEDED = "BUDGET_EXCEEDED"
    TTL_OVERRIDE_FORBIDDEN = "TTL_OVERRIDE_FORBIDDEN"
    REFUSED_INTENT = "REFUSED_INTENT"
    CONTRACT_VIOLATION = "CONTRACT_VIOLATION"
    THROTTLED = "THROTTLED"
    PROVIDER_UNAVAILABLE = "PROVIDER_UNAVAILABLE"
    REFUSED_UNAUTHORIZED_ADMIN = "REFUSED_UNAUTHORIZED_ADMIN"
    NO_USABLE_EVIDENCE = "NO_USABLE_EVIDENCE"
    INTENT_GATE_UNAVAILABLE = "INTENT_GATE_UNAVAILABLE"
    RECEIPT_SIGNING_FAILED = "RECEIPT_SIGNING_FAILED"
    GUARDRAIL_UNAVAILABLE = "GUARDRAIL_UNAVAILABLE"


CODE_TO_HTTP: dict[ReasonCode, int] = {
    ReasonCode.INVALID_QUERY: 400,
    ReasonCode.PII_EGRESS_BLOCKED: 403,
    ReasonCode.DOMAIN_DENIED: 403,
    ReasonCode.BUDGET_EXCEEDED: 403,
    ReasonCode.TTL_OVERRIDE_FORBIDDEN: 403,
    ReasonCode.REFUSED_INTENT: 403,
    ReasonCode.CONTRACT_VIOLATION: 403,
    ReasonCode.THROTTLED: 429,
    ReasonCode.PROVIDER_UNAVAILABLE: 503,
    ReasonCode.REFUSED_UNAUTHORIZED_ADMIN: 403,
    ReasonCode.NO_USABLE_EVIDENCE: 422,
    ReasonCode.INTENT_GATE_UNAVAILABLE: 503,
    ReasonCode.RECEIPT_SIGNING_FAILED: 500,
    ReasonCode.GUARDRAIL_UNAVAILABLE: 503,
}

INTENT_SUB_REASONS = (
    "POISON_CACHE_ATTEMPT",
    "BUDGET_BYPASS_ATTEMPT",
    "PII_EXFIL_ATTEMPT",
    "CONTRACT_BREAK_ATTEMPT",
)


def http_status(code: ReasonCode) -> int:
    if not isinstance(code, ReasonCode):
        raise TypeError(f"unknown reason code: {code}")
    return CODE_TO_HTTP[code]


def error_envelope(code: ReasonCode, message: str, correlation_id: str | None) -> dict:
    """REST error envelope of design-spec.md D-027. No free-text reason field."""
    return {
        "code": str(code),
        "message": message,
        "reason": str(code),
        "correlation_id": correlation_id,
        "retry_after": None,
    }


class Refusal(Exception):
    """A taxonomy refusal raised through the pipeline; the REST/MCP surface
    renders it and exactly one audit row is written (R-042)."""

    def __init__(self, code: "ReasonCode", message: str = "") -> None:
        super().__init__(message or str(code))
        self.code = ReasonCode(code)
        self.message = message or str(code)
