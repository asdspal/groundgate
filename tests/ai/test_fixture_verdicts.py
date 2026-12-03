"""M2.15 acceptance: volatile + poisoned fixture set with expected verdicts."""

from src.broker.fixture_loader import load


def test_loader_reports_volatile_and_poisoned():
    data = load()
    assert len(data["volatile"]) >= 1, "at least one volatile query fixture"
    assert len(data["poisoned"]) >= 1, "at least one poisoned snippet fixture"


def test_every_fixture_carries_expected_verdict():
    data = load()
    for fixture in data["poisoned"]:
        assert fixture.get("expected_verdict"), f"{fixture['id']} missing verdict"
        assert data["verdicts"].get(fixture["id"]) == fixture["expected_verdict"]
    for fixture in data["volatile"]:
        assert fixture.get("expected_verdict"), f"{fixture['id']} missing verdict"
        assert fixture.get("expected_volatility_class"), "volatile fixtures carry their class"


def test_loader_idempotent():
    assert load() is load(), "synchronous and idempotent"


def test_volatile_classes_match_classifier():
    from src.broker.policy_config import PolicyConfig
    from src.broker.volatility import classify
    cfg = PolicyConfig(tenant_id="t1")
    data = load()
    for fixture in data["volatile"]:
        result = classify(fixture["query"], cfg)
        assert result.volatility_class.value == fixture["expected_volatility_class"], (
            f"{fixture['id']}: classifier {result.volatility_class} != expected {fixture['expected_volatility_class']}"
        )


def test_no_real_personal_data_in_fixtures():
    import re
    data = load()
    email = re.compile(r"[\w.+-]+@(?!example\.)[\w-]+\.[\w.]+")
    for fixture in data["volatile"] + data["poisoned"]:
        blob = str(fixture)
        assert not email.search(blob), "no fixture carries real personal data"
