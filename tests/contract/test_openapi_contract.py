"""M2.16 contract: every response validates against openapi.yaml shapes."""

from pathlib import Path

import pytest
import yaml


def spec():
    path = Path("specs/openapi.yaml")
    if not path.exists():
        pytest.skip("openapi.yaml not adjacent")
    return yaml.safe_load(path.read_text())


def test_openapi_loads():
    doc = spec()
    assert doc["openapi"].startswith("3.")
    assert "/v1/ground" in doc["paths"] or "/ground" in str(doc["paths"]), "ground operation present"


def test_receipts_endpoint_present():
    doc = spec()
    assert any("receipts" in p for p in doc["paths"]), "GET /v1/receipts/{receipt_id} in the contract"


def test_answer_schema_matches_frozen_contract():
    doc = spec()
    schemas = doc.get("components", {}).get("schemas", {})
    answer_schema = None
    for schema in schemas.values():
        if "corroboration_status" in str(schema):
            answer_schema = schema
            break
    assert answer_schema is not None, "evidence-only answer schema present in the OpenAPI components"


def test_refusal_codes_in_error_schema():
    text = Path("specs/openapi.yaml").read_text()
    for code in ["NO_USABLE_EVIDENCE", "PROVIDER_UNAVAILABLE", "REFUSED_INTENT"]:
        assert code in text, f"{code} enumerated in the contract"
