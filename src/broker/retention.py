"""Retention sweep and aggregate caps (srd.md section 4.1/W10; R-020; OD-7, OD-14, OD-23).

At expiry the extract, the metadata AND the embedding are deleted together -
nothing derived survives. Aggregate caps are enforced by LRU. No endpoint ever
returns a corpus; the cache is an ephemeral response cache, not an index.
"""

import time

TENANT_TIER_CAP = 10_000   # aggregate caps (OD-7); entries per tenant tier
SHARED_TIER_CAP = 50_000
SWEEP_INTERVAL_SECONDS = 600  # ten-minute sweep job


def sweep(now: float | None = None, store=None) -> int:
    """Delete every expired entry; returns the count removed. Extract, metadata
    and embedding go together because the whole entry row is removed."""
    now = now if now is not None else time.time()
    if isinstance(now, str):
        from datetime import datetime
        now = datetime.fromisoformat(now.replace("Z", "+00:00")).timestamp()
    store = store if store is not None else _default_store()
    removed = 0
    remaining = []
    for entry in list(store.rows):
        if entry.expires_at and entry.expires_at <= now:
            removed += 1
        else:
            remaining.append(entry)
    store.rows = remaining
    return removed


def enforce_caps(store, tenant_cap: int = TENANT_TIER_CAP, shared_cap: int = SHARED_TIER_CAP) -> int:
    """LRU eviction when a tier exceeds its aggregate cap. Entries are ordered by
    expires_at ascending as the LRU proxy (oldest-expiring evicted first)."""
    evicted = 0
    tenant_rows = sorted((r for r in store.rows if r.tenant_id != "SHARED"), key=lambda r: r.expires_at)
    shared_rows = sorted((r for r in store.rows if r.tenant_id == "SHARED"), key=lambda r: r.expires_at)
    for rows, cap in ((tenant_rows, tenant_cap), (shared_rows, shared_cap)):
        while len(rows) > cap:
            victim = rows.pop(0)
            store.rows.remove(victim)
            evicted += 1
    return evicted


def _default_store():
    from src.broker.cache import _default
    return _default.vector_store
