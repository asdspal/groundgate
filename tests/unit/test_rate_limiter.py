"""M1.9 unit/property tests: zero-queue fail-fast token bucket."""

import hypothesis.strategies as st
from hypothesis import given, settings

from src.broker.rate_limiter import CAPACITY, InMemoryBucketStore, admit


def test_first_admission_succeeds():
    assert admit("us-west-2", InMemoryBucketStore()).admitted


def test_bucket_exhausts_at_capacity():
    store = InMemoryBucketStore()
    results = [admit("r", store, now=1000.0).admitted for _ in range(CAPACITY + 5)]
    assert sum(results) == CAPACITY
    assert not results[-1]


def test_refill_restores_admission():
    store = InMemoryBucketStore()
    for _ in range(CAPACITY):
        admit("r", store, now=1000.0)
    assert not admit("r", store, now=1000.0).admitted
    # one second later ten tokens have refilled
    assert admit("r", store, now=1001.0).admitted


def test_throttled_carries_retry_after():
    store = InMemoryBucketStore()
    for _ in range(CAPACITY):
        admit("r", store, now=1000.0)
    decision = admit("r", store, now=1000.0)
    assert decision.retry_after is not None and decision.retry_after > 0


def test_one_row_per_region():
    store = InMemoryBucketStore()
    for _ in range(CAPACITY):
        admit("region-a", store, now=1000.0)
    # region-b has its own bucket row and is unaffected
    assert admit("region-b", store, now=1000.0).admitted


def test_zero_queue_no_waiting():
    """The admit call is a pure decision: it returns immediately with no sleep
    and no queue; there is no wait path in the module at all."""
    import inspect

    import src.broker.rate_limiter as rl

    source = inspect.getsource(rl)
    assert "sleep" not in source
    assert "import queue" not in source
    assert "Queue(" not in source
    assert ".join()" not in source


@settings(max_examples=100)
@given(st.integers(min_value=1, max_value=40))
def test_property_never_more_than_capacity_admissions_instantaneously(burst):
    store = InMemoryBucketStore()
    results = [admit("r", store, now=500.0).admitted for _ in range(burst)]
    assert sum(results) <= CAPACITY


@settings(max_examples=50)
@given(st.floats(min_value=0.0, max_value=5.0))
def test_property_refill_bounds(time_delta):
    store = InMemoryBucketStore()
    for _ in range(CAPACITY):
        admit("r", store, now=1000.0)
    later = admit("r", store, now=1000.0 + time_delta).admitted
    if time_delta < 0.1:
        assert not later, "less than one token refilled: must still be empty"
