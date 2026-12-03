"""M4.3 acceptance: CONFLICTING_SOURCES in P1 config only."""

from src.broker.corroboration import (
    CORROBORATED_STATUS,
    P0_STATUS,
    P1_CONFLICT_STATUS,
    corroborate,
)


def trusted(domain, text):
    return {"domain": domain, "text": text, "trust_tier": "high"}


def test_p0_gate_off_by_default():
    evidence = [trusted("a.example.com", "the release costs 100 dollars per seat"),
                trusted("b.example.com", "the release costs 200 dollars per seat")]
    verdict = corroborate([], evidence, enabled=False)
    assert verdict.status == P0_STATUS, "P0 path unchanged - OD-30 fixed value"


def test_conflicting_trusted_sources_detected():
    evidence = [trusted("a.example.com", "the release costs 100 dollars per seat"),
                trusted("b.example.com", "the release costs 200 dollars per seat")]
    verdict = corroborate([], evidence, enabled=True)
    assert verdict.status == P1_CONFLICT_STATUS
    assert verdict.conflicting_claims


def test_agreeing_sources_corroborated():
    evidence = [trusted("a.example.com", "the release costs 100 dollars per seat"),
                trusted("b.example.com", "the release costs 100 dollars per seat")]
    verdict = corroborate([], evidence, enabled=True)
    assert verdict.status == CORROBORATED_STATUS


def test_single_trusted_source_stays_p0_status():
    evidence = [trusted("a.example.com", "the release costs 100 dollars")]
    verdict = corroborate([], evidence, enabled=True)
    assert verdict.status == P0_STATUS


def test_untrusted_sources_not_compared():
    evidence = [
        {"domain": "a.example.com", "text": "costs 100 dollars per seat license", "trust_tier": "low"},
        {"domain": "b.example.com", "text": "costs 200 dollars per seat license", "trust_tier": "low"},
    ]
    verdict = corroborate([], evidence, enabled=True)
    assert verdict.status == P0_STATUS


def test_same_domain_not_a_conflict():
    evidence = [trusted("a.example.com", "the price is 100 dollars per seat"),
                trusted("a.example.com", "the price is 200 dollars per seat")]
    verdict = corroborate([], evidence, enabled=True)
    assert verdict.status != P1_CONFLICT_STATUS


def test_p0_taxonomy_not_extended():
    from src.broker.refusals import CODE_TO_HTTP
    assert len(CODE_TO_HTTP) == 14, "CONFLICTING_SOURCES is a corroboration status, not a new P0 refusal code"
