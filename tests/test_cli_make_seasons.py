import json

import pytest

from plex_library_tools.cli import correct_dirs, make_seasons, runner
from tests.test_cli_correct_dirs import base_flags


@pytest.fixture
def run(monkeypatch, tmp_path_factory):
    monkeypatch.setenv("HOME", str(tmp_path_factory.mktemp("home")))

    def call(main, *argv, tty=False):
        monkeypatch.setattr(runner.sys.stdin, "isatty", lambda: tty, raising=False)
        return main([str(a) for a in argv])

    return call


@pytest.fixture
def library(make_show, tmp_path):
    make_show("Copper Creek", ["Copper.Creek.S01.GRP/Copper.Creek.S01E01.mkv", "Copper.Creek.S01.GRP/Copper.Creek.S01E01-sample.mkv"])
    make_show("Rar Show", ["Rar.Show.S01.rar", "Rar.Show.S01.r00"])
    make_show("Sorted", ["Season 1/Sorted.S01E01.mkv"])
    return tmp_path


def test_all_seasons_dry_run_flags_each_show_and_changes_nothing(run, library, capsys):
    assert run(make_seasons.main_all, library) == 3
    out = capsys.readouterr().out
    assert "[WOULD MOVE] Copper Creek: 1 file into Season 1" in out
    assert "[ARCHIVES ONLY] Rar Show: archives, no video: extract them first" in out
    assert "[OK] Sorted" in out
    assert "3 folders: 1 would move, 1 ok, 1 archives only" in out
    assert not (library / "Copper Creek" / "Season 1").exists()


def test_all_seasons_execute_moves_and_a_second_run_moves_nothing(run, library, capsys):
    assert run(make_seasons.main_all, library, "--execute", "-y") == 3  # the archive folder still needs you
    assert (library / "Copper Creek" / "Season 1" / "Copper.Creek.S01E01.mkv").is_file()
    assert "[MOVED] Copper Creek" in capsys.readouterr().out
    run(make_seasons.main_all, library)
    assert "WOULD MOVE" not in capsys.readouterr().out


def test_one_show(run, library, capsys):
    assert run(make_seasons.main_one, library / "Copper Creek", "--verbose") == 0
    out = capsys.readouterr().out
    assert "[WOULD MOVE] Copper Creek: 1 file into Season 1" in out
    assert "Copper.Creek.S01.GRP/Copper.Creek.S01E01.mkv -> Season 1/Copper.Creek.S01E01.mkv" in out


def test_the_report_has_the_moves(run, library, tmp_path_factory):
    report = tmp_path_factory.mktemp("r") / "r.json"
    run(make_seasons.main_all, library, "--report", report)
    data = json.loads(report.read_text())
    assert data["tool"] == "plex_make_all_seasons"
    show = next(f for f in data["folders"] if f["folder"] == "Copper Creek")
    # Relative to the report's path (the library), so path + move["from"] is the real file.
    assert show["moves"] == [{"from": "Copper Creek/Copper.Creek.S01.GRP/Copper.Creek.S01E01.mkv", "to": "Copper Creek/Season 1/Copper.Creek.S01E01.mkv"}]


def test_the_season_tools_share_the_base_flags():
    expected = base_flags(correct_dirs.build_parser())
    assert base_flags(make_seasons.build_parser(make_seasons.PROG_ONE)) == expected
    assert base_flags(make_seasons.build_parser(make_seasons.PROG_ALL)) == expected
