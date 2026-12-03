"""M3.3 acceptance: health and readiness with headroom."""

from src.broker.health import health_payload, readiness_payload


def test_health_ok():
    assert health_payload()["status"] == "ok"


def test_readiness_all_green():
    out = readiness_payload({"store": lambda: True, "guardrail": lambda: True})
    assert out["ready"] and all(out["checks"].values())


def test_readiness_fails_closed_on_erroring_check():
    def boom():
        raise ConnectionError("down")
    out = readiness_payload({"store": boom, "guardrail": lambda: True})
    assert not out["ready"], "an erroring check reports not-ready, never ready-by-default"
    assert out["checks"]["store"] is False


def test_headroom_reported():
    class Budget:
        def spent(self, tenant):
            return 3.0
    class Bucket:
        def available(self):
            return 7
    out = readiness_payload({"store": lambda: True}, budget_store=Budget(), bucket_store=Bucket(), hourly_budget=10.0)
    assert out["headroom"]["budget_remaining"] == 7.0
    assert out["headroom"]["bucket_tokens"] == 7


def test_headroom_error_marks_not_ready():
    class BadBudget:
        def spent(self, tenant):
            raise RuntimeError("ledger down")
    out = readiness_payload({"store": lambda: True}, budget_store=BadBudget())
    assert not out["ready"]
    assert out["headroom"]["budget_remaining"] is None
