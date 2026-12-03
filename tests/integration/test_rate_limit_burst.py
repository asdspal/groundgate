"""M1.9 burst test: concurrent tenants stay under the account ceiling."""

import concurrent.futures

import pytest

from src.broker import policy_config as pc
from src.broker.handler import handle_ground
from src.broker.rate_limiter import CAPACITY, InMemoryBucketStore
from src.broker.refusals import ReasonCode, Refusal


class SnippetProvider:
    def __init__(self):
        from src.providers.base import Snippet

        self.snippet = Snippet(url="https://example.com/x", title="t", domain="example.com", text="evidence.")

    def search(self, query, filters):
        return [self.snippet]


@pytest.fixture(autouse=True)
def demo_mode(monkeypatch):
    monkeypatch.setenv("DEMO_MODE", "true")


def test_concurrent_tenants_stay_under_account_ceiling(monkeypatch):
    """10 concurrent tenants fire 5 requests each at one shared bucket: no more
    than CAPACITY provider-admitted requests occur in the same instant, and the
    excess is THROTTLED - never queued."""
    monkeypatch.setenv("GROUNDGATE_REGION", "burst-region")
    bucket = InMemoryBucketStore()
    # freeze the clock so all 50 requests hit the same instant
    import src.broker.rate_limiter as rl

    monkeypatch.setattr(rl.time, "monotonic", lambda: 1000.0)
    # generous budget so only the rate limiter constrains
    policy = pc.PolicyConfig(tenant_id="t", hourly_budget=1000)

    admitted, throttled = 0, 0
    errors = []

    def fire(tenant):
        nonlocal admitted, throttled
        try:
            handle_ground(
                {"principal": tenant[0], "query": f"uncached burst query {tenant[1]}"},
                provider=SnippetProvider(),
                policy=policy,
                budget_store=None,
                bucket_store=bucket,
            )
            return "admitted"
        except Refusal as exc:
            if exc.code == ReasonCode.THROTTLED:
                return "throttled"
            errors.append(exc)
            return "error"

    tenants = [f"tenant-{i}" for i in range(10)]
    with concurrent.futures.ThreadPoolExecutor(max_workers=50) as pool:
        outcomes = list(pool.map(fire, [(t, i) for t in tenants for i in range(5)]))

    admitted = outcomes.count("admitted")
    throttled = outcomes.count("throttled")
    assert admitted <= CAPACITY, f"{admitted} admissions exceed the {CAPACITY}/s ceiling"
    assert throttled == 50 - admitted, "every non-admitted request is THROTTLED"
    assert not errors, f"unexpected errors: {errors}"


def test_throttled_is_immediate_fail_fast():
    """No queue growth: a burst beyond capacity returns THROTTLED at once rather
    than waiting; measured wall time stays far below one refill period."""
    import time as wallclock

    bucket = InMemoryBucketStore()
    monkeypatch_region = "ff-region"
    import src.broker.rate_limiter as rl

    for _ in range(CAPACITY):
        rl.admit(monkeypatch_region, bucket)
    start = wallclock.monotonic()
    decision = rl.admit(monkeypatch_region, bucket)
    elapsed = wallclock.monotonic() - start
    assert not decision.admitted
    assert elapsed < 0.05, f"admission took {elapsed}s - a wait queue is forbidden (OD-15)"
