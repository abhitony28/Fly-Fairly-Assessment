"""Result post-processing.

Three jobs:
  1. Collapse duplicates if multiple paths returned the same owner — keep
     the highest score and a debug tag for which path matched.
  2. When the query matched a metro (e.g. "LON", "TYO"), surface the metro
     as a single result with its airports nested in `children`.
  3. When the query matched a region/subdivision (e.g. "Hawaii"), return a
     region result grouping the airports in that region. UI can show them
     as one card with members listed.
"""
from __future__ import annotations

from collections import defaultdict

from .models import Airport, Metro, SearchResult
from .index import Index


def collapse_duplicates(results: list[SearchResult]) -> list[SearchResult]:
    """If the same owner (by iata or metro_code) appears multiple times from
    different match paths, keep only the highest-scoring instance."""
    seen: dict[tuple[str, str], SearchResult] = {}
    for r in results:
        key = (r.kind, r.iata or r.metro_code or r.name)
        if key not in seen or r.score > seen[key].score:
            seen[key] = r
    return sorted(seen.values(), key=lambda r: r.score, reverse=True)


def expand_metro(metro: Metro, score: float, matched_on: str, idx: Index) -> SearchResult:
    """Build a metro result with its airports nested as children."""
    children = []
    for iata in metro.airports:
        a = idx.airports.get(iata)
        if not a:
            continue
        subtitle = f"{a.city}, {a.country_name}" if a.city else a.country_name
        children.append(
            SearchResult(
                kind="airport",
                iata=a.iata,
                name=a.name,
                subtitle=subtitle,
                country=a.country,
                country_name=a.country_name,
                subdivision=a.subdivision,
                score=score,
                matched_on=f"{matched_on}:metro_member",
            )
        )
    return SearchResult(
        kind="metro",
        metro_code=metro.code,
        name=metro.name,
        subtitle=f"{len(children)} airports · {metro.country_name}",
        country=metro.country,
        country_name=metro.country_name,
        score=score,
        matched_on=matched_on,
        children=children,
    )


def build_region(
    name: str,
    country_name: str,
    country: str,
    airports: list[Airport],
    score: float,
    matched_on: str,
) -> SearchResult:
    """Build a region rollup result (e.g. 'Hawaii' → 4 airports)."""
    children = [
        SearchResult(
            kind="airport",
            iata=a.iata,
            name=a.name,
            subtitle=f"{a.city}, {a.country_name}" if a.city else a.country_name,
            country=a.country,
            country_name=a.country_name,
            subdivision=a.subdivision,
            score=score,
            matched_on=f"{matched_on}:region_member",
        )
        for a in sorted(airports, key=lambda x: x.popularity, reverse=True)
    ]
    return SearchResult(
        kind="region",
        name=name,
        subtitle=f"{len(children)} airports · {country_name}",
        country=country,
        country_name=country_name,
        subdivision=name,
        score=score,
        matched_on=matched_on,
        children=children,
    )


def annotate_same_name(results: list[SearchResult]) -> list[SearchResult]:
    """If top airports share a normalized name (e.g. three 'London' airports),
    augment the subtitle so the UI can show distinguishing context.

    Our subtitles already include `{city}, {country_name}`, so the natural
    distinguisher is the subdivision. We only re-write when needed.
    """
    name_groups: dict[str, list[SearchResult]] = defaultdict(list)
    for r in results:
        if r.kind == "airport":
            name_groups[r.name.lower()].append(r)
    for group in name_groups.values():
        if len(group) > 1:
            for r in group:
                if r.subdivision and r.subdivision not in r.subtitle:
                    r.subtitle = f"{r.subdivision}, {r.country_name}"
    return results
