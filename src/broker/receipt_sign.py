"""Synchronous receipt signing (srd.md W7/section 5.3; R-030; OD-5, OD-16, OD-25; D-025).

The draft is serialised with sorted keys and fixed separators before signing so
the byte stream is deterministic. Signing is synchronous inside the request -
no PENDING state (OD-5). One retry then fail closed with RECEIPT_SIGNING_FAILED
and NO unsigned receipt (OD-25). The receipt carries store-neutral evidence
references and citation URLs, never raw query text.
"""

import hashlib
import hmac as hmac_mod
import json
import uuid
from dataclasses import dataclass, field

from src.broker.refusals import ReasonCode, Refusal


def canonical(draft: dict) -> bytes:
    return json.dumps(draft, sort_keys=True, separators=(",", ":")).encode()


class KmsSigner:
    """Signing through the asymmetric CMK. Locally the same contract is exercised
    with an HMAC stand-in so the tamper tests are deterministic; the deployed
    client calls KMS Sign/Verify with the ECC sign key."""

    def __init__(self, kms_client=None, key_id: str = "alias/groundgate-sign-dev", local_secret: bytes = b"local-sign-secret") -> None:
        self.client = kms_client
        self.key_id = key_id
        self.local_secret = local_secret

    def sign(self, payload: bytes) -> bytes:
        if self.client is not None:  # pragma: no cover - deployed path
            out = self.client.sign(KeyId=self.key_id, Message=payload, MessageType="RAW",
                                   SigningAlgorithm="ECDSA_SHA_256")
            return out["Signature"]
        return hmac_mod.new(self.local_secret, payload, hashlib.sha256).digest()

    def verify(self, payload: bytes, signature: bytes) -> bool:
        if self.client is not None:  # pragma: no cover - deployed path
            out = self.client.verify(KeyId=self.key_id, Message=payload, MessageType="RAW",
                                     SigningAlgorithm="ECDSA_SHA_256", Signature=signature)
            return bool(out["SignatureValid"])
        expected = hmac_mod.new(self.local_secret, payload, hashlib.sha256).digest()
        return hmac_mod.compare_digest(expected, signature)


@dataclass
class Receipt:
    receipt_id: str
    correlation_id: str
    tenant_id: str
    provider: str
    evidence_refs: list[str]
    citation_urls: list[str]
    cache_tier: str
    volatility_class: str
    usable_count: int
    scrubbed_query_hash: str  # hash of the scrubbed text - never the raw query
    signature: bytes = field(default=b"", repr=False)

    def draft(self) -> dict:
        return {
            "receipt_id": self.receipt_id,
            "correlation_id": self.correlation_id,
            "tenant_id": self.tenant_id,
            "provider": self.provider,
            "evidence_refs": sorted(self.evidence_refs),
            "citation_urls": sorted(self.citation_urls),
            "cache_tier": self.cache_tier,
            "volatility_class": self.volatility_class,
            "usable_count": self.usable_count,
            "scrubbed_query_hash": self.scrubbed_query_hash,
        }


def _production_signer() -> KmsSigner | None:
    """In the deployed environment the asymmetric CMK signs receipts (OD-5/OD-25).
    Locally (no key configured) returns None and the HMAC stand-in is used."""
    import os
    key_id = os.environ.get("GROUNDGATE_SIGN_KEY_ID")
    if not key_id:
        return None
    import boto3
    return KmsSigner(kms_client=boto3.client("kms", region_name=os.environ.get("AWS_REGION", "us-west-2")), key_id=key_id)


def sign_receipt(draft_fields: dict, signer: KmsSigner | None = None) -> Receipt:
    signer = signer or _production_signer() or KmsSigner()
    receipt = Receipt(receipt_id=str(uuid.uuid4()), **draft_fields)
    payload = canonical(receipt.draft())
    last_error = None
    for attempt in range(2):  # one retry, then fail closed (OD-25)
        try:
            receipt.signature = signer.sign(payload)
            return receipt
        except Exception as exc:  # noqa: BLE001
            last_error = exc
            if attempt == 1:
                raise Refusal(ReasonCode.RECEIPT_SIGNING_FAILED, "signing failed after one retry") from last_error
    raise Refusal(ReasonCode.RECEIPT_SIGNING_FAILED, "signing failed")  # unreachable; defensive


def verify_receipt(receipt: Receipt, signer: KmsSigner | None = None) -> bool:
    signer = signer or KmsSigner()
    return signer.verify(canonical(receipt.draft()), receipt.signature)
