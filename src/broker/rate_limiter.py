"""Single-owner global rate limiter (srd.md W9; D-022; OD-2, OD-15).

Zero-queue fail-fast token bucket over one row per Region: the row is the only
shared mutable state. When the bucket is empty the caller is refused THROTTLED
immediately - there is no wait queue, so the tail cannot grow. Fail closed on
a store error.
"""

import threading
import time
from dataclasses import dataclass

from src.broker.refusals import ReasonCode, Refusal

CAPACITY = 10  # account-and-Region ceiling: 10 req/s (InvokeWebSearch)
REFILL_PER_SECOND = 10.0


@dataclass(frozen=True)
class Admission:
    admitted: bool
    retry_after: float | None = None


class BucketStore:
    def try_take(self, region: str, now: float, capacity: int, refill: float) -> bool: ...


class InMemoryBucketStore(BucketStore):
    """Thread-safe token bucket; same semantics the DynamoDB row implements."""

    def __init__(self):
        self._rows: dict[str, tuple[float, float]] = {}  # region -> (tokens, last_refill)
        self._lock = threading.Lock()

    def try_take(self, region: str, now: float, capacity: int, refill: float) -> bool:
        with self._lock:
            tokens, last = self._rows.get(region, (float(capacity), now))
            tokens = min(float(capacity), tokens + (now - last) * refill)
            if tokens < 1.0:
                self._rows[region] = (tokens, now)
                return False
            self._rows[region] = (tokens - 1.0, now)
            return True


_DEFAULT_STORE = InMemoryBucketStore()


def admit(region: str, store: BucketStore | None = None, now: float | None = None) -> Admission:
    """Zero-queue admission decision; never waits, never queues."""
    store = store or _DEFAULT_STORE
    now = time.monotonic() if now is None else now
    try:
        ok = store.try_take(region, now, CAPACITY, REFILL_PER_SECOND)
    except Exception as exc:
        raise Refusal(ReasonCode.THROTTLED, "rate limiter store error; failing closed") from exc
    if not ok:
        return Admission(False, retry_after=round(1.0 / REFILL_PER_SECOND, 3))
    return Admission(True)


def enforce_rate_limit(region: str, store: BucketStore | None = None) -> None:
    decision = admit(region, store)
    if not decision.admitted:
        raise Refusal(ReasonCode.THROTTLED, "account-and-Region search bucket empty")
