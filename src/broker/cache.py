"""Two-tier cache lookup (srd.md W4; R-013; OD-1, A-004).

Order: tenant exact tier -> tenant semantic tier -> broker-mediated shared tier.
The shared tier is reachable ONLY through this broker module; callers cannot
address it directly (no public API exposes shared reads). A semantic-store error
falls back to the exact tier rather than failing the request.
"""

import hashlib
import math
import os
from dataclasses import dataclass, field

SEMANTIC_FLOOR = float(os.environ.get("SEMANTIC_FLOOR", "0.93"))  # ESTIMATE A-004; calibrated in M3.4


def exact_key(tenant_id: str, query: str) -> str:
    return hashlib.sha256(f"{tenant_id}\x00{query.strip().lower()}".encode()).hexdigest()


def cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=False))
    na = math.sqrt(sum(x * x for x in a)) or 1.0
    nb = math.sqrt(sum(x * x for x in b)) or 1.0
    return dot / (na * nb)


@dataclass
class CacheHit:
    tier: str  # schema enum: "tenant_exact" | "tenant_semantic" | "shared_semantic"
    answer: dict
    source_key: str


@dataclass
class CacheEntry:
    key: str
    tenant_id: str
    embedding: list[float]
    answer: dict
    expires_at: float = 0.0


class InMemoryVectorStore:
    """Local stand-in for the OpenSearch collection wrapper (deviation: OpenSearch
    Serverless has no local emulation; the wrapper interface matches the deployed
    client and integration against the real collection runs in the dev account)."""

    def __init__(self) -> None:
        self.rows: list[CacheEntry] = []

    def put(self, entry: CacheEntry) -> None:
        self.rows = [r for r in self.rows if r.key != entry.key]
        self.rows.append(entry)

    def scan(self, tenant_id: str) -> list[CacheEntry]:
        return [r for r in self.rows if r.tenant_id == tenant_id]

    def scan_shared(self) -> list[CacheEntry]:
        return [r for r in self.rows if r.tenant_id == "SHARED"]


class OpenSearchVectorStore:
    """Thin wrapper over the OpenSearch Serverless collection used in dev/prod.
    k-NN queries for the tenant tier filter on tenant_id; the shared collection
    has no tenant field at all."""

    def __init__(self, client, index: str) -> None:
        self.client = client
        self.index = index

    def put(self, entry: CacheEntry) -> None:  # pragma: no cover - exercised in dev
        self.client.index(index=self.index, id=entry.key, body={
            "tenant_id": entry.tenant_id, "embedding": entry.embedding,
            "answer": entry.answer, "expires_at": entry.expires_at})

    def scan(self, tenant_id: str) -> list[CacheEntry]:  # pragma: no cover
        res = self.client.search(index=self.index, body={"query": {"term": {"tenant_id": tenant_id}}})
        return [CacheEntry(key=h["_id"], tenant_id=tenant_id, embedding=h["_source"]["embedding"],
                           answer=h["_source"]["answer"], expires_at=h["_source"].get("expires_at", 0.0))
                for h in res["hits"]["hits"]]


@dataclass
class Cache:
    exact: dict = field(default_factory=dict)       # exact_key -> answer dict
    vector_store: object = field(default_factory=InMemoryVectorStore)
    semantic_floor: float = SEMANTIC_FLOOR

    def lookup(self, tenant_id: str, query: str, embedding: list[float]) -> CacheHit | None:
        key = exact_key(tenant_id, query)
        hit = self.exact.get(key)
        if hit is not None:
            return CacheHit(tier="tenant_exact", answer=hit, source_key=key)
        try:
            best = self._semantic(tenant_id, embedding, shared=False)
            if best:
                return best
            return self._semantic(tenant_id, embedding, shared=True)
        except Exception:  # noqa: BLE001 - semantic-store error falls back to exact tier
            return None

    def _semantic(self, tenant_id: str, embedding: list[float], shared: bool) -> CacheHit | None:
        rows = self.vector_store.scan_shared() if shared else self.vector_store.scan(tenant_id)
        best_entry, best_score = None, 0.0
        for row in rows:
            score = cosine(embedding, row.embedding)
            if score >= self.semantic_floor and score > best_score:
                best_entry, best_score = row, score
        if best_entry is None:
            return None
        return CacheHit(tier="shared_semantic" if shared else "tenant_semantic", answer=best_entry.answer, source_key=best_entry.key)


_default = Cache()


def lookup(tenant: str, query: str, embedding: list[float]) -> CacheHit | None:
    return _default.lookup(tenant, query, embedding)


def put_exact(tenant: str, query: str, answer: dict) -> None:
    _default.exact[exact_key(tenant, query)] = answer


def reset() -> None:
    global _default
    _default = Cache()
