import json

import pytest

from plex_library_tools.cli import correct_dirs, make_movie_extras, runner
from tests.test_cli_correct_dirs import base_flags


@pytest.fixture
def run(monkeypatch, tmp_path_factory):
    monkeypatch.setenv("HOME", str(tmp_path_factory.mktemp("home")))
    monkeypatch.setattr(make_movie_extras.shutil, "which", lambda name: None)  # no ffprobe: sizes decide

    def call(*argv, tty=False):
        monkeypatch.setattr(runner.sys.stdin, "isatty", lambda: tty, raising=False)
        return make_movie_extras.main([str(a) for a in argv])

    return call


@pytest.fixture
def movies(tmp_path):
    for rel, size in {"Movie (2020)/Movie (2020).mkv": 10_000, "Movie (2020)/Extras/Trailer.mkv": 100,
                      "Movie (2020)/Extras/Making Of.mkv": 100, "Plain (2019)/Plain (2019).mkv": 10_000,
                      "Long (2018)/Long (2018).mkv": 10_000, "Long (2018)/Bonus/Trailer Cut.mkv": 9_000}.items():
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_bytes(b"x" * size)
    return tmp_path


def test_a_dry_run_lists_each_movie_and_changes_nothing(run, movies, capsys):
    assert run(movies, "--verbose") == 3  # Long needs you
    out = capsys.readouterr().out
    assert "[WOULD MOVE] Movie (2020): 2 extras -> Behind The Scenes, Trailers" in out
    assert "    Movie (2020)/Extras/Trailer.mkv -> Movie (2020)/Trailers/Trailer.mkv" in out
    assert "[NEEDS YOU] Long (2018): Bonus/Trailer Cut.mkv is 90% as long as the movie" in out
    assert "[OK] Plain (2019): no extras" in out
    assert "3 movies: 1 would move, 1 ok, 1 needs you" in out
    assert (movies / "Movie (2020)/Extras/Trailer.mkv").is_file()


def test_execute_moves_and_a_second_run_has_nothing_to_do(run, movies, capsys):
    assert run(movies, "--execute", "-y") == 3
    assert (movies / "Movie (2020)/Trailers/Trailer.mkv").is_file()
    assert (movies / "Movie (2020)/Behind The Scenes/Making Of.mkv").is_file()
    assert not (movies / "Movie (2020)/Extras").exists()
    capsys.readouterr()
    run(movies)
    assert "WOULD MOVE" not in capsys.readouterr().out


def test_the_report_has_the_moves(run, movies, tmp_path_factory):
    report = tmp_path_factory.mktemp("r") / "r.json"
    run(movies, "--report", report)
    data = json.loads(report.read_text())
    movie = next(f for f in data["folders"] if f["folder"] == "Movie (2020)")
    assert {"from": "Movie (2020)/Extras/Trailer.mkv", "to": "Movie (2020)/Trailers/Trailer.mkv"} in movie["moves"]


def test_without_ffprobe_a_warning_says_sizes_decide(run, movies, capsys):
    run(movies)
    assert "ffprobe is not installed" in capsys.readouterr().err


def test_a_bad_path_is_a_usage_error(run, tmp_path):
    assert run(tmp_path / "missing") == 2


def test_make_movie_extras_shares_the_base_flags():
    assert base_flags(make_movie_extras.build_parser()) == base_flags(correct_dirs.build_parser())


def test_with_ffprobe_the_video_length_decides(run, movies, monkeypatch, capsys):
    from plex_library_tools.evidence.media import MediaFile

    monkeypatch.setattr(make_movie_extras.shutil, "which", lambda name: "/usr/bin/ffprobe")
    lengths = {"Long (2018).mkv": 7200.0, "Movie (2020).mkv": 7200.0, "Plain (2019).mkv": 7200.0, "Trailer Cut.mkv": 150.0}
    monkeypatch.setattr(make_movie_extras, "probe_file", lambda p: MediaFile(
        height=1080, duration=lengths.get(p.name, 120.0), codec="h264", hdr=False, audio=(), subtitles=(), size=1))
    assert run(movies) == 0  # by length the 9000-byte "Trailer Cut" is a 150 s trailer
    captured = capsys.readouterr()
    assert "[WOULD MOVE] Long (2018): 1 extra -> Trailers" in captured.out and "ffprobe" not in captured.err


def test_one_movie_folder_can_be_given(run, movies, capsys):
    run(movies / "Movie (2020)", "--verbose")
    assert "    Movie (2020)/Extras/Trailer.mkv -> Movie (2020)/Trailers/Trailer.mkv" in capsys.readouterr().out


def test_an_unreadable_library_is_an_error_not_a_traceback(run, movies, monkeypatch, capsys):
    def refuse(path):
        raise PermissionError(13, "Permission denied", str(path))

    monkeypatch.setattr(make_movie_extras, "movie_targets", refuse)
    assert run(movies) == 1
    assert "Permission denied" in capsys.readouterr().err
