"""Every tool's TOON result decodes, with the TOON project's own decoder, to the same data as its --json result."""

import json

import pytest

from plex_library_tools.cli import (correct_dirs, home, make_movie_extras, make_movie_years, make_seasons, make_shows,
                                    reduce_duplicates, runner, tv)

toon_format = pytest.importorskip("toon_format")  # a dev dependency on Python 3.10+


@pytest.fixture
def library(tmp_path, tmp_path_factory, monkeypatch):
    import os

    home_dir = tmp_path_factory.mktemp("home")
    monkeypatch.setenv("HOME", str(home_dir))
    monkeypatch.chdir(home_dir)  # no ./.env from the repo
    for name in [n for n in os.environ if n.startswith("PLT_")]:
        monkeypatch.delenv(name)
    monkeypatch.setattr(runner.sys.stdin, "isatty", lambda: False, raising=False)
    monkeypatch.setattr(reduce_duplicates.shutil, "which", lambda name: None)  # no real ffprobe
    monkeypatch.setattr(make_movie_extras.shutil, "which", lambda name: None)
    for rel in ("Qwzx.Show.S01E01.1080p.WEB-DL.mkv", "Movie, With: Odd \"Name\" (2001)/m.mkv", "Show (2001)/Show.S02E01.mkv",
                "Movie (1999)/Movie (1999).mkv", "Movie (1999)/Extras/Trailer.mkv", "Qwzx #1 - 05.mkv"):
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_bytes(b"x" * (100 if "Trailer" in rel else 10_000))
    return tmp_path


def results(capsys, main, *argv, codes=(0, 3), quiet=False):
    """The --json data and the --axi text; both runs must exit with one of `codes`. stderr may hold diagnostics
    (a missing ffprobe), never the result or an error."""
    out = {}
    for flag in ("--json", "--axi"):
        capsys.readouterr()
        try:
            code = main([*argv, flag])
        except SystemExit as err:
            code = err.code
        captured = capsys.readouterr()
        assert code in codes and "error" not in captured.err.lower() and not captured.err.startswith(("{", "tool:")), (flag, code, captured.err)
        assert not quiet or captured.err == "", (flag, captured.err)  # an error result is on stdout, nothing on stderr
        out[flag] = captured.out
    return json.loads(out["--json"]), out["--axi"]


@pytest.mark.parametrize("main,folder", [
    (correct_dirs.main, ""), (make_shows.main, ""), (make_seasons.main_one, "Show (2001)"), (make_seasons.main_all, ""),
    (make_movie_years.main, ""), (make_movie_extras.main, ""), (reduce_duplicates.main, ""),
])
def test_each_tool_result_decodes_to_its_json(capsys, library, main, folder):
    data, toon = results(capsys, main, str(library / folder), "--full", "--fields", "path,decided_by,score,moves")
    assert "error" not in data and data["folders"] and toon_format.decode(toon) == data


def test_the_home_view_decodes_to_its_json(capsys, library, monkeypatch):
    monkeypatch.chdir(library)
    data, toon = results(capsys, home.main, codes=(0,))
    assert "error" not in data and toon_format.decode(toon) == data


@pytest.mark.parametrize("argv", [["--bogus"], ["/no/such/folder"], ["--fields", "colour"]])
def test_errors_decode_to_their_json(capsys, library, argv):
    data, toon = results(capsys, make_movie_years.main, *argv, codes=(2,), quiet=True)
    assert data["error"]["code"] == "usage" and toon_format.decode(toon) == data


def test_override_results_decode(capsys, library):
    data, toon = results(capsys, tv.main, "--get-override", "Qwzx: \"odd\", name", codes=(0,))
    assert data["override"]["name"] is None and toon_format.decode(toon) == data
