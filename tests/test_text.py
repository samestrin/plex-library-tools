import pytest

from plex_library_tools.evidence.text import fold, is_latin, script_of, squash


def test_fold_removes_accents_and_case():
    assert fold("Tōkaren") == "tokaren"
    assert fold("Monstré") == "monstre"
    assert fold("ＡＢＣ") == "abc"  # full-width letters


def test_squash_keeps_only_letters_and_digits():
    assert squash("Nova's Agents of R.A.V.E.N.") == "novasagentsofraven"
    assert squash("1931") == "1931"
    assert squash("銀風") == "銀風"


@pytest.mark.parametrize(
    "text,expected",
    [
        ("Lirien", "latin"),
        ("白鳥のリリエン", "ja"),  # kana makes it Japanese
        ("銀風", "cjk"),  # ideographs only: Japanese or Chinese, undecided
        ("灵域大陆", "cjk"),
        ("꽃게 놀이", "ko"),
        ("1931", "latin"),
        ("", "latin"),
    ],
)
def test_script_of(text, expected):
    assert script_of(text) == expected


@pytest.mark.parametrize("text,latin", [("Tōkaren", True), ("S.T.R.I.K.E.", True), ("東花蓮", False), ("Протокол", False), ("Ginkaze 銀風", False), ("1931", False), ("", False)])
def test_is_latin(text, latin):
    assert is_latin(text) is latin
