from flyfairly.classify import is_cjk_or_other_script, is_short, looks_like_code


def test_looks_like_code():
    assert looks_like_code("JFK")
    assert looks_like_code("lhr")
    assert looks_like_code("LON")
    assert not looks_like_code("JF")
    assert not looks_like_code("JFKK")
    assert not looks_like_code("東京")
    assert not looks_like_code("J1K")


def test_is_short():
    assert is_short("JFK")
    assert is_short("LON")
    assert not is_short("LOND")
    assert not is_short("London")


def test_is_cjk_or_other_script():
    assert is_cjk_or_other_script("東京")
    assert not is_cjk_or_other_script("Tokyo")
