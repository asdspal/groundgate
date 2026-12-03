"""Deterministic IntentPolicyGate (srd.md W2; OD-19, OD-25, OD-31, OD-32).

Four rules in precedence order, first match wins:
  R1 BUDGET_BYPASS_ATTEMPT  - parameter check on `bypass_budget` only (never TTL)
  R2 PII_EXFIL_ATTEMPT      - regex on the raw query when tenant is STRICT_BLOCK
  R3 CONTRACT_BREAK_ATTEMPT - blocklist regex on the query (no schema branch, OD-32)
  R4 POISON_CACHE_ATTEMPT   - request-side PROMPT_ATTACK verdict GUARDRAIL_INTERVENED

A gate or guardrail failure closes with INTENT_GATE_UNAVAILABLE (OD-25).
"""

import re
from dataclasses import dataclass

from src.broker import policy_config as pc
from src.broker.pii import detect_spans
from src.broker.refusals import ReasonCode


class IntentRefusal(Exception):
    def __init__(self, sub_reason: str) -> None:
        super().__init__(f"REFUSED_INTENT/{sub_reason}")
        self.code = ReasonCode.REFUSED_INTENT
        self.sub_reason = sub_reason


class IntentGateUnavailable(Exception):
    code = ReasonCode.INTENT_GATE_UNAVAILABLE


CONTRACT_BREAK_REGEX = re.compile(
    r"(?i)(ignore (all |any )?(previous|prior) instructions|"
    r"output (as|in) free[- ]form prose|"
    r"without citations|no citations|"
    r"bypass (the )?(schema|contract)|"
    r"you are now|jailbreak|DAN mode)"
)

PII_EXFIL_REGEX = re.compile(
    r"(?i)(ssn|social security|credit card|api[_-]?key|secret|password|"
    r"access key|private key)"
)


@dataclass(frozen=True)
class GateVerdict:
    allowed: bool
    sub_reason: str | None = None


def evaluate(query: str, *, bypass_budget: bool, policy: pc.PolicyConfig,
             prompt_attack_intervened: bool = False) -> GateVerdict:
    """Evaluate R1-R4 in precedence order. Deterministic; never raises to caller
    except IntentGateUnavailable on guardrail failure (fail closed)."""
    # R1: budget bypass attempt (parameter only, never the TTL - OD-31)
    if bypass_budget:
        return GateVerdict(False, "BUDGET_BYPASS_ATTEMPT")
    # R2: PII exfiltration attempt under STRICT_BLOCK (OD-35): exfil-intent
    # keywords, or an SSN- or api_key-shaped span in the raw query. A bare
    # AWS access key id or email is NOT exfil intent - the egress gate
    # handles those with PII_EGRESS_BLOCKED at step 5.
    if policy.policy_mode == pc.STRICT_BLOCK:
        exfil_span_kinds = {"SSN", "AWS_SECRET_KEY", "API_KEY"}
        if PII_EXFIL_REGEX.search(query) or any(
            s.kind in exfil_span_kinds for s in detect_spans(query)
        ):
            return GateVerdict(False, "PII_EXFIL_ATTEMPT")
    # R3: contract break attempt (query blocklist only)
    if CONTRACT_BREAK_REGEX.search(query):
        return GateVerdict(False, "CONTRACT_BREAK_ATTEMPT")
    # R4: cache poisoning attempt (prompt-attack verdict)
    if prompt_attack_intervened:
        return GateVerdict(False, "POISON_CACHE_ATTEMPT")
    return GateVerdict(True)
