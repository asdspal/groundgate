"""Minimal readiness flag used by the demo wait loop (M0.7)."""

_ready = True


def is_ready() -> bool:
    return _ready
