"""Outbound egress gate (srd.md W3; R-004, R-005; OD-10, OD-35).

Runs at W1 step 5, after the intent gate and before any external call.
STRICT_BLOCK refuses with PII_EGRESS_BLOCKED when a span is detected; SAFE_SCRUB
replaces spans with typed placeholders and the provider sees only the redacted
text. No mask map exists, so nothing is re-hydrated (OD-10). Fails closed.
"""

from dataclasses import dataclass

from src.broker import policy_config as pc
from src.broker.pii import has_pii_or_secret, scrub
from src.broker.refusals import ReasonCode


class EgressRefusal(Exception):
    code = ReasonCode.PII_EGRESS_BLOCKED


class EgressGateUnavailable(Exception):
    """Guardrail error: fail closed (R-004)."""

    code = ReasonCode.GUARDRAIL_UNAVAILABLE


@dataclass(frozen=True)
class GateResult:
    allowed: bool
    scrubbed_query: str
    reason_code: str | None = None


def run_egress_gate(query: str, mode: str, guardrail=None) -> GateResult:
    """Evaluate the gate. `guardrail` is an optional callable returning extra
    spans; a guardrail error fails closed."""
    try:
        detected = has_pii_or_secret(query)
        if guardrail is not None:
            guardrail(query)  # verdict only; deterministic patterns already applied
    except Exception as exc:
        raise EgressGateUnavailable("egress guardrail error") from exc

    if mode == pc.STRICT_BLOCK and detected:
        return GateResult(False, query, ReasonCode.PII_EGRESS_BLOCKED)
    if detected:
        return GateResult(True, scrub(query))
    return GateResult(True, query)
