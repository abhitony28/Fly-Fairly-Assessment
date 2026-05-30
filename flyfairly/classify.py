"""Classify a query so we can route it to the right lookup path.

The pipeline runs every applicable lookup and lets the ranker merge results
— but most queries hit one path cleanly. Classification is also useful for
short-circuiting expensive paths (we skip fuzzy entirely for valid IATAs).
"""
from __future__ import annotations

from .normalize import is_non_latin

_IATA_CHARS = set("ABCDEFGHIJKLMNOPQRSTUVWXYZ")


def looks_like_code(s: str) -> bool:
    """3-letter ASCII uppercase token → candidate for IATA or metro code."""
    s = s.strip().upper()
    if len(s) != 3:
        return False
    return all(c in _IATA_CHARS for c in s)


def is_short(s: str) -> bool:
    """≤ 3 chars after stripping. Affects typo tolerance — never typo-correct
    short strings, the edit-distance signal is too weak to be trusted."""
    return len(s.strip()) <= 3


def is_cjk_or_other_script(s: str) -> bool:
    """Convenience re-export to keep callers from importing normalize directly."""
    return is_non_latin(s)
