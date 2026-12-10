"""The benchmark measures every tool but the documented exclusions, checks what it counts, and its committed byte
counts are what the script gives today (bytes are the same on every machine; times are not checked)."""

import importlib.util
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


bench = load("axi_size", ROOT / "benchmarks" / "axi_size.py")
zipapp = load("build_zipapp", ROOT / "scripts" / "build_zipapp.py")
RESULTS = ROOT / "benchmarks" / "RESULTS.md"


def test_every_tool_is_measured_or_named_as_excluded():
    measured = {c[0] for c in bench.COMMANDS}
    assert measured | set(bench.EXCLUDED) == set(zipapp.TOOLS) and not measured & set(bench.EXCLUDED)


needs_decoder = pytest.mark.skipif(bench.toon_format is None, reason="toon-format needs Python 3.10+")


@needs_decoder
def test_a_small_run_parses_and_toon_is_smaller():
    rows = bench.measure(5)
    assert [r["command"] for r in rows] == [c[0] for c in bench.COMMANDS]
    assert all(0 < r["toon"] < r["json"] for r in rows)


def test_size_must_be_positive():
    with pytest.raises(ValueError):
        bench.measure(0)


@needs_decoder
def test_the_committed_bytes_are_what_the_script_gives_today():
    from plex_library_tools import __version__

    text = RESULTS.read_text(encoding="utf-8")
    assert f"plex-library-tools {__version__} on" in text
    n = int(re.search(r"n = (\d+)\.", text).group(1))
    committed = {m.group(1): (int(m.group(2)), int(m.group(3)))
                 for m in re.finditer(r"^\| `([^`]+)` \| [^|]+ \| (\d+) \| \d+ \| (\d+) \|", text, re.MULTILINE)}
    assert committed == {r["command"]: (r["json"], r["toon"]) for r in bench.measure(n)}


def test_without_the_decoder_the_benchmark_refuses_to_run(monkeypatch):
    monkeypatch.setattr(bench, "toon_format", None)
    with pytest.raises(RuntimeError, match="TOON decoder"):
        bench.measure(5)
