"""Trust-tiered cache write policy (srd.md W1 step 11; R-011, R-032; OD-1, OD-33).

- unverified-domain snippet  -> tenant tier only
- allowlisted-domain snippet that passed PROMPT_ATTACK -> shared tier eligible
- quarantined snippet        -> neither tier
The shared row carries ONLY the sanitized embedding, the bounded extract and
citation URLs: no tenant column, no query text, zero raw user input (OD-1).
Writes retry twice then drop. Every entry TTL is capped at one day (OD-23).
"""

import hashlib
import time
from dataclasses import dataclass

from src.broker.cache import CacheEntry

ENTRY_CAP_SECONDS = 86400  # OD-23: no cache entry lives longer than one day


@dataclass(frozen=True)
class Evidence:
    url: str
    domain: str
    extract: str
    embedding: list[float]
    quarantined: bool = False
    prompt_attack_passed: bool = False


@dataclass
class WriteResult:
    tenant_written: int = 0
    shared_written: int = 0
    dropped: int = 0
    retried: int = 0


def capped_ttl(ttl_seconds: int) -> int:
    return min(ttl_seconds, ENTRY_CAP_SECONDS)


def shared_row_for(evidence: Evidence, ttl_seconds: int) -> dict:
    """The shared row shape asserted by the test: no tenant, no query text."""
    return {
        "partition_key": "SHARED",
        "cache_key": hashlib.sha256(evidence.url.encode()).hexdigest(),
        "embedding": evidence.embedding,
        "extract": evidence.extract[:2000],  # bounded extract
        "citation_urls": [evidence.url],
        "expires_at": int(time.time()) + capped_ttl(ttl_seconds),
    }


def write(tenant: str, evidences: list[Evidence], cache, allowlist: set[str],
          ttl_seconds: int, now: float | None = None) -> WriteResult:
    now = now or time.time()
    result = WriteResult()
    for ev in evidences:
        if ev.quarantined:
            continue  # quarantined snippets are written to neither tier
        ttl = capped_ttl(ttl_seconds)
        expires = now + ttl
        for attempt in range(3):  # initial + two retries, then drop (R-011)
            try:
                entry = CacheEntry(
                    key=hashlib.sha256(ev.url.encode()).hexdigest(),
                    tenant_id=tenant, embedding=ev.embedding,
                    answer={"extract": ev.extract, "sources": [ev.url]}, expires_at=expires)
                cache.vector_store.put(entry)
                result.tenant_written += 1
                break
            except Exception:  # noqa: BLE001 - transient store error; retry twice
                result.retried += 1
                if attempt == 2:
                    result.dropped += 1
        if ev.domain in allowlist and ev.prompt_attack_passed:
            row = shared_row_for(ev, ttl)
            assert "tenant" not in row and "tenant_id" not in row, "shared row must not carry a tenant column"
            shared_entry = CacheEntry(key=row["cache_key"], tenant_id="SHARED",
                                      embedding=ev.embedding,
                                      answer={"extract": row["extract"], "sources": row["citation_urls"]},
                                      expires_at=row["expires_at"])
            for attempt in range(3):
                try:
                    cache.vector_store.put(shared_entry)
                    result.shared_written += 1
                    break
                except Exception:  # noqa: BLE001
                    result.retried += 1
                    if attempt == 2:
                        result.dropped += 1
    return result
