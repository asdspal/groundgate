"""One-shot contract repair (srd.md W1 step 12; R-017, R-018; D-023).

At most one repair attempt: the repair may drop or reshape a claim but must
NEVER add a source URL that is not in the evidence set. After a failed repair
the outcome is CONTRACT_VIOLATION. The schema is fixed and server-owned (OD-32);
no caller-supplied output_schema is accepted anywhere.
"""

from src.contract.validator import validate_answer


class ContractViolation(Exception):
    code = "CONTRACT_VIOLATION"


def repair_once(payload: dict, evidence_urls: set[str]) -> dict:
    """One repair pass: drop claims with no valid source, drop sources outside
    the evidence set, rebuild the answer text from surviving claims. Never
    invents a citation."""
    repaired = dict(payload)
    valid_sources = [s for s in payload.get("sources", []) if s.get("url") in evidence_urls]
    valid_claims = [
        c for c in payload.get("claims", [])
        if c.get("text") and any(u in evidence_urls for u in c.get("sources", []))
    ]
    repaired["sources"] = valid_sources or repaired.get("sources", [])
    repaired["claims"] = valid_claims
    if valid_claims:
        repaired["answer"] = " ".join(dict.fromkeys(c["text"] for c in valid_claims))
        repaired["usable_count"] = len(valid_sources) or repaired.get("usable_count", 0)
    return repaired


def validate_with_repair(payload: dict, evidence_urls: set[str]) -> dict:
    """Validate; on failure repair once; a second failure raises ContractViolation.
    A payload carrying a caller output_schema is rejected outright (OD-32)."""
    if "output_schema" in payload:
        raise ContractViolation("caller-supplied output_schema is not accepted (OD-32)")
    errors = validate_answer(payload)
    errors += [f"citation outside evidence set: {u}" for u in citations_in_evidence(payload, evidence_urls)]
    if not errors:
        return payload
    repaired = repair_once(payload, evidence_urls)
    errors = validate_answer(repaired)
    errors += [f"citation outside evidence set: {u}" for u in citations_in_evidence(repaired, evidence_urls)]
    if errors:
        raise ContractViolation("; ".join(errors))
    return repaired


def citations_in_evidence(payload: dict, evidence_urls: set[str]) -> list[str]:
    """Every citation URL must be a member of the retrieved evidence set (R-019).
    Returns the violating URLs."""
    cited = set()
    for claim in payload.get("claims", []):
        cited.update(claim.get("sources", []))
    cited.update(s.get("url") for s in payload.get("sources", []) if s.get("url"))
    return sorted(u for u in cited if u not in evidence_urls)


FRAMING_PREFIXES = (
    "here are the search results",
    "here are the results",
    "based on the search results",
    "the search results show",
    "i found the following",
    "here is what i found",
)


def has_search_result_framing(text: str) -> bool:
    """Search-result framing is suppressed (R-018): the answer speaks from the
    evidence, not about the act of searching."""
    lowered = text.strip().lower()
    return any(lowered.startswith(prefix) for prefix in FRAMING_PREFIXES)
