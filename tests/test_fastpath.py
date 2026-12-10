"""The installed commands answer the version flags before any tool module loads, and run the tool otherwise."""

import re
import subprocess
import sys
from pathlib import Path

import pytest

from plex_library_tools import __version__, fastpath

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = dict(re.findall(r'^(plex[\w-]+) = "plex_library_tools\.fastpath:(\w+)"$',
                          (ROOT / "pyproject.toml").read_text(encoding="utf-8"), re.MULTILINE))


def test_every_command_goes_through_the_fast_path():
    build = (ROOT / "scripts" / "build_zipapp.py").read_text(encoding="utf-8")
    tools = set(re.findall(r'^    "(plex[\w-]+)": "plex_library_tools', build, re.MULTILINE))
    assert set(SCRIPTS) == tools and len(tools) == 10
    assert all(callable(getattr(fastpath, f)) for f in SCRIPTS.values())


@pytest.mark.parametrize("flag", ["-v", "-V", "--version"])
def test_the_version_loads_no_tool_module(flag):
    probe = (f"import sys; sys.argv = ['x', '{flag}']; from plex_library_tools import fastpath; fastpath.reduce_duplicates(); "
             "print(sorted(m for m in sys.modules if m.startswith('plex_library_tools')))")
    done = subprocess.run([sys.executable, "-c", probe], capture_output=True, text=True, cwd=ROOT)
    lines = done.stdout.splitlines()
    assert lines[0] == __version__ and lines[1] == "['plex_library_tools', 'plex_library_tools.fastpath']", done.stderr


def test_other_arguments_run_the_tool(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["plex_make_movie_years", "--help"])
    with pytest.raises(SystemExit) as err:
        fastpath.make_movie_years()
    assert err.value.code == 0 and capsys.readouterr().out.startswith("usage: plex_make_movie_years")
