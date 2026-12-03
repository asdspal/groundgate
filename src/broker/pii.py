"""PII and secret detection + non-re-hydrating scrubber (R-006, R-040; OD-10).

`scrub` returns a string, never a tuple: no mask map exists anywhere, so nothing
can be re-hydrated later. Deterministic patterns complement the guardrail verdict;
no raw span is logged or stored.
"""

import re
from dataclasses import dataclass

PATTERNS: list[tuple[str, re.Pattern]] = [
    ("AWS_ACCESS_KEY", re.compile(r"\b(AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("AWS_SECRET_KEY", re.compile(r"(?i)aws_secret_access_key\s*[=:]\s*[A-Za-z0-9/+=]{40}")),
    ("SSN", re.compile(r"\b\d{3}-\d{2}-\d{4}\b")),
    ("EMAIL", re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")),
    ("API_KEY", re.compile(r"(?i)\bapi[_-]?key\s*[=:]\s*['\"]?[A-Za-z0-9_\-]{20,}")),
    ("PHONE", re.compile(r"\b\+?1?[-.\s]?\(?\d{3}\)?[-.\s]\d{3}[-.\s]\d{4}\b")),
]


@dataclass(frozen=True)
class Span:
    kind: str
    start: int
    end: int


def detect_spans(text: str) -> list[Span]:
    """Return detected PII/secret spans. Deterministic; no logging of raw text."""
    spans: list[Span] = []
    for kind, pattern in PATTERNS:
        for match in pattern.finditer(text):
            spans.append(Span(kind=kind, start=match.start(), end=match.end()))
    return sorted(spans, key=lambda s: (s.start, -(s.end - s.start)))


def scrub(text: str) -> str:
    """Replace every detected span with a typed placeholder. Returns text only —
    no mask map is produced and nothing can be re-hydrated (OD-10)."""
    spans = detect_spans(text)
    if not spans:
        return text
    out: list[str] = []
    cursor = 0
    for span in spans:
        if span.start < cursor:
            continue  # overlapping span already consumed
        out.append(text[cursor:span.start])
        out.append(f"[REDACTED_{span.kind}]")
        cursor = span.end
    out.append(text[cursor:])
    return "".join(out)


def has_pii_or_secret(text: str) -> bool:
    return bool(detect_spans(text))
