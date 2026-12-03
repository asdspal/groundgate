"""Single-process load harness (R-043). Every report records its environment
(local or deployed) with the numbers so a judge can compare apples to apples.
"""

import statistics
import time

WARM_HIT_BUDGET_MS = 50.0    # blueprint latency table (R-043)
MISS_OVERHEAD_BUDGET_MS = 400.0


def run_load(handler, events: list[dict], warmup: int = 2) -> dict:
    latencies = []
    for event in events[:warmup]:
        handler(event)
    for event in events:
        start = time.perf_counter()
        handler(event)
        latencies.append((time.perf_counter() - start) * 1000)
    ordered = sorted(latencies)
    p95 = ordered[int(len(ordered) * 0.95) - 1] if ordered else 0.0
    return {
        "environment": "local",
        "requests": len(latencies),
        "p50_ms": statistics.median(ordered) if ordered else 0.0,
        "p95_ms": p95,
        "max_ms": max(ordered) if ordered else 0.0,
        "warm_hit_budget_ms": WARM_HIT_BUDGET_MS,
        "miss_overhead_budget_ms": MISS_OVERHEAD_BUDGET_MS,
    }


def within_budget(report: dict, warm: bool) -> bool:
    budget = report["warm_hit_budget_ms"] if warm else report["miss_overhead_budget_ms"]
    return report["p95_ms"] <= budget
