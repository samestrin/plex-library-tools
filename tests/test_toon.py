"""TOON encoding, checked against examples from the TOON specification (toonformat.dev)."""

import math

import pytest

from plex_library_tools.cli.toon import encode


def test_objects():
    assert encode({"id": 1, "name": "Ada"}) == "id: 1\nname: Ada"
    assert encode({"user": {"id": 1, "tags": {"a": True}}}) == "user:\n  id: 1\n  tags:\n    a: true"
    assert encode({"empty": {}}) == "empty:"
    assert encode({}) == ""


def test_primitive_arrays_are_inline():
    assert encode({"tags": ["admin", "ops", "dev"]}) == "tags[3]: admin,ops,dev"
    assert encode({"nums": [1, 2.5, None, False]}) == "nums[4]: 1,2.5,null,false"
    assert encode({"items": []}) == "items: []"


def test_uniform_objects_are_tabular():
    data = {"items": [{"sku": "A1", "qty": 2, "price": 9.99}, {"sku": "B2", "qty": 1, "price": 14.5}]}
    assert encode(data) == "items[2]{sku,qty,price}:\n  A1,2,9.99\n  B2,1,14.5"


def test_non_uniform_objects_use_list_form():
    data = {"items": [{"a": 1}, {"b": 2, "c": 3}]}
    assert encode(data) == "items[2]:\n  - a: 1\n  - b: 2\n    c: 3"


@pytest.mark.parametrize("value,text", [
    ("", '""'), ("true", '"true"'), ("null", '"null"'), ("42", '"42"'), ("-3.14", '"-3.14"'), ("05", '"05"'), ("1e-6", '"1e-6"'),
    ("a,b", '"a,b"'), ("a:b", '"a:b"'), ("[x]", '"[x]"'), ("{x}", '"{x}"'), ("-x", '"-x"'), ("#x", '"#x"'), (" x", '" x"'), ("x ", '"x "'),
    ('say "hi"', '"say \\"hi\\""'), ("back\\slash", '"back\\\\slash"'), ("line\nbreak", '"line\\nbreak"'), ("tab\there", '"tab\\there"'),
    ("bell\x07", '"bell\\u0007"'), ("hello world", "hello world"), ("Café", "Café"), ("Movie (2020)", "Movie (2020)"),
])
def test_string_quoting(value, text):
    assert encode({"v": value}) == f"v: {text}"


def test_keys_are_quoted_only_when_needed():
    assert encode({"my-key": 1, "a.b_c": 2, "1x": 3}) == '"my-key": 1\na.b_c: 2\n"1x": 3'
    assert encode({"rows": [{"my field": 1}]}) == 'rows[1]{"my field"}:\n  1'


def test_numbers_are_canonical():
    assert encode({"a": 1.0, "b": -0.0, "c": 0.1, "d": math.nan, "e": math.inf, "f": 10**21}) == \
        "a: 1\nb: 0\nc: 0.1\nd: null\ne: null\nf: 1000000000000000000000"


def test_cells_with_the_delimiter_are_quoted():
    assert encode({"rows": [{"a": "x,y", "b": "z"}]}) == 'rows[1]{a,b}:\n  "x,y",z'


def test_no_trailing_newline_or_spaces():
    text = encode({"a": {"b": [{"c": 1}]}, "d": "e"})
    assert not text.endswith("\n") and all(line == line.rstrip() for line in text.split("\n"))


def test_small_and_large_floats_are_written_out_exactly():
    assert encode({"a": 1e-20, "b": 1.2345678901234567e-10, "c": 1.5e21, "d": 5e-324 > 0}) == \
        "a: 0.00000000000000000001\nb: 0.00000000012345678901234568\nc: 1500000000000000000000\nd: true"


def test_root_arrays_and_list_items():
    assert encode([1, "a"]) == "[2]: 1,a"
    assert encode([]) == "[]"
    assert encode({"x": [{"a": 1}, {}]}) == "x[2]:\n  - a: 1\n  -"
    assert encode({"x": [[1, 2], [3]]}) == "x[2]:\n  - [2]: 1,2\n  - [1]: 3"
    assert encode({"t": (1, 2)}) == "t[2]: 1,2"
