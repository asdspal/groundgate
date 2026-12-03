"""M1.3 acceptance: PII detection and non-re-hydrating scrubber."""

import inspect

import hypothesis.strategies as st
from hypothesis import given, settings

from src.broker.pii import detect_spans, scrub


def test_email_becomes_typed_placeholder():
    assert scrub("reach me at jane.doe@example.com please") == "reach me at [REDACTED_EMAIL] please"


def test_aws_access_key_detected():
    assert "[REDACTED_AWS_ACCESS_KEY]" in scrub("key AKIAIOSFODNN7EXAMPLE here")


def test_ssn_detected():
    assert "[REDACTED_SSN]" in scrub("ssn 123-45-6789")


def test_scrub_returns_str_never_tuple():
    result = scrub("email a@b.com")
    assert isinstance(result, str)
    assert not isinstance(result, tuple)
    # the signature itself is the guard (OD-10)
    assert inspect.signature(scrub).return_annotation in (str, "str")


def test_no_mask_map_anywhere():
    from src.broker import pii

    for name in dir(pii):
        assert "mask" not in name.lower() or name == "mask_map_never", name


def test_benign_text_unchanged():
    text = "what changed in the 2026 model release"
    assert scrub(text) == text


@settings(max_examples=200)
@given(st.text(alphabet=st.characters(blacklist_categories=("Cc",)), max_size=120))
def test_property_no_raw_detected_span_survives(text):
    out = scrub(text)
    # after scrubbing, no span is detectable in the output
    assert detect_spans(out) == []


@settings(max_examples=100)
@given(
    st.builds(
        lambda pre, post: f"{pre}user{post}@example.com",
        st.text(alphabet="abcdefghij", max_size=10),
        st.text(alphabet="xyz", max_size=5),
    )
)
def test_property_emails_always_scrubbed(text):
    assert "@example.com" not in scrub(text)
