"""Every tool's TOON result decodes, with the TOON project's own decoder, to the same data as its --json result."""

import json

import pytest

from plex_library_tools.cli import (correct_dirs, home, make_movie_extras, make_movie_years, make_seasons, make_shows,
                                    reduce_duplicates, runner, tv)

toon_format = pytest.importorskip("toon_format")  # a dev dependency on Python 3.10+


@pytest.fixture
def library(tmp_path, tmp_path_factory, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path_factory.mktemp("home")))
    monkeypatch.setattr(runner.sys.stdin, "isatty", lambda: False, raising=False)
    for rel in ("Qwzx.Show.S01E01.1080p.WEB-DL.mkv", "Movie, With: Odd \"Name\" (2001)/m.mkv", "Show (2001)/Show.S02E01.mkv",
                "Movie (1999)/Movie (1999).mkv", "Movie (1999)/Extras/Trailer.mkv", "Qwzx #1 - 05.mkv"):
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_bytes(b"x" * (100 if "Trailer" in rel else 10_000))
    return tmp_path


def results(capsys, main, *argv):
    out = {}
    for flag in ("--json", "--axi"):
        capsys.readouterr()
        try:
            main([*argv, flag])
        except SystemExit:
            pass
        out[flag] = capsys.readouterr().out
    return json.loads(out["--json"]), out["--axi"]


@pytest.mark.parametrize("main,folder", [
    (correct_dirs.main, ""), (make_shows.main, ""), (make_seasons.main_one, "Show (2001)"), (make_seasons.main_all, ""),
    (make_movie_years.main, ""), (make_movie_extras.main, ""), (reduce_duplicates.main, ""),
])
def test_each_tool_result_decodes_to_its_json(capsys, library, main, folder):
    data, toon = results(capsys, main, str(library / folder), "--full", "--fields", "path,decided_by,score,moves")
    assert toon_format.decode(toon) == data


def test_the_home_view_decodes_to_its_json(capsys, library, monkeypatch):
    monkeypatch.chdir(library)
    data, toon = results(capsys, home.main)
    assert toon_format.decode(toon) == data


@pytest.mark.parametrize("argv", [["--bogus"], ["/no/such/folder"], ["--fields", "colour"]])
def test_errors_decode_to_their_json(capsys, library, argv):
    data, toon = results(capsys, make_movie_years.main, *argv)
    assert "error" in data and toon_format.decode(toon) == data


def test_override_results_decode(capsys, library):
    data, toon = results(capsys, tv.main, "--get-override", "Qwzx: \"odd\", name")
    assert toon_format.decode(toon) == data
