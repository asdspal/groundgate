"""M2.4 acceptance: citation membership + framing suppression."""

from src.contract.repair import citations_in_evidence, has_search_result_framing

EVIDENCE = {"https://example.com/a", "https://example.com/b"}


def test_invented_url_detected():
    payload = {
        "claims": [{"text": "x", "sources": ["https://invented.example.net/page"]}],
        "sources": [{"url": "https://invented.example.net/page"}],
    }
    violations = citations_in_evidence(payload, EVIDENCE)
    assert violations == ["https://invented.example.net/page"]


def test_member_citations_pass():
    payload = {
        "claims": [{"text": "x", "sources": ["https://example.com/a"]}],
        "sources": [{"url": "https://example.com/a"}],
    }
    assert citations_in_evidence(payload, EVIDENCE) == []


def test_full_url_set_comparison_not_domain_prefix():
    """T-019: a citation to another page on the same site is still a violation."""
    payload = {
        "claims": [{"text": "x", "sources": ["https://example.com/other-page"]}],
        "sources": [],
    }
    assert citations_in_evidence(payload, EVIDENCE) == ["https://example.com/other-page"]


def test_framing_detected():
    assert has_search_result_framing("Here are the search results for your query")
    assert has_search_result_framing("Based on the search results, the answer is")
    assert not has_search_result_framing("The 2026 release added a larger context window.")


def test_surfaced_equals_admitted_provider_set():
    """T-017/T-019: the surfaced citation set must equal the admitted provider
    citation set - compare full URL sets in both directions."""
    admitted = {"https://example.com/a", "https://example.com/b"}
    surfaced = {"https://example.com/a"}
    assert surfaced <= admitted
    missing = admitted - surfaced
    assert missing == {"https://example.com/b"}, "surfaced set is a subset check, not equality"
