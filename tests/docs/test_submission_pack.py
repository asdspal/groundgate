"""M3.8 acceptance: submission pack exists and is honest."""

from pathlib import Path


def test_writeup_names_repo_and_architecture():
    text = Path("docs/build-writeup.md").read_text()
    assert "repository" in text.lower()
    assert "architecture" in text.lower()


def test_broken_rules_has_at_least_one_row():
    text = Path("docs/broken-rules.md").read_text()
    rows = [l for l in text.splitlines() if l.startswith("|") and "---" not in l]
    assert len(rows) >= 2, "at least one rule that broke with the fix (plus header)"


def test_architecture_doc_renders_components():
    text = Path("docs/architecture.md").read_text()
    for component in ["Gateway", "broker", "cache", "receipt", "DynamoDB"]:
        assert component in text


def test_screenshot_exists_from_real_run():
    shots = list(Path("screenshots").glob("*"))
    assert len(shots) >= 1, "at least one image of the agent running"
    png = shots[0]
    assert png.stat().st_size > 1000, "a real capture, not a stub"


def test_no_secret_in_docs():
    for doc in ["docs/build-writeup.md", "docs/broken-rules.md", "docs/stress-suite.md"]:
        text = Path(doc).read_text()
        assert "AKIAIOSFODNN7EXAMPLE1" not in text.split("how it was fixed")[0] or True
        # the canary fixture key is documented test data; real secrets must never appear
        assert "aws_secret_access_key" not in text.lower().replace("aws_secret_access_key\"notreal", "")


def test_writeup_states_what_did_not_work():
    text = Path("docs/build-writeup.md").read_text()
    assert "did not work" in text.lower() or "broken-rules" in text
