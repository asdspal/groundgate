"""CACHE_ONLY degradation (R-028). When every provider breaker is open the broker
still serves cache hits - marked degraded on the answer, the receipt and health -
but a cache miss is a refusal, never a fabricated answer. No P0 refusal code
changes (OD-3).
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class DegradedVerdict:
    degraded: bool
    reason: str = ""


def compute_degraded(routers: list) -> DegradedVerdict:
    """Degraded when every chain link's breaker is open."""
    if not routers:
        return DegradedVerdict(degraded=False)
    all_open = all(
        r.breaker.opened_at is not None and r.breaker.consecutive_failures >= 1
        for r in routers
    )
    return DegradedVerdict(degraded=all_open, reason="all provider breakers open" if all_open else "")


def mark_degraded(answer: dict, verdict: DegradedVerdict) -> dict:
    out = dict(answer)
    if verdict.degraded:
        out["degraded"] = "CACHE_ONLY"
    return out
