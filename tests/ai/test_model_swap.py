"""M1.13 acceptance: the reasoning model is a configuration change (R-044)."""

import re
from pathlib import Path

import pytest

from src.broker.model_config import ModelConfigError, load_model_config

MODEL_A = "us.amazon.test-model-a-v1:0"
MODEL_B = "us.amazon.test-model-b-v1:0"


def test_invocation_uses_each_configured_id():
    for model in (MODEL_A, MODEL_B):
        cfg = load_model_config({"REASONING_MODEL_ID": model})
        assert cfg.invocation_id == model


def test_profile_id_takes_precedence_over_model_id():
    cfg = load_model_config({"REASONING_MODEL_ID": MODEL_A, "REASONING_MODEL_PROFILE_ID": "profile-123"})
    assert cfg.invocation_id == "profile-123"
    assert cfg.model_id == MODEL_A


def test_unset_model_id_raises():
    with pytest.raises(ModelConfigError):
        load_model_config({})
    with pytest.raises(ModelConfigError):
        load_model_config({"REASONING_MODEL_ID": "  "})


def test_fallback_blank_in_p0():
    cfg = load_model_config({"REASONING_MODEL_ID": MODEL_A})
    assert cfg.fallback_model_id == ""


def test_no_model_id_literal_in_source():
    """No model id literal appears anywhere under src/ (R-044)."""
    pattern = re.compile(r"(amazon\.nova|anthropic\.claude|bedrock-model|nova-lite|nova_lite)", re.IGNORECASE)
    offenders = []
    for path in Path("src").rglob("*.py"):
        for lineno, line in enumerate(path.read_text().splitlines(), 1):
            if pattern.search(line):
                offenders.append(f"{path}:{lineno}")
    assert not offenders, f"model literals in source: {offenders}"


def test_harness_config_references_config_keys():
    import json

    cfg = json.loads(Path("agentcore/harness_config.json").read_text())
    assert cfg["harness"]["model_id"] == "${GROUNDGATE_MODEL_ID}"
