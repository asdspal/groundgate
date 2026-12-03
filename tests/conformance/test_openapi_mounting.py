"""Conformance: every path x method in openapi.yaml is mounted in the REST facade."""

from pathlib import Path

import pytest
import yaml


def spec_paths():
    doc = yaml.safe_load(Path("specs/openapi.yaml").read_text())
    out = []
    for path, methods in doc["paths"].items():
        for method in methods:
            if method.lower() in {"get", "post", "put", "delete", "patch"}:
                out.append((method.upper(), path))
    return out


def fastapi_routes():
    from src.broker.api import app
    routes = set()
    for route in app.routes:
        for method in getattr(route, "methods", set()) or set():
            routes.add((method, route.path))
    return routes


def test_spec_has_paths():
    assert len(spec_paths()) >= 10


@pytest.mark.parametrize("method,path", spec_paths())
def test_route_mounted(method, path):
    routes = fastapi_routes()
    # openapi uses {param}; fastapi does too
    assert (method, path) in routes, f"{method} {path} defined in openapi.yaml but not mounted in api.py"


def test_no_extra_public_routes_beyond_spec():
    spec = set(spec_paths())
    routes = fastapi_routes()
    spec_paths_normalized = {(m, p) for m, p in spec}
    extras = {(m, p) for m, p in routes if p not in ("/openapi.json", "/docs", "/docs/oauth2-redirect", "/redoc")
              and (m, p) not in spec_paths_normalized and m in {"GET", "POST", "PUT", "DELETE", "PATCH"}}
    assert extras == set(), f"routes mounted that are not in the contract: {extras}"
