"""Search orchestrator.

The pipeline:

  1. Normalize the query (Latin-fold or preserve non-Latin).
  2. Run every applicable lookup in parallel — they're all O(1) or bounded.
     Paths short-circuit themselves when they don't apply (e.g. fuzzy is
     skipped for valid IATAs because typo correction on 3-char codes is too
     loose to be useful).
  3. Merge candidates → collapse duplicates → sort by score.
  4. Hand off to disambiguate to:
       - expand metros into children
       - build region rollups
       - augment titles when same-name airports cluster
  5. Truncate to `limit`.

Why "everything in parallel then merge" instead of "if code, return; elif
non-latin, return; ...": some queries legitimately match multiple paths
("PAR" is both a valid IATA candidate AND a metro code AND prefix-matches
"Paris"). Running every path and ranking is simpler than ordering branches.
"""
from __future__ import annotations

import time
from typing import Optional

from rapidfuzz import fuzz, process

from .disambiguate import (
    annotate_same_name,
    build_region,
    collapse_duplicates,
    expand_metro,
)
from .index import Index, Owner
from .models import Airport, Metro, SearchResponse, SearchResult
from .normalize import fold_latin, is_non_latin, normalize
from .rank import (
    FUZZY_FIELD_WEIGHT,
    POSITION_MULT_MIDDLE,
    POSITION_MULT_PREFIX,
    POSITION_MULT_TYPO,
    POSITION_MULT_WORD,
    SCORE_AIRPORT_NAME_EXACT,
    SCORE_ALIAS_EXACT,
    SCORE_CITY_EXACT,
    SCORE_COUNTRY_EXACT,
    SCORE_FUZZY_MAX,
    SCORE_IATA_EXACT,
    SCORE_IATA_EXACT_LOWERCASE,
    SCORE_ICAO_EXACT,
    SCORE_LOCALIZED_NAME_EXACT,
    SCORE_METRO_CODE_EXACT,
    SCORE_METRO_CODE_EXACT_LOWERCASE,
    SCORE_METRO_NAME_EXACT,
    SCORE_NON_LATIN_EXACT,
    SCORE_SUBDIVISION_EXACT,
    apply_popularity,
    min_fuzzy_ratio_for,
)


def _airport_result(a: Airport, score: float, matched_on: str) -> SearchResult:
    subtitle = f"{a.city}, {a.country_name}" if a.city else a.country_name
    return SearchResult(
        kind="airport",
        iata=a.iata,
        name=a.name,
        subtitle=subtitle,
        country=a.country,
        country_name=a.country_name,
        subdivision=a.subdivision,
        score=apply_popularity(score, a.popularity),
        matched_on=matched_on,
    )


def _wrap_owner(o: Owner, score: float, matched_on: str, idx: Index) -> SearchResult:
    """Convert an Airport or Metro candidate into a SearchResult.

    Metros are expanded (children populated). Airports become a single result.
    """
    if isinstance(o, Metro):
        return expand_metro(o, apply_popularity(score, o.popularity), matched_on, idx)
    return _airport_result(o, score, matched_on)


