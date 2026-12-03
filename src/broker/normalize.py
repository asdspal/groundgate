"""Query normalization and bounds (srd.md section 5.4: 1 to 200 chars, inclusive)."""


class InvalidQuery(Exception):
    code = "INVALID_QUERY"


def normalize_query(raw: object) -> str:
    if not isinstance(raw, str):
        raise InvalidQuery("query must be a string")
    normalized = " ".join(raw.split())
    if not 1 <= len(normalized) <= 200:
        raise InvalidQuery("query must be 1 to 200 characters")
    return normalized
