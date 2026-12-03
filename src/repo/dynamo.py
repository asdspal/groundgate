"""DynamoDB implementation of the repository protocols.

Key shapes mirror schema.sql: tenant-scoped tables key on the tenant; the shared
cache keys on the constant SHARED partition and never carries tenant_id.
"""

import boto3

TABLES = {
    "tenant": (["tenant_id"], []),
    "prompt_template": (["prompt_template_id"], []),
    "policy_config": (["tenant_id"], ["version"]),
    "grounding_request": (["tenant_id"], ["request_id"]),
    "evidence_snippet": (["tenant_id"], ["snippet_id"]),
    "tenant_cache": (["tenant_tier"], ["cache_key"]),
    "shared_semantic_cache": (["partition_key"], ["cache_key"]),
    "shared_allowlist": (["domain"], []),
    "rate_limit_state": (["bucket_key"], []),
    "budget_ledger": (["tenant_id"], ["window_hour"]),
    "cost_ledger": (["tenant_id"], ["ledger_id"]),
    "refusal_log": (["tenant_id"], ["refusal_id"]),
    "audit_ledger": (["tenant_id"], ["audit_id"]),
    "grounding_receipt": (["tenant_id"], ["receipt_id"]),
}

# the migration order of srd.md section 4.3 (satisfies every foreign key)
MIGRATION_ORDER = [
    "tenant", "prompt_template", "policy_config", "grounding_request",
    "evidence_snippet", "tenant_cache", "shared_allowlist", "shared_semantic_cache",
    "rate_limit_state", "budget_ledger", "cost_ledger", "refusal_log",
    "audit_ledger", "grounding_receipt",
]


def make_client(endpoint_url: str | None = None, region: str = "us-west-2"):
    kwargs = {"region_name": region}
    if endpoint_url:
        kwargs.update(
            endpoint_url=endpoint_url,
            aws_access_key_id="local",
            aws_secret_access_key="local",
        )
    return boto3.client("dynamodb", **kwargs)


def table_names(prefix: str = "groundgate") -> dict[str, str]:
    return {entity: f"{prefix}-{entity.replace('_', '-')}" for entity in TABLES}


class DynamoRepo:
    """One object fanning out to every table; per-entity repos expose the
    protocol slices the broker uses."""

    def __init__(self, client, prefix: str = "groundgate"):
        self._client = client
        self._names = table_names(prefix)

    def table(self, entity: str):
        return self._names[entity]

    def put_item(self, entity: str, item: dict) -> None:
        self._client.put_item(TableName=self._names[entity], Item=_serialize(item))

    def get_item(self, entity: str, key: dict) -> dict | None:
        resp = self._client.get_item(TableName=self._names[entity], Key=_serialize(key))
        item = resp.get("Item")
        return _deserialize(item) if item else None

    def delete_item(self, entity: str, key: dict) -> None:
        self._client.delete_item(TableName=self._names[entity], Key=_serialize(key))

    def query_partition(self, entity: str, pk_name: str, pk_value: str) -> list[dict]:
        resp = self._client.query(
            TableName=self._names[entity],
            KeyConditionExpression="#pk = :v",
            ExpressionAttributeNames={"#pk": pk_name},
            ExpressionAttributeValues={":v": {"S": pk_value}},
        )
        return [_deserialize(i) for i in resp.get("Items", [])]


def _serialize(item: dict) -> dict:
    import json as _json

    out = {}
    for key, value in item.items():
        if isinstance(value, bool):
            out[key] = {"BOOL": value}
        elif isinstance(value, (int, float)):
            out[key] = {"N": str(value)}
        elif isinstance(value, (list, dict)):
            out[key] = {"S": _json.dumps(value)}
        elif value is None:
            out[key] = {"NULL": True}
        elif isinstance(value, bytes):
            out[key] = {"B": value}
        else:
            out[key] = {"S": str(value)}
    return out


def _deserialize(item: dict) -> dict:
    out = {}
    for key, typed in item.items():
        if "S" in typed:
            raw = typed["S"]
            if raw.startswith(("[", "{")):
                import json as _json
                try:
                    out[key] = _json.loads(raw)
                    continue
                except ValueError:
                    pass
            out[key] = raw
        elif "N" in typed:
            out[key] = float(typed["N"]) if "." in typed["N"] else int(typed["N"])
        elif "BOOL" in typed:
            out[key] = typed["BOOL"]
        elif "B" in typed:
            out[key] = typed["B"]
        elif "NULL" in typed:
            out[key] = None
    return out
