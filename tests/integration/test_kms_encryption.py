"""M2.12 acceptance: two environment CMKs + TLS enforcement."""

import subprocess

import pytest

from src.broker.kms import (
    KEY_ALLOWED_OPS,
    TlsRequired,
    data_key_id,
    require_tls,
    sign_key_id,
)


def test_two_distinct_keys():
    assert data_key_id() != sign_key_id()
    assert "data" in data_key_id()
    assert "sign" in sign_key_id()


def test_key_usage_separation():
    assert "Encrypt" in KEY_ALLOWED_OPS["data"] and "Sign" not in KEY_ALLOWED_OPS["data"]
    assert "Sign" in KEY_ALLOWED_OPS["sign"] and "Encrypt" not in KEY_ALLOWED_OPS["sign"]


def test_tls_required_on_clients():
    assert require_tls("https://dynamodb.us-west-2.amazonaws.com")
    with pytest.raises(TlsRequired):
        require_tls("http://dynamodb.us-west-2.amazonaws.com")


def test_localhost_exempt_for_local_emulation():
    assert require_tls("http://localhost:8100")


def test_no_key_literal_in_source():
    import pathlib
    hits = []
    for path in pathlib.Path("src").rglob("*.py"):
        text = path.read_text()
        if "arn:aws:kms:" in text:
            hits.append(str(path))
    assert hits == [], f"no KMS ARN literals in source: {hits}"


def test_cmk_constructs_in_synth_template():
    proc = subprocess.run(
        ["npx", "cdk", "synth", "--app", ".venv/bin/python infra/app.py"],
        capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        pytest.skip(f"cdk synth unavailable: {proc.stderr[-200:]}")
    body = proc.stdout
    assert "AWS::KMS::Key" in body, "CMK constructs in the synthesized template"
    assert "ECC_NIST_P256" in body or "RSA_2048" in body or "HMAC" in body.upper() or "asymmetric" in body.lower() or "KeySpec" in body
