"""Conflicting-sources gate (R-029) - P1 configuration only.

The gate is OFF in the P0 configuration: P0 answers keep the OD-30 status
(UNVERIFIED_NO_CORROBORATION) and the P0 refusal taxonomy is unchanged (OD-3).
When enabled, two trusted sources disagreeing on the same claim yield
CONFLICTING_SOURCES as a corroboration status (surfaced, not a P0 refusal).
"""

import re
from dataclasses import dataclass

P0_STATUS = "UNVERIFIED_NO_CORROBORATION"  # OD-30 fixed value for every P0 answer
P1_CONFLICT_STATUS = "CONFLICTING_SOURCES"
CORROBORATED_STATUS = "CORROBORATED"

TRUSTED_TIERS = {"high", "medium"}

_GATE_ENABLED = False  # P0 default: off (OD-3)


def enable_gate(enabled: bool) -> None:
    global _GATE_ENABLED
    _GATE_ENABLED = enabled


@dataclass(frozen=True)
class CorroborationVerdict:
    status: str
    conflicting_claims: list[str]


def _numbers(text: str) -> set[str]:
    return set(re.findall(r"\b\d[\d,.]*\b", text))


def corroborate(claims: list[dict], evidence: list[dict], enabled: bool | None = None) -> CorroborationVerdict:
    """Compare claims across trusted sources. Disagreement detection is
    conservative: same subject keywords but disjoint numeric facts across two
    trusted domains."""
    on = _GATE_ENABLED if enabled is None else enabled
    if not on:
        return CorroborationVerdict(status=P0_STATUS, conflicting_claims=[])
    trusted = [e for e in evidence if e.get("trust_tier") in TRUSTED_TIERS]
    conflicts = []
    for i, left in enumerate(trusted):
        for right in trusted[i + 1:]:
            if left.get("domain") == right.get("domain"):
                continue
            ln, rn = _numbers(left.get("text", "")), _numbers(right.get("text", ""))
            shared_words = set(left.get("text", "").lower().split()) & set(right.get("text", "").lower().split())
            topical = len(shared_words - {"the", "a", "of", "and", "is", "in"}) >= 3
            if topical and ln and rn and ln.isdisjoint(rn):
                conflicts.append(f"{left['domain']} vs {right['domain']}")
    if conflicts:
        return CorroborationVerdict(status=P1_CONFLICT_STATUS, conflicting_claims=conflicts)
    if len({e.get("domain") for e in trusted}) >= 2:
        return CorroborationVerdict(status=CORROBORATED_STATUS, conflicting_claims=[])
    return CorroborationVerdict(status=P0_STATUS, conflicting_claims=[])
