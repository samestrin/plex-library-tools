"""A small TOON encoder (Token-Oriented Object Notation, https://toonformat.dev), standard library only.

It covers what AXI output needs: objects, inline arrays of primitives, tabular arrays of uniform objects
with primitive values, and list form for the rest. Comma delimiter, two-space indent, no trailing newline.
Host values map to JSON first: None is null, a NaN or infinite float is null, a tuple is an array.
"""

from __future__ import annotations

import math
import re
from decimal import Decimal
from typing import Any, List

KEY_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_.]*$")
NUMERIC_RE = re.compile(r"^[+-]?[0-9]+(?:\.[0-9]+)?(?:e[+-]?[0-9]+)?$", re.IGNORECASE)
NEEDS_QUOTES_RE = re.compile(r'[:"\\\[\]{},\x00-\x1f]')
ESCAPES = {"\\": "\\\\", '"': '\\"', "\n": "\\n", "\r": "\\r", "\t": "\\t"}
INDENT = "  "


def _escape(text: str) -> str:
    return '"' + "".join(ESCAPES.get(c, f"\\u{ord(c):04x}" if ord(c) < 0x20 else c) for c in text) + '"'


def _number(value) -> str:
    if isinstance(value, float):
        if not math.isfinite(value):
            return "null"
        if value == int(value) and abs(value) < 1e21:
            return str(int(value))
        text = repr(value)
        if "e" in text or "E" in text:  # no exponent form: write the shortest exact decimal out
            text = format(Decimal(text), "f")
            if "." in text:
                text = text.rstrip("0").rstrip(".")
        return text
    return str(value)


def primitive(value: Any) -> str:
    if value is None:
        return "null"
    if value is True:
        return "true"
    if value is False:
        return "false"
    if isinstance(value, (int, float)):
        text = _number(value)
        return "0" if text == "-0" else text
    text = str(value)
    if (not text or text != text.strip(" \t") or text in ("true", "false", "null") or NUMERIC_RE.match(text)
            or NEEDS_QUOTES_RE.search(text) or text[0] in "-#"):
        return _escape(text)
    return text


def key(name: str) -> str:
    return name if KEY_RE.match(name) else _escape(name)


def _is_primitive(value: Any) -> bool:
    return value is None or isinstance(value, (str, int, float, bool))


def _tabular(items: list) -> bool:
    if not items or not all(isinstance(i, dict) and i for i in items):
        return False
    fields = set(items[0])
    return all(set(i) == fields and all(_is_primitive(v) for v in i.values()) for i in items)


def _field(name: str, value: Any, depth: int, out: List[str]) -> None:
    pad = INDENT * depth
    if isinstance(value, dict):
        out.append(f"{pad}{key(name)}:")
        _object(value, depth + 1, out)
    elif isinstance(value, (list, tuple)):
        _array(key(name), list(value), depth, out)
    else:
        out.append(f"{pad}{key(name)}: {primitive(value)}")


def _object(obj: dict, depth: int, out: List[str]) -> None:
    for name, value in obj.items():
        _field(str(name), value, depth, out)


def _array(label: str, items: list, depth: int, out: List[str]) -> None:
    pad = INDENT * depth
    if not items:
        out.append(f"{pad}{label}: []" if label else f"{pad}[]")
    elif all(_is_primitive(i) for i in items):
        out.append(f"{pad}{label}[{len(items)}]: " + ",".join(primitive(i) for i in items))
    elif _tabular(items):
        fields = list(items[0])
        out.append(f"{pad}{label}[{len(items)}]{{{','.join(key(f) for f in fields)}}}:")
        out.extend(INDENT * (depth + 1) + ",".join(primitive(i[f]) for f in fields) for i in items)
    else:
        out.append(f"{pad}{label}[{len(items)}]:")
        for item in items:
            _list_item(item, depth + 1, out)


def _list_item(item: Any, depth: int, out: List[str]) -> None:
    pad = INDENT * depth
    if _is_primitive(item):
        out.append(f"{pad}- {primitive(item)}")
    elif isinstance(item, dict) and item:
        first = len(out)
        _object(item, depth + 1, out)
        out[first] = f"{pad}- " + out[first][len(INDENT * (depth + 1)):]  # the first field sits on the hyphen line
    elif isinstance(item, dict):
        out.append(f"{pad}-")
    elif not item:
        out.append(f"{pad}- [0]:")  # an empty array as a list item: the header form, since "- []" reads as a string
    else:
        sub: List[str] = []
        _array("", list(item), 0, sub)
        out.append(f"{pad}- " + sub[0])
        out.extend(INDENT * depth + line for line in sub[1:])


def encode(value: Any) -> str:
    """The TOON text for a JSON-like value; a dict at the root gives its fields."""
    out: List[str] = []
    if isinstance(value, dict):
        _object(value, 0, out)
    elif isinstance(value, (list, tuple)):
        _array("", list(value), 0, out)
    else:
        out.append(primitive(value))
    return "\n".join(out)
