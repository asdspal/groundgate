"""Acceptance test for M0.2: every pinned package imports in the venv."""

import importlib

PINS = {
    "pytest": "9.2.0",
    "jsonschema": "4.26.0",
    "yaml": "6.0.4",
    "openapi_spec_validator": "0.9.0",
    "boto3": "1.44.17",
    "moto": "5.2.6",
    "hypothesis": "6.170.27",
    "httpx": "0.29.0",
    "anyio": "4.16.0",
    "uvicorn": "0.55.0",
    "fastapi": "0.165.0",
}


def test_pinned_packages_import():
    for module in PINS:
        importlib.import_module(module)
