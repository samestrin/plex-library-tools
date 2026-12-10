import json

import pytest

from plex_library_tools.cli import correct_dirs, make_movie_years, runner
from tests.test_cli_correct_dirs import base_flags


@pytest.fixture
def run(monkeypatch, tmp_path_factory):
    monkeypatch.setenv("HOME", str(tmp_path_factory.mktemp("home")))

    def call(*argv, tty=False):
        monkeypatch.setattr(runner.sys.stdin, "isatty", lambda: tty, raising=False)
        return make_movie_years.main([str(a) for a in argv])

    return call


@pytest.fixture
def movies(tmp_path):
    for name in ("Saltmere (2021)", "Lowtide (2016)", "Some Movie", "2016/Lowtide (2016)"):
        (tmp_path / name).mkdir(parents=True)
    return tmp_path


def test_a_dry_run_shows_each_movie_and_changes_nothing(run, movies, capsys):
    before = sorted(p.name for p in movies.iterdir())
    assert run(movies) == 3  # Lowtide is already in 2016/
    out = capsys.readouterr().out
    assert "[WOULD MOVE] Saltmere (2021) -> 2021/Saltmere (2021)" in out
    assert "[NEEDS YOU] Lowtide (2016): 2016/Lowtide (2016) already exists" in out
    assert "[OK] Some Movie: no year in the name; it stays" in out
    assert "3 movies: 1 would move, 1 ok, 1 needs you" in out and "dry run" in out
    assert sorted(p.name for p in movies.iterdir()) == before


def test_execute_moves_and_a_second_run_moves_nothing(run, movies, capsys):
    assert run(movies, "--execute", "-y") == 3
    assert (movies / "2021" / "Saltmere (2021)").is_dir() and (movies / "Lowtide (2016)").is_dir()
    assert "[MOVED] Saltmere (2021) -> 2021/Saltmere (2021)" in capsys.readouterr().out
    run(movies)
    assert "WOULD MOVE" not in capsys.readouterr().out


def test_the_report_has_the_moves(run, movies, tmp_path_factory):
    report = tmp_path_factory.mktemp("r") / "r.json"
    run(movies, "--report", report)
    data = json.loads(report.read_text())
    assert data["tool"] == "plex_make_movie_years"
    saltmere = next(f for f in data["folders"] if f["folder"] == "Saltmere (2021)")
    assert saltmere["moves"] == [{"from": "Saltmere (2021)", "to": "2021/Saltmere (2021)"}]


def test_execute_without_a_terminal_needs_yes(run, movies):
    assert run(movies, "--execute") == 2


def test_a_path_that_is_not_a_folder_is_a_usage_error(run, tmp_path):
    assert run(tmp_path / "missing") == 2


def test_make_movie_years_shares_the_base_flags():
    assert base_flags(make_movie_years.build_parser()) == base_flags(correct_dirs.build_parser())
