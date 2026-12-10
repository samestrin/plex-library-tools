"""Text helpers: folding for comparisons and script detection."""

from __future__ import annotations

import unicodedata


def fold(text: str) -> str:
    """Lowercase, width-normalised text without accents ("Tōkaren" -> "tokaren")."""
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c)).casefold()


def squash(text: str) -> str:
    """Folded text with only letters and digits, for loose equality checks."""
    return "".join(c for c in fold(text) if c.isalnum())


def is_latin(text: str) -> bool:
    """True when every letter is a Latin letter ("Tōkaren" yes; "東花蓮" or "Протокол" no)."""
    letters = [c for c in text if c.isalpha()]
    return bool(letters) and all(unicodedata.name(c, "").startswith("LATIN") for c in letters)


def _is_kana(c: str) -> bool:
    return "぀" <= c <= "ヿ" or "ㇰ" <= c <= "ㇿ" or "ｦ" <= c <= "ﾝ"


def _is_hangul(c: str) -> bool:
    return "가" <= c <= "힣" or "ᄀ" <= c <= "ᇿ" or "㄰" <= c <= "㆏"


def _is_ideograph(c: str) -> bool:
    return "一" <= c <= "鿿" or "㐀" <= c <= "䶿" or "豈" <= c <= "﫿"


def script_of(text: str) -> str:
    """The title's script: "ja" (has kana), "ko" (has Hangul), "cjk" (ideographs only) or "latin".

    Ideographs without kana can be Japanese or Chinese, so "cjk" stays undecided
    and is never treated as one language.
    """
    if any(_is_kana(c) for c in text):
        return "ja"
    if any(_is_hangul(c) for c in text):
        return "ko"
    if any(_is_ideograph(c) for c in text):
        return "cjk"
    return "latin"
