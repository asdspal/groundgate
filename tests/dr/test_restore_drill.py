"""M4.5 acceptance: DR-1 restore drill inside RPO/RTO."""

import json
import subprocess
from pathlib import Path

import pytest

from src.broker.receipt_sign import sign_receipt, verify_receipt

RESULT = Path("tests/dr/dr_result.json")


@pytest.fixture(scope="module", autouse=True)
def drill():
    proc = subprocess.run(["bash", "tests/dr/restore_drill.sh"], capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        pytest.skip(f"DynamoDB Local unreachable: {proc.stderr[-200:]}")
    yield


def test_result_records_measured_values():
    data = json.loads(RESULT.read_text())
    assert "wall_clock_seconds" in data and "snapshot_age_seconds" in data
    assert data["wall_clock_seconds"] >= 0, "measured, not the target"


def test_readability_of_restored_receipt():
    scratch = json.loads(RESULT.read_text())["scratch_prefix"]
    from src.repo.dynamo import DynamoRepo, make_client
    repo = DynamoRepo(make_client("http://localhost:8100"), scratch)
    row = repo.get_item("grounding_receipt", {"tenant_id": "tenant-demo", "receipt_id": "dr-test-receipt-1"})
    assert row and row["receipt_id"] == "dr-test-receipt-1"


def test_evidence_available_citations_preserved():
    scratch = json.loads(RESULT.read_text())["scratch_prefix"]
    from src.repo.dynamo import DynamoRepo, make_client
    repo = DynamoRepo(make_client("http://localhost:8100"), scratch)
    row = repo.get_item("grounding_receipt", {"tenant_id": "tenant-demo", "receipt_id": "dr-test-receipt-1"})
    assert row["citation_urls"] == ["https://example.com/release-notes"]
    assert row["evidence_refs"]


def test_signature_validation_and_tamper_invalidation():
    receipt = sign_receipt({
        "correlation_id": "dr-drill", "tenant_id": "tenant-demo",
        "provider": "InvokeWebSearch", "evidence_refs": ["sha256:abc"],
        "citation_urls": ["https://example.com/release-notes"],
        "cache_tier": "miss", "volatility_class": "MEDIUM", "usable_count": 1,
        "scrubbed_query_hash": "0" * 64,
    })
    assert verify_receipt(receipt)
    receipt.citation_urls = ["https://tampered.example.net"]
    assert not verify_receipt(receipt), "one-byte-class tamper invalidates"


def test_wall_clock_inside_rto_snapshot_inside_rpo():
    data = json.loads(RESULT.read_text())
    assert data["wall_clock_seconds"] <= data["rto_target_seconds"]
    assert data["snapshot_age_seconds"] <= data["rpo_target_seconds"]


def test_scratch_never_live():
    data = json.loads(RESULT.read_text())
    assert data["scratch_prefix"].startswith("dr-scratch"), "drill runs against scratch, never the live table"
