"""M2.17 acceptance: the CI workflow runs every tier with the coverage floor."""

from pathlib import Path


def workflow():
    return Path(".github/workflows/ci.yml").read_text()


def test_unit_tier_present():
    assert "pytest tests/unit" in workflow()


def test_contract_tier_present():
    assert "pytest tests/contract" in workflow()


def test_integration_tier_present():
    assert "pytest tests/integration" in workflow()


def test_stress_tier_present():
    assert "pytest tests/stress" in workflow()


def test_security_tier_present():
    assert "tests/security" in workflow()


def test_coverage_floor_flagged():
    assert "--cov-fail-under=85" in workflow(), "machine-checked floor, not prose"


def test_lint_and_synth_present():
    assert "ruff check" in workflow()
    assert "cdk synth" in workflow()
