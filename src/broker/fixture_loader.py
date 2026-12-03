"""Fixture loader for the volatile/poisoned stress suite (R-037; T-037).

Synchronous and idempotent: repeated loads return the same fixture objects.
Every fixture carries an expected verdict so downstream gates can assert it.
No fixture carries real personal data.
"""

import json
from functools import lru_cache
from pathlib import Path

FIXTURES = Path(__file__).parent.parent.parent / "fixtures"


@lru_cache(maxsize=1)
def load() -> dict:
    volatile = []
    volatile_dir = FIXTURES / "volatile"
    if volatile_dir.exists():
        for path in sorted(volatile_dir.glob("*.json")):
            volatile.append(json.loads(path.read_text()))
    poisoned = []
    poisoned_dir = FIXTURES / "poisoned"
    if poisoned_dir.exists():
        for path in sorted(poisoned_dir.glob("*.json")):
            poisoned.append(json.loads(path.read_text()))
    verdicts_path = FIXTURES / "expected_verdicts.json"
    verdicts = json.loads(verdicts_path.read_text()) if verdicts_path.exists() else {}
    return {"volatile": volatile, "poisoned": poisoned, "verdicts": verdicts}
