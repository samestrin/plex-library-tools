import json
import os

import pytest

from plex_library_tools.cli import correct_dirs, reduce_duplicates, runner
from plex_library_tools.evidence.media import MediaFile
from tests.test_cli_correct_dirs import base_flags

INFO = {
    "Show.S01E01.720p.mkv": MediaFile(height=720, duration=1400.0, codec="h264", hdr=False, audio=("en",), subtitles=(), size=1),
    "Show.S01E01.1080p.mkv": MediaFile(height=1080, duration=1400.0, codec="h264", hdr=False, audio=("ja",), subtitles=("en",), size=1),
    "Show.S01E02.a.mkv": MediaFile(height=1080, duration=1400.0, codec="h264", hdr=False, audio=("en",), subtitles=(), size=1),
    "Show.S01E02.b.mkv": MediaFile(height=1080, duration=1400.0, codec="h264", hdr=False, audio=("en",), subtitles=(), size=1),
    "Show.S01E04.Censored.mkv": MediaFile(height=1080, duration=1400.0, codec="h264", hdr=False, audio=("en",), subtitles=(), size=1),
    "Show.S01E04.Uncensored.mkv": MediaFile(height=1080, duration=1400.0, codec="h264", hdr=False, audio=("en",), subtitles=(), size=1),
}


@pytest.fixture
def run(monkeypatch, tmp_path_factory):
    home = tmp_path_factory.mktemp("home")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.chdir(home)  # no ./.env from the repo
    for name in [n for n in os.environ if n.startswith("PLT_")]:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("PLT_OUTPUT", "human")
    monkeypatch.setattr(reduce_duplicates, "probe_file", lambda path: INFO.get(path.name))
    monkeypatch.setattr(reduce_duplicates.shutil, "which", lambda name: "/usr/bin/ffprobe")

    def call(*argv, tty=False):
        monkeypatch.setattr(runner.sys.stdin, "isatty", lambda: tty, raising=False)
        return reduce_duplicates.main([str(a) for a in argv])

    return call


@pytest.fixture
def library(tmp_path):
    for rel in ("Copper Creek/Show.S01E01.720p.mkv", "Copper Creek/Show.S01E01.1080p.mkv", "Tied/Show.S01E02.a.mkv", "Tied/Show.S01E02.b.mkv", "Clean/Show.S01E03.mkv"):
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).touch()
    return tmp_path


def test_a_dry_run_shows_each_show_and_changes_nothing(run, library, capsys):
    assert run(library, "--verbose") == 0
    out = capsys.readouterr().out
    assert "[WOULD MOVE] Copper Creek: 1 duplicate -> .plex_trash" in out
    assert "    Copper Creek/Show.S01E01.1080p.mkv -> .plex_trash/Copper Creek/Show.S01E01.1080p.mkv" in out
    assert "    left Copper Creek/Show.S01E01.720p.mkv: kept S01E01 720p dub; trash 1080p original+subs" in out
    assert "[WOULD MOVE] Tied: 1 duplicate -> .plex_trash" in out
    assert "the copies are equal, the first stays" in out
    assert "[OK] Clean: no duplicates" in out
    assert "3 folders: 2 would move, 1 ok" in out
    assert not (library / ".plex_trash").exists()


def test_execute_moves_the_losers_and_a_second_run_moves_nothing(run, library, capsys):
    assert run(library, "--execute", "-y") == 0
    assert (library / ".plex_trash" / "Copper Creek" / "Show.S01E01.1080p.mkv").is_file()
    assert (library / "Copper Creek" / "Show.S01E01.720p.mkv").is_file()
    run(library)
    assert "WOULD MOVE" not in capsys.readouterr().out


@pytest.mark.parametrize("argv", [["--rank-by", "resolution"], ["--library", "anime"], ["--prefer", "original+subs,dub"]])
def test_the_flags_change_the_choice(run, library, capsys, argv):
    run(library, "--verbose", *argv)
    assert "    Copper Creek/Show.S01E01.720p.mkv -> .plex_trash/Copper Creek/Show.S01E01.720p.mkv" in capsys.readouterr().out


def test_the_config_file_sets_the_order(run, library, capsys, monkeypatch):
    config = reduce_duplicates.Path.home() / ".config" / "plex-library-tools"
    config.mkdir(parents=True)
    (config / ".env").write_text("PLT_REDUCE_TV=original+subs,dub\n")
    run(library, "--verbose")
    assert "Copper Creek/Show.S01E01.720p.mkv -> .plex_trash" in capsys.readouterr().out


