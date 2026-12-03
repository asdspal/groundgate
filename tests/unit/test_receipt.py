"""M2.13 acceptance: synchronous receipt signing + verification."""

import copy

import pytest

from src.broker.receipt_sign import (
    KmsSigner,
    canonical,
    sign_receipt,
    verify_receipt,
)
from src.broker.refusals import ReasonCode, Refusal


def fields():
    return {
        "correlation_id": "corr-1",
        "tenant_id": "tenant-demo",
        "provider": "InvokeWebSearch",
        "evidence_refs": ["sha256:aaa", "sha256:bbb"],
        "citation_urls": ["https://docs.aws.amazon.com/x"],
        "cache_tier": "miss",
        "volatility_class": "MEDIUM",
        "usable_count": 2,
        "scrubbed_query_hash": "deadbeef",
    }


def test_signed_receipt_verifies():
    receipt = sign_receipt(fields())
    assert receipt.receipt_id and verify_receipt(receipt)


def test_tampering_invalidates():
    receipt = sign_receipt(fields())
    original = copy.deepcopy(receipt)
    receipt.citation_urls = ["https://evil.example.net/x"]
    assert not verify_receipt(receipt)
    assert verify_receipt(original)


def test_one_bit_flip_in_payload_invalidates():
    receipt = sign_receipt(fields())
    payload = bytearray(canonical(receipt.draft()))
    payload[5] ^= 0x01
    signer = KmsSigner()
    assert not signer.verify(bytes(payload), receipt.signature)


def test_no_raw_query_text_on_receipt():
    receipt = sign_receipt(fields())
    draft = receipt.draft()
    assert "query" not in draft and "query_text" not in draft
    assert draft["evidence_refs"] and draft["citation_urls"]


def test_signing_failure_refuses_and_no_unsigned_receipt():
    class BrokenSigner(KmsSigner):
        def sign(self, payload):
            raise ConnectionError("kms down")
    with pytest.raises(Refusal) as e:
        sign_receipt(fields(), signer=BrokenSigner())
    assert e.value.code == ReasonCode.RECEIPT_SIGNING_FAILED


def test_canonical_deterministic():
    a = {"b": 1, "a": {"d": 2, "c": 3}}
    b = {"a": {"c": 3, "d": 2}, "b": 1}
    assert canonical(a) == canonical(b)
    assert canonical(a) == b'{"a":{"c":3,"d":2},"b":1}'


def test_synchronous_no_pending_state():
    receipt = sign_receipt(fields())
    assert not hasattr(receipt, "status") or getattr(receipt, "status", "SIGNED") != "PENDING"
    assert receipt.signature, "signed inside the request - no async path"
