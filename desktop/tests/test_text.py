import pytest

from scanner.identify.ocr import clearly_other, contains, normalise


@pytest.mark.parametrize("raw, expected", [
    ("Net Wt 100g", "NETWT100G"), ("1O0 g", "100G"), ("1,5 L", "1.5L"), ("A.B.C.", "ABC"), ("ＧＩＮＧＥＲ", "GINGER"), ("ඉඟුරු", "ඉඟුරු"),
])
def test_normalise(raw, expected):
    assert normalise(raw) == expected


@pytest.mark.parametrize("word, text, found", [
    ("GINGER", "PUREGINGERTEA", True), ("GINGER", "GINCER", True), ("GINGER", "VANILLA", False),
    ("100G", "NETWT100G", True), ("100G", "NETWT200G", False), ("100G", "1100G", False), ("15L", "1.5L", False),
    ("100", "1000", False), ("NETWT100G", "NETWI100G", True), ("NETWT100G", "NETWT10G", False), ("LIME", "LIMA", False), ("", "X", False),
])
def test_contains(word, text, found):
    assert contains(word, text) is found


def test_a_similar_word_of_another_product_wins():
    assert contains("STRAWBERRY", "STRAWBERRV", frozenset({"STRAWBERRY", "BLUEBERRY"}))
    assert not contains("ORANGE", "GRANGE", frozenset({"ORANGE", "GRANGE"}))


@pytest.mark.parametrize("word, text, other", [
    ("GINGER", "VANILLA", True), ("NETWT100G", "NETWT200G", True), ("GINGER", "GINGR", False), ("GINGER", "ING", False), ("GINGER", "", False),
])
def test_clearly_other(word, text, other):
    assert clearly_other(word, text) is other
