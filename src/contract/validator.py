"""Validator for the fixed, server-owned answer envelope (OD-32).

The schema is loaded once per process; there is no caller-supplied output_schema
anywhere in the system.
"""

import json
from functools import lru_cache
from pathlib import Path

import jsonschema

SCHEMA_PATH = Path(__file__).parent / "answer.schema.json"


@lru_cache(maxsize=1)
def load_schema() -> dict:
    return json.loads(SCHEMA_PATH.read_text())


def validate_answer(payload: dict) -> list[str]:
    """Return a list of validation error messages; empty means valid."""
    validator = jsonschema.Draft202012Validator(load_schema())
    return sorted(e.message for e in validator.iter_errors(payload))
