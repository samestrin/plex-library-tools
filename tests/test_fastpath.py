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


def test_every_command_goes_through_the_fast_path_to_its_tool(monkeypatch):
    import importlib.util

    spec = importlib.util.spec_from_file_location("build_zipapp", ROOT / "scripts" / "build_zipapp.py")
    build = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(build)
    assert fastpath.TARGETS == build.TOOLS and set(SCRIPTS) == set(build.TOOLS) and len(SCRIPTS) == 10
    called = []
    monkeypatch.setattr(fastpath, "_run", lambda command: called.append(command) or 0)
    for command, function in SCRIPTS.items():
        getattr(fastpath, function)()
        assert called[-1] == command  # each entry point runs its own tool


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
