"""M2.10 acceptance: unified TTL deletion + aggregate caps."""

import time

from src.broker.cache import CacheEntry, InMemoryVectorStore
from src.broker.retention import SHARED_TIER_CAP, TENANT_TIER_CAP, enforce_caps, sweep


def entry(key, expires_at, tenant="t1"):
    return CacheEntry(key=key, tenant_id=tenant, embedding=[1.0],
                      answer={"extract": "x", "metadata": {"m": 1}}, expires_at=expires_at)


def test_expired_entry_fully_deleted():
    store = InMemoryVectorStore()
    store.put(entry("old", time.time() - 10))
    store.put(entry("fresh", time.time() + 100))
    removed = sweep(store=store)
    assert removed == 1
    assert all(r.key != "old" for r in store.rows), "no extract, metadata or embedding survives"


def test_unexpired_survives():
    store = InMemoryVectorStore()
    store.put(entry("fresh", time.time() + 100))
    assert sweep(store=store) == 0 and len(store.rows) == 1


def test_row_without_expiry_survives():
    store = InMemoryVectorStore()
    store.put(entry("noexpiry", 0))
    assert sweep(store=store) == 0


def test_iso_string_now_accepted():
    store = InMemoryVectorStore()
    from datetime import datetime, timezone
    past = datetime(2026, 1, 1, tzinfo=timezone.utc).timestamp()
    store.put(entry("old", past))
    assert sweep(now="2026-12-03T00:00:00Z", store=store) == 1


def test_aggregate_caps_enforced_lru():
    store = InMemoryVectorStore()
    for i in range(TENANT_TIER_CAP + 5):
        store.put(entry(f"t{i}", 1000 + i, tenant="t1"))
    evicted = enforce_caps(store)
    assert evicted == 5
    assert len([r for r in store.rows if r.tenant_id != "SHARED"]) == TENANT_TIER_CAP
    keys = {r.key for r in store.rows}
    assert "t0" not in keys and "t1" not in keys, "oldest-expiring evicted first (LRU)"


def test_shared_cap_separate():
    store = InMemoryVectorStore()
    for i in range(SHARED_TIER_CAP + 3):
        store.put(entry(f"s{i}", 1000 + i, tenant="SHARED"))
    evicted = enforce_caps(store)
    assert evicted == 3
