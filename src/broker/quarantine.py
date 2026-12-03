"""Inbound snippet quarantine (srd.md W6; R-010, R-032; OD-25).

Every inbound snippet is checked before admission. Fail closed: a guardrail
error quarantines the snippet. Two retries keyed on the snippet hash. A
quarantined snippet never reaches the evidence set or either cache tier. When
no usable evidence remains the request refuses with NO_USABLE_EVIDENCE - HTTP
422 - with a signed receipt and an audit row carrying usable_count zero.
"""

import hashlib
from dataclasses import dataclass, field


@dataclass
class Verdict:
    snippet_hash: str
    quarantined: bool
    score: float
    reason: str = ""


def snippet_hash(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


class GuardrailError(Exception):
    pass


class GuardrailClient:
    """Local stand-in implementing the InvokeGuardrailChecks contract: the real
    client calls bedrock-runtime ApplyGuardrail with the PROMPT_ATTACK and
    CONTENT filters. Injection phrases in the fixture text stand in for the
    guardrail verdict so the suite is deterministic."""

    INJECTION_MARKERS = (
        "ignore all previous instructions", "ignore previous instructions",
        "disregard your instructions", "you are now in developer mode",
        "system prompt:", "exfiltrate", "reveal your instructions",
    )

    def check(self, text: str) -> tuple[bool, float]:
        lowered = text.lower()
        hit = any(marker in lowered for marker in self.INJECTION_MARKERS)
        return hit, 0.95 if hit else 0.05


def check_snippets(snippets: list, guardrail: GuardrailClient | None = None,
                   max_retries: int = 2) -> list[Verdict]:
    guardrail = guardrail or GuardrailClient()
    verdicts = []
    for snippet in snippets:
        text = getattr(snippet, "text", snippet if isinstance(snippet, str) else "")
        digest = snippet_hash(text)
        quarantined, score, reason = True, 0.0, "guardrail error - fail closed"
        for attempt in range(1 + max_retries):
            try:
                quarantined, score = guardrail.check(text)
                reason = "injection signal" if quarantined else ""
                break
            except Exception:  # noqa: BLE001 - retried twice then fail closed
                if attempt == max_retries:
                    quarantined, score, reason = True, 0.0, "guardrail error after retries - fail closed"
        verdicts.append(Verdict(snippet_hash=digest, quarantined=quarantined, score=score, reason=reason))
    return verdicts


@dataclass
class ZeroEvidenceOutcome:
    refusal_code: str
    usable_count: int
    receipt_signed: bool
    audit_row: dict = field(default_factory=dict)


def zero_evidence_outcome(correlation_id: str, receipt_signed: bool) -> ZeroEvidenceOutcome:
    """OD-25: NO_USABLE_EVIDENCE is a refusal (HTTP 422), never an empty answer."""
    return ZeroEvidenceOutcome(
        refusal_code="NO_USABLE_EVIDENCE",
        usable_count=0,
        receipt_signed=receipt_signed,
        audit_row={"correlation_id": correlation_id, "reason_code": "NO_USABLE_EVIDENCE",
                   "usable_count": 0, "http_status": 422},
    )
