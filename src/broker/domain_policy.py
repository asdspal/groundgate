"""Domain allowlist/denylist evaluation (srd.md W1 step 6; R-007).

Default-deny is NOT applied to bare queries without filters in P0 (the provider
applies its own ranking); the broker enforces: any denied domain in the filter
or query refuses DOMAIN_DENIED, forbid-wins over any allow. The model never
chooses a domain list. A policy load failure fails closed.
"""

import re

from src.broker.refusals import ReasonCode, Refusal

DOMAIN_REGEX = re.compile(r"\b(?:[a-z0-9-]+\.)+(?:com|org|net|io|dev|ai|gov|edu|co)\b", re.IGNORECASE)


class PolicyLoadError(Exception):
    code = ReasonCode.DOMAIN_DENIED  # fail closed as a refusal


def evaluate_domain_policy(query: str, policy, domain_include=None, domain_exclude=None) -> None:
    """Raise Refusal(DOMAIN_DENIED) if the query or filters touch a denied domain."""
    if policy is None:
        raise Refusal(ReasonCode.DOMAIN_DENIED, "policy failed to load; failing closed")
    try:
        denied = set(policy.domain_exclude or ()) | set(domain_exclude or ())
        requested = set(domain_include or ()) | set(DOMAIN_REGEX.findall(query.lower()))
        allowed = set(policy.domain_include or ())
        for domain in requested:
            normalized = domain.lower()
            if normalized in {d.lower() for d in denied}:
                raise Refusal(ReasonCode.DOMAIN_DENIED, f"domain denied: {normalized}")
        # forbid-wins: a domain both allowed and denied is denied
        for domain in allowed:
            if domain.lower() in {d.lower() for d in denied}:
                raise Refusal(ReasonCode.DOMAIN_DENIED, f"deny shadows allow: {domain.lower()}")
    except Refusal:
        raise
    except Exception as exc:
        raise Refusal(ReasonCode.DOMAIN_DENIED, "policy evaluation error; failing closed") from exc
