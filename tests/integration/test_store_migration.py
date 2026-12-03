"""M2.1/M2.2 acceptance: 14 tables in DynamoDB Local; reversible, idempotent migration."""

import subprocess
import sys

import pytest

ENDPOINT = "http://localhost:8100"
import time as _time

PREFIX = "mig-init"


def client_or_skip():
    try:
        from src.repo.dynamo import make_client

        client = make_client(ENDPOINT)
        client.list_tables()
        return client
    except Exception as exc:  # noqa: BLE001 - skip needs the broad catch
        pytest.skip(f"DynamoDB Local not reachable ({type(exc).__name__})")


@pytest.fixture()
def fresh_store():
    global PREFIX
    PREFIX = f"mig{int(_time.time() * 1000) % 10**10}"  # unique per test - no delete/create race
    client = client_or_skip()
    yield client
    subprocess.run([sys.executable, "scripts/load_schema.py", "--endpoint", ENDPOINT, "--prefix", PREFIX, "--down"], capture_output=True, check=False)


def _all_tables(client):
    paginator = client.get_paginator("list_tables")
    out = set()
    for page in paginator.paginate():
        out.update(page["TableNames"])
    return out


def run_loader(*extra):
    return subprocess.run(
        [sys.executable, "scripts/load_schema.py", "--endpoint", ENDPOINT, "--prefix", PREFIX, *extra],
        capture_output=True, text=True, check=False,
    )


def test_all_fourteen_tables_exist_after_migration(fresh_store):
    result = run_loader()
    assert result.returncode == 0, result.stderr
    from src.repo.dynamo import TABLES, table_names

    names = table_names(PREFIX)
    existing = set()
    paginator = fresh_store.get_paginator("list_tables")
    for page in paginator.paginate():
        existing.update(page["TableNames"])
    missing = [names[e] for e in TABLES if names[e] not in existing]
    assert not missing, f"missing tables: {missing}"
    assert len(TABLES) == 14


def test_shared_semantic_cache_has_no_tenant_column(fresh_store):
    """D-021: the shared cache key schema carries no tenant dimension."""
    run_loader()
    from src.repo.dynamo import table_names

    desc = fresh_store.describe_table(TableName=table_names(PREFIX)["shared_semantic_cache"])
    key_names = {k["AttributeName"] for k in desc["Table"]["KeySchema"]}
    assert key_names == {"partition_key", "cache_key"}
    assert not any("tenant" in n for n in key_names)


def test_backward_migration_returns_to_start(fresh_store):
    run_loader()
    _all_tables(fresh_store)
    down = run_loader("--down")
    assert down.returncode == 0
    from src.repo.dynamo import table_names

    names = set(table_names(PREFIX).values())
    remaining = _all_tables(fresh_store) & names
    assert not remaining, f"tables survived --down: {remaining}"


def test_forward_migration_is_idempotent(fresh_store):
    first = run_loader()
    second = run_loader()
    assert first.returncode == 0 and second.returncode == 0
    assert "0 created" in second.stdout, "second forward migration creates nothing"


def test_seed_rows_applied_once(fresh_store):
    run_loader()
    run_loader()
    from src.repo.dynamo import DynamoRepo

    repo = DynamoRepo(fresh_store, PREFIX)
    tenant = repo.get_item("tenant", {"tenant_id": "tenant-demo"})
    assert tenant is not None
    assert tenant["policy_mode"] == "SAFE_SCRUB"
    rate = repo.get_item("rate_limit_state", {"bucket_key": "GLOBAL#WEBSEARCH#us-west-2"})
    assert rate["capacity"] == 20
    assert rate["refill_per_second"] == 10


def test_sqlite_oracle_matches_repo_tables():
    import sqlite3
    from pathlib import Path

    from src.repo.dynamo import TABLES

    schema = Path("specs/schema.sql")
    if not schema.exists():
        pytest.skip("specs/schema.sql is required for the schema oracle test")
    conn = sqlite3.connect(":memory:")
    conn.executescript(schema.read_text())
    oracle = sorted(
        r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")
    )
    assert sorted(TABLES) == oracle
