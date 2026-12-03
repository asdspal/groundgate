"""Health and readiness (R-034). Readiness fails closed: an unreachable check
reports not-ready, never ready-by-default. Headroom comes from the budget and
bucket stores so operators see capacity before exhaustion.
"""

import time

READY_TTL_SECONDS = 5


def health_payload() -> dict:
    return {"status": "ok", "time": int(time.time())}


def readiness_payload(checks: dict, budget_store=None, bucket_store=None,
                      tenant: str = "system", hourly_budget: float = 10.0) -> dict:
    results = {}
    ready = True
    for name, check in checks.items():
        try:
            results[name] = bool(check())
        except Exception:  # noqa: BLE001 - fail closed: an erroring check is not-ready
            results[name] = False
        ready = ready and results[name]
    headroom = {}
    if budget_store is not None:
        try:
            spent = budget_store.spent(tenant) if hasattr(budget_store, "spent") else 0.0
            headroom["budget_remaining"] = max(0.0, hourly_budget - spent)
        except Exception:  # noqa: BLE001
            headroom["budget_remaining"] = None
            ready = False
    if bucket_store is not None:
        try:
            headroom["bucket_tokens"] = bucket_store.available() if hasattr(bucket_store, "available") else None
        except Exception:  # noqa: BLE001
            headroom["bucket_tokens"] = None
            ready = False
    return {"ready": ready, "checks": results, "headroom": headroom}
