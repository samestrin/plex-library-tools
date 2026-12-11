import json

import pytest

from plex_library_tools.cli import anime, correct_dirs, runner, tv


@pytest.fixture
def cli(monkeypatch, tmp_path_factory):
    monkeypatch.setenv("HOME", str(tmp_path_factory.mktemp("home")))  # the run lock lives outside the library

    def run(*argv, tty=False):
        monkeypatch.setattr(runner.sys.stdin, "isatty", lambda: tty, raising=False)
        return correct_dirs.main([str(a) for a in argv])

    return run


@pytest.fixture
def downloads(tmp_path):
    (tmp_path / "Movie.Name.2020.1080p.BluRay.x264-GRP").mkdir()
    (tmp_path / "Other.Film.2019.720p.WEB.mkv").touch()
    (tmp_path / "Saltmere (2021)").mkdir()
    (tmp_path / "readme.txt").touch()
    return tmp_path


def test_a_dry_run_shows_each_change_and_changes_nothing(cli, downloads, capsys):
    before = sorted(p.name for p in downloads.iterdir())
    assert cli(downloads) == 0
    out = capsys.readouterr().out
    assert "[WOULD RENAME] Movie.Name.2020.1080p.BluRay.x264-GRP -> Movie Name (2020) [1080p]" in out
    assert "[WOULD MOVE] Other.Film.2019.720p.WEB.mkv -> Other Film (2019) [720p]/Other.Film.2019.720p.WEB.mkv" in out
    assert "[OK] Saltmere (2021)" in out and "readme.txt" not in out
    assert "4 items: 1 would rename, 1 would move, 1 ok" not in out and "3 items: 1 would rename, 1 would move, 1 ok" in out
    assert "dry run" in out
    assert sorted(p.name for p in downloads.iterdir()) == before


def test_execute_renames_and_moves_and_a_second_run_is_all_ok(cli, downloads, capsys):
    assert cli(downloads, "--execute", "-y") == 0
    assert (downloads / "Movie Name (2020) [1080p]").is_dir()
    assert (downloads / "Other Film (2019) [720p]" / "Other.Film.2019.720p.WEB.mkv").is_file()
    out = capsys.readouterr().out
    assert "[RENAMED]" in out and "[MOVED]" in out
    assert cli(downloads) == 0
    out = capsys.readouterr().out
    assert "WOULD" not in out and "3 items: 3 ok" in out


def test_a_clash_needs_you_and_exits_3(cli, tmp_path, capsys):
    (tmp_path / "Movie.Name.2020.1080p").mkdir()
    (tmp_path / "Movie Name (2020) [1080p]").mkdir()
    assert cli(tmp_path, "--execute", "-y") == 3
    assert "[NEEDS YOU] Movie.Name.2020.1080p" in capsys.readouterr().out
    assert (tmp_path / "Movie.Name.2020.1080p").is_dir()


def test_execute_without_a_terminal_needs_yes(cli, downloads, capsys):
    assert cli(downloads, "--execute") == 2
    assert "-y" in capsys.readouterr().err


def test_the_report_lists_each_item(cli, downloads, tmp_path_factory):
    report = tmp_path_factory.mktemp("r") / "r.json"
    cli(downloads, "--report", report)
    data = json.loads(report.read_text())
    assert data["tool"] == "plex_correct_dirs" and data["dry_run"] is True
    moved = next(f for f in data["folders"] if f["status"] == "move")
    assert moved["moves"] == [{"from": "Other.Film.2019.720p.WEB.mkv", "to": "Other Film (2019) [720p]/Other.Film.2019.720p.WEB.mkv"}]


def base_flags(parser):
    """The flags every tool has, with their names, defaults and help (the version text names the tool)."""
    names = {"execute", "yes", "report", "no_color", "verbose", "debug"}
    return {a.dest: (tuple(a.option_strings), a.default, a.help) for a in parser._actions if a.dest in names}


def test_every_tool_shares_the_base_flags():
    expected = base_flags(correct_dirs.build_parser())
    assert len(expected) == 6
    assert base_flags(tv.common.build_parser(tv.PROG, tv.DESCRIPTION)) == expected
    assert base_flags(anime.build_parser()) == expected
    for parser in (correct_dirs.build_parser(), anime.build_parser()):
        assert any(a.dest == "version" for a in parser._actions)


def test_two_entries_with_the_same_new_name_need_you(cli, tmp_path, capsys):
    (tmp_path / "Movie.2020.1080p.mkv").touch()
    (tmp_path / "Movie.2020.1080p.mp4").touch()
    assert cli(tmp_path) == 3
    out = capsys.readouterr().out
    assert "[WOULD MOVE] Movie.2020.1080p.mkv" in out
    assert "[NEEDS YOU] Movie.2020.1080p.mp4: Movie (2020) [1080p] is also the new name of Movie.2020.1080p.mkv" in out


def test_declining_the_question_changes_nothing(cli, downloads, monkeypatch, capsys):
    monkeypatch.setattr("builtins.input", lambda prompt: "n")
    assert cli(downloads, "--execute", tty=True) == 3
    assert "not confirmed" in capsys.readouterr().out
    assert (downloads / "Movie.Name.2020.1080p.BluRay.x264-GRP").is_dir()


def test_an_unreadable_folder_is_an_error_not_a_crash(cli, tmp_path, monkeypatch, capsys):
    from pathlib import Path

    real = Path.iterdir

    def refuse(self):
        if self == tmp_path:
            raise PermissionError(13, "Permission denied")
        return real(self)

    monkeypatch.setattr(Path, "iterdir", refuse)
    assert cli(tmp_path) == 1
    assert "cannot read" in capsys.readouterr().err


def test_no_resolution_leaves_it_out(cli, downloads, capsys):
    assert cli(downloads, "--no-resolution") == 0
    out = capsys.readouterr().out
    assert "-> Movie Name (2020)\n" in out
    assert "-> Other Film (2019)/Other.Film.2019.720p.WEB.mkv" in out


def test_the_resolution_setting_is_read_and_the_flag_wins(cli, downloads, capsys, monkeypatch):
    monkeypatch.setenv("PLT_DIRS_RESOLUTION", "no")
    assert cli(downloads) == 0
    assert "-> Movie Name (2020)\n" in capsys.readouterr().out
    assert cli(downloads, "--resolution") == 0
    assert "-> Movie Name (2020) [1080p]" in capsys.readouterr().out


def test_a_bad_resolution_setting_is_a_usage_error(cli, downloads, capsys, monkeypatch):
    monkeypatch.setenv("PLT_DIRS_RESOLUTION", "maybe")
    assert cli(downloads) == 2
    captured = capsys.readouterr()
    assert "PLT_DIRS_RESOLUTION" in captured.err + captured.out
