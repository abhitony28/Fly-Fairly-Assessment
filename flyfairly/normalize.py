"""Query and corpus normalization.

Two normalization strategies, chosen by script:

  - For Latin-script input we lowercase, strip diacritics (NFKD), and
    drop punctuation. This collapses "São Paulo" / "Sao Paulo" / "SAO PAULO"
    to a single key. Used for the fuzzy/prefix path.

  - For non-Latin scripts (CJK, Arabic, Cyrillic, Thai, Devanagari, Hebrew,
    Greek) we leave the input alone. Each character carries meaning, so
    typo-folding and case-folding don't apply, and stripping marks would
    corrupt Arabic/Devanagari. We rely on exact match for these scripts —
    which is the right default since users typing 東京 are not making typos.
"""
from __future__ import annotations

import re
import unicodedata

_PUNCT_RE = re.compile(r"[^\w\s]", flags=re.UNICODE)
_WS_RE = re.compile(r"\s+")


# Unicode script ranges. We check the *first* non-space character of the
# query — mixed-script input is rare enough we don't handle it specially.
_NON_LATIN_RANGES = [
    (0x3040, 0x30FF),    # Hiragana + Katakana
    (0x3400, 0x4DBF),    # CJK Extension A
    (0x4E00, 0x9FFF),    # CJK Unified Ideographs
    (0xAC00, 0xD7AF),    # Hangul Syllables
    (0x0600, 0x06FF),    # Arabic
    (0x0750, 0x077F),    # Arabic Supplement
    (0x0400, 0x04FF),    # Cyrillic
    (0x0E00, 0x0E7F),    # Thai
    (0x0590, 0x05FF),    # Hebrew
    (0x0370, 0x03FF),    # Greek
    (0x0900, 0x097F),    # Devanagari
]


def is_non_latin(s: str) -> bool:
    """True if the first significant char is in a non-Latin script range."""
    for ch in s:
        if ch.isspace():
            continue
        cp = ord(ch)
        for lo, hi in _NON_LATIN_RANGES:
            if lo <= cp <= hi:
                return True
        return False
    return False


def fold_latin(s: str) -> str:
    """Lowercase + strip diacritics + drop punctuation. Latin script only."""
    s = unicodedata.normalize("NFKD", s)
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    s = s.lower()
    s = _PUNCT_RE.sub(" ", s)
    s = _WS_RE.sub(" ", s).strip()
    return s


def normalize(s: str) -> str:
    """Public entry: routes Latin vs non-Latin appropriately.

    Latin → fold_latin (aggressive).
    Non-Latin → trim only, preserve every character.
    """
    s = s.strip()
    if not s:
        return ""
    if is_non_latin(s):
        return _WS_RE.sub(" ", s)
    return fold_latin(s)
