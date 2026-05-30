from flyfairly.rank import (
    SCORE_AIRPORT_NAME_EXACT,
    SCORE_CITY_EXACT,
    SCORE_FUZZY_MAX,
    SCORE_IATA_EXACT,
    SCORE_METRO_CODE_EXACT,
    SCORE_SUBDIVISION_EXACT,
    apply_popularity,
    max_edits_for,
    min_fuzzy_ratio_for,
)


def test_exact_beats_fuzzy():
    """The core ranking contract: any exact match outranks any fuzzy match."""
    assert SCORE_IATA_EXACT > SCORE_FUZZY_MAX
    assert SCORE_CITY_EXACT > SCORE_FUZZY_MAX
    assert SCORE_AIRPORT_NAME_EXACT > SCORE_FUZZY_MAX
    assert SCORE_SUBDIVISION_EXACT > SCORE_FUZZY_MAX


def test_iata_beats_other_exacts():
    assert SCORE_IATA_EXACT > SCORE_METRO_CODE_EXACT
    assert SCORE_IATA_EXACT > SCORE_CITY_EXACT


def test_popularity_doesnt_invert_tiers():
    """Even a tier-3 popularity boost shouldn't push a fuzzy hit above an exact."""
    boosted_fuzzy = apply_popularity(SCORE_FUZZY_MAX, 3)
    assert boosted_fuzzy < SCORE_CITY_EXACT


def test_typo_tolerance_banded():
    assert max_edits_for("JFK") == 0      # short codes: no typos
    assert max_edits_for("Bali") == 1     # 4-char: 1 typo
    assert max_edits_for("Honolulu") == 2 # long: 2 typos


def test_fuzzy_cutoff_strict_for_short():
    """Short strings demand stricter ratios. 1-2 char queries are entirely
    disabled (no fuzzy signal); 3-char gets a high cutoff that only passes
    near-perfect matches like prefix substrings."""
    assert min_fuzzy_ratio_for("Bali") >= min_fuzzy_ratio_for("Honolulu")
    assert min_fuzzy_ratio_for("ab") >= 100   # 2-char: disabled
    assert min_fuzzy_ratio_for("Ahm") < 100   # 3-char: enabled (for prefix-style hits)
    assert min_fuzzy_ratio_for("Ahm") >= 85   # but with a strict bar
