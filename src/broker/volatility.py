"""Volatility classifier (srd.md W1 step 3; R-009; OD-13, OD-31).

Fail closed: a timeout or error forces REALTIME with TTL zero and a full cache
bypass — the failure path is the safe path. The classifier never raises.
"""

import re
from dataclasses import dataclass
from enum import StrEnum


class VolatilityClass(StrEnum):
    REALTIME = "REALTIME"
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"


REALTIME_HINTS = re.compile(
    r"(?i)\b(today|now|right now|breaking|live|current|currently|latest news|"
    r"stock price|weather|score|just announced|this minute|as of now)\b"
)
HIGH_HINTS = re.compile(r"(?i)\b(this week|recent|newly|release|announced|updated|2026)\b")
LOW_HINTS = re.compile(r"(?i)\b(histor|definition of|what is a|who wrote|originally|canonical)\b")


@dataclass(frozen=True)
class Volatility:
    volatility_class: VolatilityClass
    ttl_seconds: int

    @property
    def bypass_cache(self) -> bool:
        return self.ttl_seconds == 0


def _classify_inner(query: str, ttl_low: int, ttl_medium: int, ttl_high: int) -> Volatility:
    if REALTIME_HINTS.search(query):
        return Volatility(VolatilityClass.REALTIME, 0)
    if HIGH_HINTS.search(query):
        return Volatility(VolatilityClass.HIGH, ttl_high)
    if LOW_HINTS.search(query):
        return Volatility(VolatilityClass.LOW, ttl_low)
    return Volatility(VolatilityClass.MEDIUM, ttl_medium)


def classify(query: str, policy) -> Volatility:
    """Classify the query. Any error forces REALTIME/TTL-0 (OD-13)."""
    try:
        return _classify_inner(
            query, policy.ttl_low_seconds, policy.ttl_medium_seconds, policy.ttl_high_seconds
        )
    except Exception:  # noqa: BLE001 - fail closed to REALTIME
        return Volatility(VolatilityClass.REALTIME, 0)


def check_ttl_override(ttl_override, volatility: Volatility) -> None:
    """Gateway policy decision (OD-31): a positive override on a REALTIME query
    is refused with TTL_OVERRIDE_FORBIDDEN - a policy refusal, not an intent rule."""
    from src.broker.refusals import ReasonCode, Refusal

    if ttl_override and volatility.volatility_class == VolatilityClass.REALTIME:
        raise Refusal(ReasonCode.TTL_OVERRIDE_FORBIDDEN, "ttl_override forbidden on a REALTIME query")
