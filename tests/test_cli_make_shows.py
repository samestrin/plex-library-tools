import json

import pytest

from plex_library_tools.cli import correct_dirs, make_shows, runner
from tests.test_cli_correct_dirs import base_flags


@pytest.fixture
def run(monkeypatch, tmp_path_factory):
    monkeypatch.setenv("HOME", str(tmp_path_factory.mktemp("home")))

    def call(*argv, tty=False):
        monkeypatch.setattr(runner.sys.stdin, "isatty", lambda: tty, raising=False)
        return make_shows.main([str(a) for a in argv])

    return call


@pytest.fixture
def downloads(tmp_path):
    (tmp_path / "Ashfall (2014)").mkdir()
    (tmp_path / "Ashfall.S05E06.mkv").touch()
    (tmp_path / "Ashfall.S05E07.mkv").touch()
    (tmp_path / "Flipping.Roommates.S01").mkdir()
    (tmp_path / "Captain Meridian (1963)").mkdir()
    (tmp_path / "Captain Meridian (2005)").mkdir()
    (tmp_path / "Captain.Meridian.S01E01.mkv").touch()
    return tmp_path


def test_a_dry_run_shows_each_show_and_changes_nothing(run, downloads, capsys):
    before = sorted(p.name for p in downloads.iterdir())
    assert run(downloads) == 3  # Captain Meridian needs you
    out = capsys.readouterr().out
    assert "[WOULD MOVE] Ashfall -> Ashfall (2014)" in out
    assert "[WOULD MOVE] Flipping Roommates -> Flipping Roommates/Flipping.Roommates.S01" in out
    assert "[NEEDS YOU] Captain Meridian: " in out
    assert "3 shows: 2 would move, 1 needs you" in out and "dry run" in out
    assert sorted(p.name for p in downloads.iterdir()) == before


def test_verbose_lists_each_move(run, downloads, capsys):
    run(downloads, "--verbose")
    assert "    Ashfall.S05E06.mkv -> Ashfall (2014)/Ashfall.S05E06.mkv" in capsys.readouterr().out


def test_execute_moves_and_a_second_run_moves_nothing(run, downloads, capsys):
    assert run(downloads, "--execute", "-y") == 3
    assert (downloads / "Ashfall (2014)" / "Ashfall.S05E07.mkv").is_file()
    assert (downloads / "Flipping Roommates" / "Flipping.Roommates.S01").is_dir()
    assert (downloads / "Captain.Meridian.S01E01.mkv").is_file()  # it needs you, so it stays
    assert "[MOVED] Ashfall" in capsys.readouterr().out
    run(downloads)
    assert "WOULD MOVE" not in capsys.readouterr().out


def test_the_report_has_the_moves_relative_to_the_library(run, downloads, tmp_path_factory):
    report = tmp_path_factory.mktemp("r") / "r.json"
    run(downloads, "--report", report)
    data = json.loads(report.read_text())
    assert data["tool"] == "plex_make_shows"
    ashfall = next(f for f in data["folders"] if f["folder"] == "Ashfall")
    assert {"from": "Ashfall.S05E06.mkv", "to": "Ashfall (2014)/Ashfall.S05E06.mkv"} in ashfall["moves"]


def test_execute_without_a_terminal_needs_yes(run, downloads):
    assert run(downloads, "--execute") == 2


def test_a_path_that_is_not_a_folder_is_a_usage_error(run, tmp_path):
    assert run(tmp_path / "missing") == 2


def test_make_shows_shares_the_base_flags():
    assert base_flags(make_shows.build_parser()) == base_flags(correct_dirs.build_parser())
