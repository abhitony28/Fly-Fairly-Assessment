"""In-memory index.

Loaded once at app startup. Holds the curated data plus pre-computed lookup
maps for every path we use at query time:

  iata          uppercase IATA → Airport       (exact code lookup)
  icao          uppercase ICAO → Airport
  metro_code    uppercase metro code → Metro   ("LON" → London metro)
  exact_name    normalized name → list[Airport|Metro]   (Latin exact match)
  non_latin     raw non-Latin string → list[Airport|Metro]
  subdivision   normalized subdivision → list[Airport]  (state/region rollup)
  country_name  normalized country → list[Airport]
  fuzzy_strings list[(normalized_string, owner)]  (for rapidfuzz scoring)

Memory footprint: ~5 MB for 140 airports + 16 metros.
"""
from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path
from typing import Iterable, Union

from .models import Airport, Metro
from .normalize import fold_latin, normalize

import unicodedata


def _is_combining(ch: str) -> bool:
    return unicodedata.combining(ch) != 0

DATA_DIR = Path(__file__).resolve().parent.parent / "data" / "curated"

Owner = Union[Airport, Metro]


class Index:
    def __init__(
        self,
        airports: list[Airport],
        metros: list[Metro],
    ) -> None:
        self.airports = {a.iata.upper(): a for a in airports}
        self.metros = {m.code.upper(): m for m in metros}

        # ---- exact code lookups ----
        self.by_iata: dict[str, Airport] = {a.iata.upper(): a for a in airports}
        self.by_icao: dict[str, Airport] = {
            a.icao.upper(): a for a in airports if a.icao
        }
        self.by_metro_code: dict[str, Metro] = {m.code.upper(): m for m in metros}

        # ---- exact normalized-text lookups (Latin script) ----
        self.exact_name: dict[str, list[Owner]] = defaultdict(list)
        # ---- non-Latin script exact lookups (CJK, Arabic, ...) ----
        self.non_latin: dict[str, list[Owner]] = defaultdict(list)
        # ---- region rollup ----
        self.by_subdivision: dict[str, list[Airport]] = defaultdict(list)
        self.by_country_name: dict[str, list[Airport]] = defaultdict(list)

        # ---- fuzzy corpus: every searchable string mapped back to its owner ----
        # Each entry is (normalized_string, owner, field_tag). field_tag is used
        # so the ranker knows whether a fuzzy hit was against city, alias, or
        # airport name.
        self.fuzzy_strings: list[tuple[str, Owner, str]] = []

        self._index_airports(airports)
        self._index_metros(metros)

    # -----------------------------------------------------------------
    def _add_exact(self, text, owner: Owner) -> None:  # type: ignore[no-untyped-def]
        if not text:
            return
        norm = fold_latin(text)
        if norm:
            self.exact_name[norm].append(owner)

    def _add_non_latin(self, text, owner: Owner) -> None:  # type: ignore[no-untyped-def]
        if text:
            self.non_latin[text.strip()].append(owner)

    def _add_searchable(self, text, owner: Owner) -> None:  # type: ignore[no-untyped-def]
        """Route to Latin or non-Latin index based on script. Used for any
        field that might contain either (aliases, localized names)."""
        if not text:
            return
        if any(ord(c) > 127 and not _is_combining(c) for c in text):
            # Non-ASCII content: check if it's actually a non-Latin script
            # (vs Latin-with-diacritics like São Paulo).
            from .normalize import is_non_latin
            if is_non_latin(text):
                self._add_non_latin(text, owner)
                return
        self._add_exact(text, owner)

    def _add_fuzzy(self, text, owner: Owner, field: str) -> None:  # type: ignore[no-untyped-def]
        if not text:
            return
        norm = fold_latin(text)
        if norm:
            self.fuzzy_strings.append((norm, owner, field))

    # -----------------------------------------------------------------
    def _index_airports(self, airports: Iterable[Airport]) -> None:
        for a in airports:
            self._add_searchable(a.city, a)
            self._add_searchable(a.name, a)
            for alias in a.aliases:
                self._add_searchable(alias, a)
            for lang, name in a.names.items():
                self._add_searchable(name, a)

            # Fuzzy is Latin-only — non-Latin scripts go through exact match.
            self._add_fuzzy(a.city, a, "city")
            self._add_fuzzy(a.name, a, "name")
            for alias in a.aliases:
                self._add_fuzzy(alias, a, "alias")

            if a.subdivision:
                self.by_subdivision[fold_latin(a.subdivision)].append(a)
            self.by_country_name[fold_latin(a.country_name)].append(a)

    def _index_metros(self, metros: Iterable[Metro]) -> None:
        for m in metros:
            self._add_searchable(m.name, m)
            for alias in m.aliases:
                self._add_searchable(alias, m)
            for lang, name in m.names.items():
                self._add_searchable(name, m)
            self._add_fuzzy(m.name, m, "metro")
            for alias in m.aliases:
                self._add_fuzzy(alias, m, "metro_alias")

    # -----------------------------------------------------------------
    def airports_in_metro(self, metro_code: str) -> list[Airport]:
        return [
            self.airports[a]
            for a in self.metros[metro_code.upper()].airports
            if a in self.airports
        ]


# -----------------------------------------------------------------
def load_index(data_dir: Path = DATA_DIR) -> Index:
    airports_raw = json.loads((data_dir / "airports.json").read_text(encoding="utf-8"))
    metros_raw = json.loads((data_dir / "metros.json").read_text(encoding="utf-8"))
    airports = [Airport(**a) for a in airports_raw]
    metros = [Metro(**m) for m in metros_raw]
    return Index(airports, metros)