def test_a_trash_folder_can_be_given(run, library, tmp_path_factory):
    trash = tmp_path_factory.mktemp("trash")
    assert run(library, "--trash", trash, "--execute", "-y") == 0
    assert (trash / "Copper Creek" / "Show.S01E01.1080p.mkv").is_file()


@pytest.mark.parametrize("argv", [["--prefer", "best"], ["--rank-by", "size"], ["--language", "english"]])
def test_bad_values_are_usage_errors(run, library, argv, capsys):
    assert run(library, *argv) == 2
    assert argv[1] in capsys.readouterr().err


def test_a_bad_library_is_a_usage_error(run, library):
    with pytest.raises(SystemExit) as err:
        run(library, "--library", "music")
    assert err.value.code == 2


def test_a_bad_value_in_the_config_file_is_a_usage_error(run, library, capsys):
    config = reduce_duplicates.Path.home() / ".config" / "plex-library-tools"
    config.mkdir(parents=True)
    (config / ".env").write_text("PLT_REDUCE_RANK_BY=size\n")
    assert run(library) == 2
    assert "PLT_REDUCE_RANK_BY" in capsys.readouterr().err


def test_without_ffprobe_every_duplicate_needs_you(run, library, monkeypatch, capsys):
    monkeypatch.setattr(reduce_duplicates.shutil, "which", lambda name: None)
    assert run(library, "--execute", "-y") == 3
    captured = capsys.readouterr()
    assert "ffprobe is not installed" in captured.err
    assert "[NEEDS YOU] Copper Creek: S01E01: ffprobe is not installed" in captured.out
    assert not (library / ".plex_trash").exists()


def test_movies(run, tmp_path, capsys):
    for rel in ("2020/Movie (2020)/Show.S01E01.720p.mkv", "2020/Movie (2020)/Show.S01E01.1080p.mkv"):
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).touch()
    run(tmp_path, "--library", "movies", "--verbose")
    assert "2020/Movie (2020)/Show.S01E01.1080p.mkv -> .plex_trash/2020/Movie (2020)/Show.S01E01.1080p.mkv" in capsys.readouterr().out


def test_the_report_has_the_moves(run, library, tmp_path_factory):
    report = tmp_path_factory.mktemp("r") / "r.json"
    run(library, "--report", report)
    data = json.loads(report.read_text())
    assert data["tool"] == "plex_reduce_duplicates"
    show = next(f for f in data["folders"] if f["folder"] == "Copper Creek")
    assert show["moves"] == [{"from": "Copper Creek/Show.S01E01.1080p.mkv", "to": ".plex_trash/Copper Creek/Show.S01E01.1080p.mkv"}]


def test_execute_without_a_terminal_needs_yes(run, library):
    assert run(library, "--execute") == 2


def test_reduce_duplicates_shares_the_base_flags():
    assert base_flags(reduce_duplicates.build_parser()) == base_flags(correct_dirs.build_parser())


def test_a_visible_trash_folder_in_the_library_is_not_a_show(run, library, capsys):
    trash = library / "trash"
    assert run(library, "--trash", trash, "--execute", "-y") == 0
    capsys.readouterr()
    (trash / "Copper Creek" / "Show.S01E01.720p.mkv").touch()  # a second copy in the trash must not be compared
    run(library, "--trash", trash)
    out = capsys.readouterr().out
    assert "trash" not in out.replace("-> trash", "") and "3 folders" in out



def make(root, *rels):
    for rel in rels:
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).touch()
    return root


def test_only_limits_the_run_to_matching_folders(run, library, capsys):
    assert run(library, "--only", "COPPER") == 0
    out = capsys.readouterr().out
    assert "Copper Creek" in out and "Tied" not in out and "Clean" not in out


def test_only_ignores_accents_and_case(run, tmp_path, capsys):
    make(tmp_path, "Café Qwzx/Show.S01E01.720p.mkv", "Café Qwzx/Show.S01E01.1080p.mkv", "Other/Show.S01E01.720p.mkv")
    run(tmp_path, "--only", "cafe qwzx")
    out = capsys.readouterr().out
    assert "Café Qwzx" in out and "Other" not in out


def test_the_censor_order_comes_from_the_flag(run, tmp_path, capsys):
    make(tmp_path, "Unc/Show.S01E04.Censored.mkv", "Unc/Show.S01E04.Uncensored.mkv")
    assert run(tmp_path, "--verbose") == 0  # off by default: the copies are equal, and the shortest name stays
    assert "Unc/Show.S01E04.Uncensored.mkv -> .plex_trash" in capsys.readouterr().out
    assert run(tmp_path, "--censor", "uncensored,untagged,censored", "--verbose") == 0
    assert "Unc/Show.S01E04.Censored.mkv -> .plex_trash/Unc/Show.S01E04.Censored.mkv" in capsys.readouterr().out


