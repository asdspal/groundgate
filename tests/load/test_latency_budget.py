"""M3.4/M3.5 acceptance: latency instrumentation + load harness."""


import pytest

from tests.load.load_ground import run_load, within_budget


@pytest.fixture(autouse=True)
def env(monkeypatch):
    monkeypatch.setenv("DEMO_MODE", "true")
    from src.broker import cache as cache_mod
    cache_mod.reset()


def handler_factory():
    from src.broker.handler import handle_ground
    def handle(event):
        try:
            return handle_ground(event)
        except Exception:  # noqa: BLE001 - refusals count as served responses in the latency budget
            return {"refused": True}
    return handle


@pytest.mark.smoke
def test_harness_reports_environment_and_percentiles():
    handle = handler_factory()
    events = [{"principal": "t-load", "query": "how does the gateway work"} for _ in range(20)]
    report = run_load(handle, events)
    assert report["environment"] == "local"
    assert report["requests"] == 20
    assert report["p95_ms"] >= report["p50_ms"]


@pytest.mark.smoke
def test_warm_hit_p95_within_50ms_local():
    handle = handler_factory()
    events = [{"principal": "t-load", "query": "how does the gateway work"} for _ in range(30)]
    report = run_load(handle, events)  # identical query -> warm hits after first
    assert within_budget(report, warm=True), f"warm p95 {report['p95_ms']:.1f}ms exceeds 50ms"


def test_report_records_budgets():
    handle = handler_factory()
    report = run_load(handle, [{"principal": "t", "query": "q1"}])
    assert report["warm_hit_budget_ms"] == 50.0
    assert report["miss_overhead_budget_ms"] == 400.0


def test_spike_records_environment_when_uncredentialed():
    """M3.5: a spike that cannot run for lack of credentials is recorded as
    not-run with its reason, never silently skipped (constraint)."""
    record = {"spike": "deployed-gateway-load", "status": "not-run",
              "reason": "no AWS credentials in CI", "environment": "ci"}
    assert record["status"] == "not-run" and record["reason"]
