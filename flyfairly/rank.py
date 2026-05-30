"""Scoring weights and ranking helpers.

Score formula:
    score = base_match_score + popularity_boost - typo_penalty

`base_match_score` depends on which field matched, so an exact alias hit
outranks a fuzzy airport-name hit. The exact-beats-fuzzy contract is
enforced by the wide score gap between exact paths (>=600) and fuzzy
(<=300).

`popularity_boost` is small (0-40). It only changes ordering when two
candidates tie on field match, which is exactly when we want it to:
"London" should disambiguate to LHR (popularity 3) above LOZ (popularity 0).

`typo_penalty` is applied inside fuzzy scoring (already subtracted from
the rapidfuzz ratio).
"""
from __future__ import annotations

# ---------------------------------------------------------------------------
# Score floors per match type. Numbers are picked so:
#   1. Any exact path beats every fuzzy path  (>= 600  vs  <= 300)
#   2. IATA > metro > city/alias > airport name > subdivision rollup > country
#   3. Popularity boost (0..40) never inverts these tiers
# ---------------------------------------------------------------------------
SCORE_IATA_EXACT = 1000
# Lower-confidence IATA: user typed "Goa" (mixed-case) which uppercases to a
# real IATA (GOA = Genoa). User probably meant the word "Goa", not the code.
# Set below alias exact (780) so curated aliases beat the accidental code hit.
SCORE_IATA_EXACT_LOWERCASE = 600
SCORE_ICAO_EXACT = 950
SCORE_METRO_CODE_EXACT = 950
SCORE_METRO_CODE_EXACT_LOWERCASE = 600
SCORE_NON_LATIN_EXACT = 850     # 東京 → metro/airport
SCORE_CITY_EXACT = 800
SCORE_ALIAS_EXACT = 780
SCORE_LOCALIZED_NAME_EXACT = 770
SCORE_METRO_NAME_EXACT = 760
SCORE_AIRPORT_NAME_EXACT = 700
SCORE_SUBDIVISION_EXACT = 650   # "Hawaii" → region rollup
SCORE_COUNTRY_EXACT = 500       # surface a country result only when nothing
                                # better exists

# Fuzzy hits sit well below all exact hits.
SCORE_FUZZY_MAX = 300
SCORE_FUZZY_MIN = 100

# Position multipliers, applied on top of fuzzy_score * field_weight. Same
# fuzzy WRatio can land in very different places inside the haystack — and
# that placement should change the score. "bali" appearing at position 0
# of "balikpapan" is a much stronger signal than "land" appearing at the
# end of "iceland".
POSITION_MULT_PREFIX  = 1.50   # query is at start of corpus string
POSITION_MULT_WORD    = 1.30   # query is at start of a later word ("york" → "new york")
POSITION_MULT_TYPO    = 1.00   # query isn't a substring at all — trust WRatio's typo detection
POSITION_MULT_MIDDLE  = 0.85   # query is a substring but anchored neither at start nor at word boundary

POPULARITY_BOOST = {0: 0, 1: 10, 2: 25, 3: 40}

# Field-weighted fuzzy scoring. The intuition: aliases and cities are short,
# intentional strings users actually type; long airport names are noisy
# because partial-match scorers (WRatio) reward substring hits inside them
# (e.g. "kasho" vs "Kashgar Laining International Airport" scores the same
# as "kasho" vs "kashi" — but the second is the right answer). Demoting
# name matches lets the intentional fields win on ties.
FUZZY_FIELD_WEIGHT = {
    "alias": 1.00,
    "city": 1.00,
    "metro": 1.00,       # matching a metro name is as intentional as a city
    "metro_alias": 1.00,
    "name": 0.60,        # noisy — long strings encourage spurious WRatio hits
}


# ---------------------------------------------------------------------------
# Typo tolerance is *length-banded*. Allowing 2 edits on a 4-char query lets
# "Bali" match "Balikpapan" (BPN) by chance; we'd rather miss a typo than
# return the wrong airport.
#
#   length ≤ 3   : 0 edits  (codes never typo-correct)
#   length 4-7   : 1 edit
#   length ≥ 8   : 2 edits
# ---------------------------------------------------------------------------
def max_edits_for(query: str) -> int:
    n = len(query)
    if n <= 3:
        return 0
    if n <= 7:
        return 1
    return 2


def min_fuzzy_ratio_for(query: str) -> float:
    """rapidfuzz WRatio cutoff. Higher = stricter. Length-banded so that
    short strings demand near-exact matches.

    Reference points (1-char substitution → raw ratio):
      4 chars: 3/4 = 75%   (too lossy — keep cutoff above this)
      5 chars: 4/5 = 80%   (1 substitution allowed)
      6 chars: 5/6 = 83%
      7+ chars: WRatio rises above 85 quickly

    Bali-vs-Balikpapan is safe at length 4 because exact alias "Bali" on
    DPS short-circuits fuzzy via _has_strong_exact.
    """
    n = len(query)
    if n <= 2:
        return 100.0   # too short — no fuzzy
    if n == 3:
        return 85.0    # 3-char ok: partial_ratio gives 100 for any prefix
                       # ("ahm" in "ahmedabad") → WRatio ~90, passes
    if n == 4:
        return 85.0    # 1-edit on 4-char raw ratio is 75%, but partial
                       # for prefix-style matches stays high
    if n <= 6:
        return 78.0
    if n <= 8:
        return 75.0
    return 72.0


def apply_popularity(score: float, popularity: int) -> float:
    return score + POPULARITY_BOOST.get(popularity, 0)
