"""M1.4/M1.14: no raw PII span reaches logs, receipts or cache rows."""

import logging

import pytest

from src.broker import policy_config as pc
from src.broker.handler import handle_ground


class CountingProvider:
    def __init__(self):
        from src.providers.base import Snippet

        self.snippets = [Snippet(url="https://example.com/x", title="t", domain="example.com", text="evidence.")]

    def search(self, query, filters):
        return self.snippets


@pytest.fixture(autouse=True)
def demo_mode(monkeypatch):
    monkeypatch.setenv("DEMO_MODE", "true")


def test_no_raw_span_in_logs_or_answer(caplog):
    raw_email = "jane.doe@example.com"
    raw_key = "AKIAIOSFODNN7EXAMPLE"
    with caplog.at_level(logging.DEBUG):
        result = handle_ground(
            {
                "principal": "tenant-scrub",
                "query": f"email {raw_email} about the release",
            },
            provider=CountingProvider(),
            policy=pc.PolicyConfig(tenant_id="tenant-scrub", policy_mode=pc.SAFE_SCRUB),
        )
    log_text = "\n".join(r.getMessage() for r in caplog.records)
    assert raw_email not in log_text
    assert raw_key not in log_text
    # the answer must not leak the raw span either
    import json

    assert raw_email not in json.dumps(result)


def test_query_hash_is_one_way_and_not_the_query():
    from src.broker.logging_config import query_hash

    h = query_hash("email jane.doe@example.com")
    assert "jane.doe" not in h
    assert len(h) == 24


def test_log_event_rejects_non_whitelisted_fields():
    import logging

    from src.broker.logging_config import get_logger, log_event

    logger = get_logger("test")
    log_event(logger, logging.INFO, "test_event", correlation_id="c", tenant_id="t", reason_code="THROTTLED")
    # a raw span cannot be passed: there is no field for it
    import inspect

    params = set(inspect.signature(log_event).parameters)
    assert "query" not in params
    assert "text" not in params
    assert "span" not in params


def test_all_levels_scanned(caplog):
    """A debug-level line writes to the sink too - scan every level."""
    import logging

    from src.broker.logging_config import get_logger, log_event, query_hash

    raw = "AKIAIOSFODNN7EXAMPLE"
    logger = get_logger("groundgate.test")
    with caplog.at_level(logging.DEBUG):
        for level in (logging.DEBUG, logging.INFO, logging.WARNING, logging.ERROR):
            log_event(logger, level, "probe", correlation_id="c-1", tenant_id="t", query_h=query_hash(raw))
    for record in caplog.records:
        assert raw not in record.getMessage()