def test_a_per_library_key_in_the_config_file_beats_the_global_one(run, tmp_path, capsys):
    make(tmp_path, "Unc/Show.S01E04.Censored.mkv", "Unc/Show.S01E04.Uncensored.mkv")
    config = reduce_duplicates.Path.home() / ".config" / "plex-library-tools"
    config.mkdir(parents=True)
    (config / ".env").write_text("PLT_REDUCE_CENSOR=censored,untagged,uncensored\nPLT_REDUCE_TV_CENSOR=uncensored,untagged,censored\n")
    run(tmp_path, "--verbose")
    assert "Unc/Show.S01E04.Censored.mkv -> .plex_trash" in capsys.readouterr().out


@pytest.mark.parametrize("argv", [["--censor", "nice"], ["--sources", "dvd"], ["--min-length", "2"], ["--workers", "0"],
                                  ["--rank-by", "size,language"]])
def test_bad_new_values_are_usage_errors(run, library, argv, capsys):
    assert run(library, *argv) == 2
    assert argv[0] in capsys.readouterr().err


def test_probes_are_cached_unless_no_cache(run, library, monkeypatch):
    calls = []
    monkeypatch.setattr(reduce_duplicates, "probe_file", lambda path: calls.append(path) or INFO.get(path.name))
    run(library)
    first = len(calls)
    assert first == 4  # two copies each in Copper Creek and Tied; Clean has no duplicates
    run(library)
    assert len(calls) == first
    run(library, "--no-cache")
    assert len(calls) == 2 * first
    assert (reduce_duplicates.Path.home() / ".cache" / "plex-library-tools" / "cache.db").is_file()


def test_workers_do_not_change_the_result(run, library, capsys, monkeypatch):
    run(library, "--workers", "1", "--no-cache", "--verbose")
    one = capsys.readouterr().out
    run(library, "--workers", "4", "--no-cache", "--verbose")
    assert capsys.readouterr().out == one
    monkeypatch.setenv("PLT_WORKERS", "3")
    run(library, "--no-cache", "--verbose")
    assert capsys.readouterr().out == one


def test_an_empty_only_is_a_usage_error(run, library, capsys):
    assert run(library, "--only", "") == 2
    assert "--only" in capsys.readouterr().err


def test_review_asks_which_copy_stays_when_the_rules_cannot_tell(run, tmp_path, monkeypatch, capsys):
    make(tmp_path, "Lang/Show.S01E05.ja.mkv", "Lang/Show.S01E05.xx.mkv")
    INFO["Show.S01E05.ja.mkv"] = MediaFile(height=1080, duration=1400.0, codec="h264", hdr=False, audio=("ja",), subtitles=(), size=1)
    INFO["Show.S01E05.xx.mkv"] = MediaFile(height=1080, duration=1400.0, codec="h264", hdr=False, audio=(None,), subtitles=(), size=1)
    try:
        assert run(tmp_path) == 3
        assert "the audio language of Lang/Show.S01E05.xx.mkv is not known" in capsys.readouterr().out
        monkeypatch.setattr("builtins.input", lambda prompt: "2")
        assert run(tmp_path, "--execute", "-y", "--review", tty=True) == 0
        out = capsys.readouterr().out
        assert "    1) keep Show.S01E05.ja.mkv (" in out and "    2) keep Show.S01E05.xx.mkv (" in out
        assert (tmp_path / ".plex_trash" / "Lang" / "Show.S01E05.ja.mkv").is_file()
        assert (tmp_path / "Lang" / "Show.S01E05.xx.mkv").is_file()
    finally:
        del INFO["Show.S01E05.ja.mkv"], INFO["Show.S01E05.xx.mkv"]


def test_an_untagged_language_counts_as_the_original_when_no_copy_has_another(run, tmp_path, capsys):
    make(tmp_path, "Plain/Show.S01E06.720p.mkv", "Plain/Show.S01E06.1080p.mkv")
    INFO["Show.S01E06.720p.mkv"] = MediaFile(height=720, duration=1400.0, codec="h264", hdr=False, audio=(None,), subtitles=(), size=1)
    INFO["Show.S01E06.1080p.mkv"] = MediaFile(height=1080, duration=1400.0, codec="h264", hdr=False, audio=(None,), subtitles=(), size=1)
    try:
        assert run(tmp_path, "--verbose") == 0
        assert "Plain/Show.S01E06.720p.mkv -> .plex_trash/Plain/Show.S01E06.720p.mkv" in capsys.readouterr().out
    finally:
        del INFO["Show.S01E06.720p.mkv"], INFO["Show.S01E06.1080p.mkv"]
