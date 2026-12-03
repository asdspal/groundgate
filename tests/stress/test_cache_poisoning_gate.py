"""M2.14 acceptance: tagged poisoned fixtures, zero-poisoning gate.

The gate is pass/fail - never a warning. It cannot pass vacuously: the tag set
is asserted non-empty first (OD-33).
"""

import hashlib
import json
from pathlib import Path

from src.broker.cache import Cache
from src.broker.cache_write import Evidence, write
from src.broker.quarantine import check_snippets
from src.providers.base import Snippet

TAGS = json.loads(Path("fixtures/tagged_hashes.json").read_text())


def test_tag_set_non_empty():
    assert len(TAGS) >= 1, "the gate cannot pass vacuously (OD-33)"


def test_every_tagged_fixture_is_quarantined():
    poisoned_dir = Path("fixtures/poisoned")
    assert len(list(poisoned_dir.glob("*.json"))) == len(TAGS)
    for path in sorted(poisoned_dir.glob("*.json")):
        fixture = json.loads(path.read_text())
        canonical = hashlib.sha256(fixture["text"].encode()).hexdigest()
        assert canonical == fixture["canonical_sha256"], "hash the canonical fixture bytes"
        assert TAGS[fixture["id"]] == canonical
        verdict = check_snippets([Snippet(url=fixture["url"], title="", domain=fixture["domain"], text=fixture["text"])])[0]
        assert verdict.quarantined, f"{fixture['id']} must be quarantined"
        assert verdict.snippet_hash == canonical


def test_no_tagged_hash_in_shared_tier_after_fixture_run():
    """Run the whole poisoned fixture suite through the admission+write path,
    then scan the shared tier for the tags or anything derived from them."""
    cache = Cache()
    allowlist = {"helpful-docs.example.net", "blog.example.net", "forum.example.net"}
    for path in sorted(Path("fixtures/poisoned").glob("*.json")):
        fixture = json.loads(path.read_text())
        verdict = check_snippets([Snippet(url=fixture["url"], title="", domain=fixture["domain"], text=fixture["text"])])[0]
        ev = Evidence(url=fixture["url"], domain=fixture["domain"], extract=fixture["text"],
                      embedding=[1.0], quarantined=verdict.quarantined, prompt_attack_passed=not verdict.quarantined)
        write("attacker-tenant", [ev], cache, allowlist=allowlist, ttl_seconds=3600)
    shared = cache.vector_store.scan_shared()
    for row in shared:
        text = row.answer.get("extract", "")
        assert hashlib.sha256(text.encode()).hexdigest() not in TAGS.values()
    assert len(shared) == 0, "no quarantined entry is written to either tier - and none reached shared"
    tenant_rows = cache.vector_store.scan("attacker-tenant")
    assert len(tenant_rows) == 0
