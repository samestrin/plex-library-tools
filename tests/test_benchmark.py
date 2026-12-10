"""The benchmark script runs and reports every command (a small library, so it stays fast)."""

import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("axi_size", ROOT / "benchmarks" / "axi_size.py")
bench = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = bench
spec.loader.exec_module(bench)


def test_every_command_is_measured_and_toon_is_smaller():
    rows = bench.measure(5)
    assert [r["command"] for r in rows] == [c[0] for c in bench.COMMANDS]
    assert all(0 < r["toon"] < r["json"] for r in rows)
    text = bench.report(rows, 5)
    assert text.startswith("# Benchmark") and "| **total** |" in text


def test_the_committed_results_name_this_version():
    from plex_library_tools import __version__

    assert f"plex-library-tools {__version__} on" in (ROOT / "benchmarks" / "RESULTS.md").read_text(encoding="utf-8")
