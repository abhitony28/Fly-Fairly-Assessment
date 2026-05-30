from flyfairly.normalize import fold_latin, is_non_latin, normalize


def test_fold_latin_lowercases():
    assert fold_latin("JFK") == "jfk"


def test_fold_latin_strips_accents():
    assert fold_latin("São Paulo") == "sao paulo"
    assert fold_latin("München") == "munchen"
    assert fold_latin("Café") == "cafe"


def test_fold_latin_drops_punctuation():
    assert fold_latin("O'Hare") == "o hare"
    assert fold_latin("Dallas/Fort Worth") == "dallas fort worth"


def test_fold_latin_collapses_whitespace():
    assert fold_latin("  Los   Angeles  ") == "los angeles"


def test_is_non_latin_detects_cjk():
    assert is_non_latin("東京")
    assert is_non_latin("北京")
    assert is_non_latin("서울")


def test_is_non_latin_detects_arabic_cyrillic():
    assert is_non_latin("دبي")
    assert is_non_latin("Москва")


def test_is_non_latin_false_for_latin():
    assert not is_non_latin("Tokyo")
    assert not is_non_latin("São Paulo")
    assert not is_non_latin("")


def test_normalize_preserves_non_latin():
    assert normalize("東京") == "東京"
    assert normalize("서울") == "서울"


def test_normalize_folds_latin():
    assert normalize("São Paulo") == "sao paulo"
    assert normalize("HEATHROW") == "heathrow"