def search(idx: Index, query: str, limit: int = 10) -> SearchResponse:
    t0 = time.perf_counter()
    raw = query.strip()
    if not raw:
        return SearchResponse(query=query, took_ms=0.0, count=0, results=[])

    norm = normalize(raw)
    is_nl = is_non_latin(raw)
    candidates: list[SearchResult] = []

    # ---------------------------------------------------------------
    # 1. Exact code lookups (IATA, ICAO, metro code)
    #
    # Codes are case-sensitive in spirit: real users typing a code use
    # all-caps. If the user wrote mixed-case ("Goa", "Lon"), they probably
    # meant a word, not the airport code. We still try the lookup so cases
    # like "jfk" work, but with a lower score so curated aliases win on
    # ambiguous inputs.
    # ---------------------------------------------------------------
    raw_token = raw.strip()
    code = raw_token.upper()
    is_uppercase_token = raw_token.isupper()
    if len(code) == 3 and code.isascii() and code.isalpha():
        if code in idx.by_iata:
            score = SCORE_IATA_EXACT if is_uppercase_token else SCORE_IATA_EXACT_LOWERCASE
            candidates.append(_airport_result(idx.by_iata[code], score, "iata_exact"))
        if code in idx.by_metro_code:
            score = SCORE_METRO_CODE_EXACT if is_uppercase_token else SCORE_METRO_CODE_EXACT_LOWERCASE
            candidates.append(
                _wrap_owner(idx.by_metro_code[code], score, "metro_code_exact", idx)
            )
    if len(code) == 4 and code.isascii() and code.isalpha():
        if code in idx.by_icao:
            candidates.append(_airport_result(idx.by_icao[code], SCORE_ICAO_EXACT, "icao_exact"))

    # ---------------------------------------------------------------
    # 2. Non-Latin exact match (CJK, Arabic, ...). No fuzzy on these.
    # ---------------------------------------------------------------
    if is_nl:
        for owner in idx.non_latin.get(norm, []):
            candidates.append(_wrap_owner(owner, SCORE_NON_LATIN_EXACT, "non_latin_exact", idx))

    # ---------------------------------------------------------------
    # 3. Latin exact-name lookup (city, alias, airport name, metro name,
    #    localized Latin-script name). One dict has all of them — we
    #    re-score below based on where the match actually came from so
    #    that "Heathrow" (alias) ranks higher than a generic name hit.
    # ---------------------------------------------------------------
    if not is_nl and norm:
        for owner in idx.exact_name.get(norm, []):
            score = _classify_exact_match(owner, norm)
            candidates.append(_wrap_owner(owner, score, "exact_name", idx))

    # ---------------------------------------------------------------
    # 4. Subdivision (state/region) rollup — "Hawaii", "Ontario", "Bali"
    # ---------------------------------------------------------------
    if not is_nl and norm:
        sub_airports = idx.by_subdivision.get(norm, [])
        if sub_airports:
            # Group by (country, subdivision) so "Ontario" doesn't conflate
            # Canadian Ontario with anything else of the same name.
            countries = {(a.country, a.country_name, a.subdivision) for a in sub_airports}
            for country, country_name, sub in countries:
                members = [
                    a for a in sub_airports
                    if a.country == country and a.subdivision == sub
                ]
                candidates.append(
                    build_region(
                        name=sub,
                        country_name=country_name,
                        country=country,
                        airports=members,
                        score=SCORE_SUBDIVISION_EXACT,
                        matched_on="subdivision_exact",
                    )
                )

    # ---------------------------------------------------------------
    # 5. Country exact (low priority — only surfaces if nothing else matched)
    # ---------------------------------------------------------------
    if not is_nl and norm:
        country_airports = idx.by_country_name.get(norm, [])
        if country_airports and not candidates:
            # Top-3 by popularity only — full list would flood the UI
            for a in sorted(country_airports, key=lambda x: x.popularity, reverse=True)[:3]:
                candidates.append(_airport_result(a, SCORE_COUNTRY_EXACT, "country_exact"))

    # ---------------------------------------------------------------
    # 6. Fuzzy match (Latin only). One unified path handles three regimes:
    #    typo correction, prefix autocomplete, and substring-anywhere.
    #    The position multiplier (see rank.py) distinguishes them: a
    #    query that lines up at position 0 of the haystack scores much
    #    higher than the same WRatio anchored in the middle, so
    #    "bali"→"balikpapan" (prefix) beats "land"→"iceland" (mid-substring)
    #    even though both have partial_ratio = 100.
    # ---------------------------------------------------------------
    if not is_nl and norm:
        cutoff = min_fuzzy_ratio_for(norm)
        if cutoff < 100:
            # We ask rapidfuzz for many candidates (limit=50) because we'll
            # be rescoring with the position multiplier — the top WRatio
            # match isn't always the top final match once position is
            # taken into account.
            corpus_strings = [t[0] for t in idx.fuzzy_strings]
            matches = process.extract(
                norm,
                corpus_strings,
                scorer=fuzz.WRatio,
                limit=50,
                score_cutoff=cutoff,
            )
            best_per_owner: dict[int, tuple[float, Owner, str]] = {}
            for matched_str, ratio, position in matches:
                if matched_str == norm:
                    # Exact match — already handled by exact_name path
                    # with a much higher score. Skip to avoid noise.
                    continue
                _, owner, field = idx.fuzzy_strings[position]
                weight = FUZZY_FIELD_WEIGHT.get(field, 0.8)
                pos_mult = _position_multiplier(matched_str, norm)
                fuzzy_score = SCORE_FUZZY_MAX * (ratio / 100.0) * weight * pos_mult
                oid = id(owner)
                prev = best_per_owner.get(oid)
                if prev is None or fuzzy_score > prev[0]:
                    best_per_owner[oid] = (fuzzy_score, owner, field)
            for fuzzy_score, owner, field in best_per_owner.values():
                candidates.append(_wrap_owner(owner, fuzzy_score, f"fuzzy:{field}", idx))

    # ---------------------------------------------------------------
    # 7. Merge, dedup, sort
    # ---------------------------------------------------------------
    merged = collapse_duplicates(candidates)
    merged = annotate_same_name(merged)
    merged = merged[:limit]

    took_ms = (time.perf_counter() - t0) * 1000
    return SearchResponse(
        query=query,
        took_ms=round(took_ms, 2),
        count=len(merged),
        results=merged,
    )


def _classify_exact_match(owner: Owner, norm: str) -> float:
    """Decide which exact-match score band to award based on where the string
    sits inside the owner — city beats airport-name beats alias beats
    localized name. We re-check the owner's fields because the unified
    exact_name dict doesn't carry field provenance.
    """
    if isinstance(owner, Metro):
        if fold_latin(owner.name) == norm:
            return SCORE_METRO_NAME_EXACT
        if any(fold_latin(a) == norm for a in owner.aliases):
            return SCORE_ALIAS_EXACT
        return SCORE_LOCALIZED_NAME_EXACT
    # Airport
    if owner.city and fold_latin(owner.city) == norm:
        return SCORE_CITY_EXACT
    if any(fold_latin(a) == norm for a in owner.aliases):
        return SCORE_ALIAS_EXACT
    if fold_latin(owner.name) == norm:
        return SCORE_AIRPORT_NAME_EXACT
    return SCORE_LOCALIZED_NAME_EXACT


def _position_multiplier(corpus_str: str, query: str) -> float:
    """Boost or demote a fuzzy match based on WHERE the query sits in the
    corpus string. Same WRatio means very different things at different
    positions:

      "bali" in "balikpapan"  (start)           → strong signal: 1.50×
      "york" in "new york"    (start of word)   → still strong: 1.30×
      "land" in "iceland"     (mid/end)         → weak signal:   0.85×
      "londn" vs "london"     (typo, no sub)    → trust WRatio:  1.00×
    """
    if corpus_str.startswith(query):
        return POSITION_MULT_PREFIX
    if (" " + query) in corpus_str:
        return POSITION_MULT_WORD
    if query in corpus_str:
        return POSITION_MULT_MIDDLE
    return POSITION_MULT_TYPO


