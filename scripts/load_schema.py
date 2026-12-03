#!/usr/bin/env python3
"""Apply the GroundGate schema migration to DynamoDB (Local or real).

Forward creates the 14 tables in the migration order of srd.md 4.3 and seeds the
demo rows on a fresh database only. `--down` drops them in reverse order. The
migration is idempotent. The SQLite load of schema.sql is the logical oracle for
the table list so the two cannot drift.
"""

import argparse
import sqlite3
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from src.repo.dynamo import (
    MIGRATION_ORDER,
    TABLES,
    make_client,
    table_names,
)

SCHEMA_SQL = Path(__file__).parent.parent / "specs" / "schema.sql"

SEED_ROWS = {
    "tenant": [{"tenant_id": "tenant-demo", "display_name": "Demo tenant", "region": "us-west-2", "policy_mode": "SAFE_SCRUB", "status": "active", "created_at": "2026-01-01T00:00:00Z"}],
    "prompt_template": [{"prompt_template_id": "pt-v1", "name": "grounding-answer", "version": 1, "body": "evidence-only", "contract_schema_id": "cs-v1", "created_at": "2026-01-01T00:00:00Z"}],
    "policy_config": [{"tenant_id": "tenant-demo", "version": 1, "policy_config_id": "pc-v1", "domain_include": "[]", "domain_exclude": "[]", "hourly_budget": 100, "ttl_low_seconds": 3600, "ttl_medium_seconds": 21600, "ttl_high_seconds": 86400}],
    "rate_limit_state": [{"bucket_key": "GLOBAL#WEBSEARCH#us-west-2", "region": "us-west-2", "capacity": 20, "refill_per_second": 10, "tokens": 20, "window_started_at": "2026-01-01T00:00:00Z", "updated_at": "2026-01-01T00:00:00Z", "version": 1}],
}


def oracle_tables() -> list[str]:
    """The table list from the SQLite load of schema.sql (the drift oracle)."""
    conn = sqlite3.connect(":memory:")
    conn.executescript(SCHEMA_SQL.read_text())
    return sorted(r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"))


def key_schema(entity: str) -> tuple[list, list]:
    pk, sk = TABLES[entity]
    keys = [{"AttributeName": pk[0], "KeyType": "HASH"}]
    attrs = [{"AttributeName": pk[0], "AttributeType": "S"}]
    for sort in sk:
        keys.append({"AttributeName": sort, "KeyType": "RANGE"})
        attrs.append({"AttributeName": sort, "AttributeType": "S" if sort != "version" else "N"})
    return keys, attrs


def list_all_tables(client) -> set:
    tables = set()
    start = None
    while True:
        kwargs = {"ExclusiveStartTableName": start} if start else {}
        resp = client.list_tables(**kwargs)
        tables.update(resp.get("TableNames", []))
        start = resp.get("LastEvaluatedTableName")
        if not start:
            return tables


def migrate_up(client, prefix: str, dry_run: bool = False) -> list[str]:
    names = table_names(prefix)
    existing = list_all_tables(client) if not dry_run else set()
    created = []
    for entity in MIGRATION_ORDER:
        table = names[entity]
        if table in existing:
            continue  # idempotent
        created.append(table)
        if dry_run:
            continue
        keys, attrs = key_schema(entity)
        for attempt in range(20):
            try:
                client.create_table(
                    TableName=table, KeySchema=keys, AttributeDefinitions=attrs, BillingMode="PAY_PER_REQUEST"
                )
                break
            except client.exceptions.ResourceInUseException:
                # a same-named table is mid-deletion in DynamoDB Local; wait it out
                if attempt == 19:
                    raise
                time.sleep(0.5)
    if not dry_run and created:
        for table in created:
            for _ in range(30):
                try:
                    desc = client.describe_table(TableName=table)
                    if desc["Table"]["TableStatus"] == "ACTIVE":
                        break
                except client.exceptions.ResourceNotFoundException:
                    pass
                time.sleep(0.3)
    return created


def seed(client, prefix: str, dry_run: bool = False) -> int:
    from src.repo.dynamo import DynamoRepo

    if dry_run:
        return sum(len(v) for v in SEED_ROWS.values())
    repo = DynamoRepo(client, prefix)
    count = 0
    for entity, rows in SEED_ROWS.items():
        key_attrs = TABLES[entity][0] + TABLES[entity][1]
        for row in rows:
            key = {attr: row[attr] for attr in key_attrs}
            if repo.get_item(entity, key) is None:
                repo.put_item(entity, row)
                count += 1
    return count


def migrate_down(client, prefix: str, dry_run: bool = False) -> list[str]:
    names = table_names(prefix)
    existing = list_all_tables(client) if not dry_run else {names[e] for e in MIGRATION_ORDER}
    dropped = []
    for entity in reversed(MIGRATION_ORDER):
        table = names[entity]
        if table not in existing:
            continue
        dropped.append(table)
        if not dry_run:
            client.delete_table(TableName=table)
    return dropped


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--endpoint", default="http://localhost:8100")
    parser.add_argument("--prefix", default="groundgate")
    parser.add_argument("--down", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    oracle = oracle_tables()
    if sorted(oracle) != sorted(TABLES):
        missing = set(oracle) ^ set(TABLES)
        print(f"FAIL: schema.sql oracle and repo table set drift: {sorted(missing)}")
        return 1

    client = None if args.dry_run else make_client(args.endpoint)
    if args.down:
        dropped = migrate_down(client, args.prefix, args.dry_run)
        print(f"down: dropped {len(dropped)} tables")
        return 0
    created = migrate_up(client, args.prefix, args.dry_run)
    seeded = seed(client, args.prefix, args.dry_run)
    mode = "dry-run" if args.dry_run else "applied"
    print(f"{mode}: {len(MIGRATION_ORDER)} entities, {len(created)} created, {seeded} seed rows")
    return 0


if __name__ == "__main__":
    sys.exit(main())
