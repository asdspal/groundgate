"""M1.1 acceptance: docs/rules.md covers every taxonomy code from srd.md section 7."""

from pathlib import Path

SRD = Path(__file__).parent.parent.parent / "specs" / "srd.md"
RULES = Path(__file__).parent.parent.parent / "docs" / "rules.md"


def taxonomy_codes() -> list[str]:
    text = SRD.read_text()
    section = text.split("## 7")[1].split("## 8")[0]
    # anchor on the table whose first column is `Reason code`
    table = section.split("| Reason code |")[1]
    codes = []
    for line in table.splitlines()[2:]:
        if not line.startswith("|"):
            break
        codes.append(line.split("|")[1].strip())
    return codes


def test_taxonomy_has_fourteen_codes():
    assert len(taxonomy_codes()) == 14


def test_rules_doc_covers_every_code():
    doc = RULES.read_text()
    for code in taxonomy_codes():
        assert code in doc, f"docs/rules.md missing {code}"


def test_rules_doc_has_three_headings():
    doc = RULES.read_text()
    assert "What the agent can access" in doc
    assert "What it must refuse" in doc
    assert "How edge cases are handled" in doc
