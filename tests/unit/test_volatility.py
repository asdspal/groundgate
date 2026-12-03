"""M2.7 acceptance: four volatility classes with configured TTLs."""

import pytest

from src.broker.policy_config import PolicyConfig
from src.broker.refusals import Refusal
from src.broker.volatility import VolatilityClass, check_ttl_override, classify


def cfg():
    return PolicyConfig(tenant_id="t1", ttl_low_seconds=86400, ttl_medium_seconds=3600, ttl_high_seconds=300)


def test_realtime_never_caches():
    v = classify("latest stock price today", cfg())
    assert v.volatility_class == VolatilityClass.REALTIME
    assert v.ttl_seconds == 0 and v.bypass_cache


def test_high_medium_low_classes():
    assert classify("recently announced release this week", cfg()).volatility_class == VolatilityClass.HIGH
    assert classify("how does the gateway work", cfg()).volatility_class == VolatilityClass.MEDIUM
    assert classify("who originally wrote the history of the spec", cfg()).volatility_class == VolatilityClass.LOW


def test_ttls_come_from_config():
    assert classify("this week news in general terms", cfg()).ttl_seconds == 300
    assert classify("how does x work", cfg()).ttl_seconds == 3600
    assert classify("history of the definition of y", cfg()).ttl_seconds == 86400


def test_no_class_exceeds_the_one_day_cap():
    cap = 86400
    for q in ["latest stock price", "this week release", "how it works", "history of x"]:
        assert classify(q, cfg()).ttl_seconds <= cap, "OD-23 cap across all four classes"


def test_classifier_error_fails_closed_realtime():
    class BadPolicy:
        @property
        def ttl_low_seconds(self):
            raise RuntimeError("policy store down")
    v = classify("anything", BadPolicy())
    assert v.volatility_class == VolatilityClass.REALTIME and v.ttl_seconds == 0


def test_ttl_override_forbidden_on_realtime():
    v = classify("latest stock price", cfg())
    with pytest.raises(Refusal) as e:
        check_ttl_override(3600, v)
    assert e.value.code.value == "TTL_OVERRIDE_FORBIDDEN"


def test_ttl_override_allowed_on_non_realtime():
    v = classify("how does x work", cfg())
    check_ttl_override(300, v)  # no raise
