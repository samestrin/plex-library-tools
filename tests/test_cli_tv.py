import json
import os
from pathlib import Path

import pytest

from plex_library_tools.cli import runner, tv
from tests.shows import sources


@pytest.fixture
def cli(monkeypatch, tmp_path_factory):
    monkeypatch.setattr(tv, "make_sources", lambda args, cache: sources())
    monkeypatch.setenv("HOME", str(tmp_path_factory.mktemp("home")))  # cache and lock outside the library

    def run(*argv, tty=False):
        monkeypatch.setattr(runner.sys.stdin, "isatty", lambda: tty, raising=False)
        return tv.main([str(a) for a in argv])

    return run


@pytest.fixture
def library(make_show, tmp_path):
    make_show("Starhold Keldar", ["Season 4/Starhold Keldar - S04E01.mkv"])
    make_show("Captain Meridian", ["Season 13/Captain Meridian - S13E01.mkv"])
    make_show("1931 (2022)", ["Season 1/1931 - S01E01.mkv"])
    return tmp_path


def test_dry_run_changes_nothing_and_exits_3_when_some_need_you(cli, library, capsys):
    code = cli(library)
    out = capsys.readouterr().out
    assert code == 3
    assert "[WOULD RENAME] Starhold Keldar -> Starhold Keldar (2004)" in out
    assert "[NEEDS YOU] Captain Meridian" in out
    assert "[OK] 1931 (2022)" in out
    assert (library / "Starhold Keldar").exists()
    assert "dry run" in out.lower()


def test_execute_with_yes_renames(cli, library, capsys):
    assert cli(library, "--execute", "-y") == 3
    assert (library / "Starhold Keldar (2004)").exists()
    assert "[RENAMED] Starhold Keldar -> Starhold Keldar (2004)" in capsys.readouterr().out


def test_execute_without_yes_needs_a_terminal(cli, library, capsys):
    assert cli(library, "--execute") == 2
    assert "-y" in capsys.readouterr().err
    assert (library / "Starhold Keldar").exists()


def test_execute_asks_and_a_no_keeps_everything(cli, library, monkeypatch, capsys):
    monkeypatch.setattr("builtins.input", lambda prompt: "n")
    cli(library, "--execute", tty=True)
    assert (library / "Starhold Keldar").exists()


def test_a_single_show_folder_is_handled_alone(cli, make_show, capsys):
    show = make_show("Copper Creek", ["Season 5/Copper Creek - S05E16.mkv"])
    assert cli(show) == 0
    assert "[WOULD RENAME] Copper Creek -> Copper Creek (2008)" in capsys.readouterr().out


def test_report_lists_removed_candidates(cli, library, tmp_path):
    # Acceptance criterion 5.
    report = tmp_path / "report.json"
    cli(library, "--report", report)
    data = json.loads(report.read_text())
    shv = next(d for d in data["folders"] if d["folder"] == "Starhold Keldar")
    assert shv["status"] == "rename" and shv["proposed"] == "Starhold Keldar (2004)"
    assert any("4 seasons on disk" in r["reason"] for r in shv["removed"])
    assert data["dry_run"] is True and data["tool"] == "plex_correct_tv_dirs"


def test_original_title_and_recheck_years_flags(cli, make_show, capsys):
    tokaren = make_show("Tokaren", ["Tokaren.2024.S01E01.mkv"])
    cli(tokaren)
    assert "-> Tōkaren (2024)" in capsys.readouterr().out  # the database title by default
    cli(tokaren, "--original-title")
    assert "-> Tokaren (2024)" in capsys.readouterr().out
    wrong = make_show("Starhold Keldar (1978)", ["Season 4/S04E01.mkv"])
    cli(wrong, "--recheck-years")
    assert "-> Starhold Keldar (2004)" in capsys.readouterr().out


def test_missing_keys_is_an_error(monkeypatch, make_show, tmp_path, capsys):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    for name in ("TVDB_API_KEY", "TMDB_READ_ACCESS_TOKEN"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.chdir(tmp_path)
    assert tv.main([str(make_show("Show", ["S01E01.mkv"]))]) == 1
    assert "TVDB_API_KEY" in capsys.readouterr().err


def test_missing_path_is_a_usage_error(cli, tmp_path, capsys):
    assert cli(tmp_path / "nope") == 2


def test_help_never_shows_a_secret(monkeypatch, capsys):
    # Acceptance criterion 6 (also run on the built .pyz in test_zipapp).
    monkeypatch.setenv("TVDB_API_KEY", "SECRET-TVDB-123")
    monkeypatch.setenv("TMDB_READ_ACCESS_TOKEN", "SECRET-TMDB-456")
    with pytest.raises(SystemExit) as done:
        tv.main(["--help"])
    out = capsys.readouterr().out
    assert done.value.code == 0
    assert "SECRET" not in out and "--tvdb-key" in out and "--recheck-years" in out


def test_version(capsys):
    with pytest.raises(SystemExit):
        tv.main(["--version"])
    assert capsys.readouterr().out == f"{tv.common.__version__}\n"  # the bare version (AXI)


def test_target_exists_is_an_error_not_a_crash(cli, library, capsys):
    (library / "Starhold Keldar (2004)").mkdir()
    assert cli(library, "--execute", "-y") == 1
    assert "[ERROR] Starhold Keldar" in capsys.readouterr().out


def test_real_sources_are_built_from_keys(monkeypatch, tmp_path):
    from plex_library_tools.net.cache import Cache
    from plex_library_tools.sources.tmdb import TMDB
    from plex_library_tools.sources.tvdb import TVDB

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("TVDB_API_KEY", "k-1234")
    monkeypatch.setenv("TMDB_READ_ACCESS_TOKEN", "t-1234")
    args = tv.common.build_parser("x", "y").parse_args([])
    found = tv.make_sources(args, Cache(None))
    assert [type(s) for s in found] == [TVDB, TMDB] and [s.name for s in found] == ["tvdb", "tmdb"]


def test_clear_cache_and_verbose(cli, library, capsys):
    cli(library, "--clear-cache", "--verbose")
    out = capsys.readouterr().out
    assert "ruled out Starhold Keldar (1978): 4 seasons on disk" in out
    assert "candidate Starhold Keldar (2004)" in out


def test_a_second_run_waits_for_none(cli, library, monkeypatch, capsys):
    from plex_library_tools.rename import RunLock

    with RunLock(tv.common.cache_dir() / "run.lock"):
        assert cli(library) == 1
    assert "another run" in capsys.readouterr().err


def test_a_folder_that_fails_is_an_error_and_the_run_goes_on(cli, library, monkeypatch, capsys):
    real = runner.resolve

    def flaky(folder, sources, options, **kwargs):
        if folder.name == "Captain Meridian":
            raise RuntimeError("disk read failed")
        return real(folder, sources, options, **kwargs)

    monkeypatch.setattr(runner, "resolve", flaky)
    assert cli(library) == 1
    out = capsys.readouterr().out
    assert "[ERROR] Captain Meridian: disk read failed" in out and "[WOULD RENAME] Starhold Keldar" in out


def test_labels_are_colored_only_on_a_terminal(cli, library, monkeypatch, capsys):
    monkeypatch.delenv("NO_COLOR", raising=False)
    monkeypatch.setattr(runner.sys.stdout, "isatty", lambda: True, raising=False)
    cli(library)
    out = capsys.readouterr().out
    assert "\x1b[1;33m[NEEDS YOU]\x1b[0m Captain Meridian" in out
    assert "\x1b[32m[WOULD RENAME]\x1b[0m Starhold Keldar" in out
    assert "[OK] 1931 (2022)" in out and "\x1b[0m[OK]" not in out  # OK stays plain
    assert out.count("\x1b[") == 4  # the labels only, never the names or reasons


@pytest.mark.parametrize("off", ["flag", "env", "pipe"])
def test_no_color(cli, library, monkeypatch, capsys, off):
    monkeypatch.delenv("NO_COLOR", raising=False)
    monkeypatch.setattr(runner.sys.stdout, "isatty", lambda: off != "pipe", raising=False)
    if off == "env":
        monkeypatch.setenv("NO_COLOR", "1")
    cli(library, *(["--no-color"] if off == "flag" else []))
    assert "\x1b[" not in capsys.readouterr().out


def test_a_library_with_a_stray_video_is_still_a_library(cli, library, capsys):
    (library / "stray sample.mkv").touch()
    cli(library)
    out = capsys.readouterr().out
    assert "Starhold Keldar" in out and library.name not in out.split("->")[0].split("]")[-1]
    assert "[WOULD RENAME] Starhold Keldar -> Starhold Keldar (2004)" in out


def test_a_library_with_a_specials_folder_is_still_a_library(cli, library, capsys):
    (library / "Specials").mkdir()
    cli(library)
    assert "[WOULD RENAME] Starhold Keldar -> Starhold Keldar (2004)" in capsys.readouterr().out


def test_the_default_path_is_the_current_folder(cli, make_show, monkeypatch, capsys):
    show = make_show("Copper Creek", ["Season 5/Copper Creek - S05E16.mkv"])
    monkeypatch.chdir(show)
    cli()
    assert "[WOULD RENAME] Copper Creek -> Copper Creek (2008)" in capsys.readouterr().out


def test_an_unwritable_report_is_an_error_after_a_full_run(cli, library, tmp_path, capsys):
    code = cli(library, "--report", tmp_path / "no-such-folder" / "r.json")
    captured = capsys.readouterr()
    assert code == 1 and "cannot write the report" in captured.err
    assert "folders:" in captured.out  # the summary still prints


@pytest.mark.parametrize("abort", [EOFError, KeyboardInterrupt])
def test_aborting_the_question_means_no(cli, library, monkeypatch, capsys, abort):
    def ask(prompt):
        raise abort

    monkeypatch.setattr("builtins.input", ask)
    assert cli(library, "--execute", tty=True) == 3
    assert (library / "Starhold Keldar").exists()


def test_clear_cache_empties_the_cache(cli, library):
    from plex_library_tools.net.cache import MISS, Cache

    path = tv.common.cache_dir() / "cache.db"
    with Cache(path) as cache:
        cache.set("tvdb:search", "old", [1], ttl=3600)
    cli(library, "--clear-cache")
    with Cache(path) as cache:
        assert cache.get("tvdb:search", "old") is MISS


def test_llm_settings_and_no_llm(monkeypatch, tmp_path):
    from plex_library_tools.llm import LLM

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("PLT_LLM_URL", "http://llm.test:4000")
    monkeypatch.setenv("PLT_LLM_MODEL", "llm-small")
    parse = tv.common.build_parser("x", "y").parse_args
    assert isinstance(tv.common.make_llm(parse([])), LLM)
    from plex_library_tools.net.cache import Cache

    cache = Cache(None)
    assert tv.common.make_llm(parse([]), cache).cache is cache  # suggested titles are kept in the run's cache
    assert tv.common.make_llm(parse(["--no-llm"])) is None
    monkeypatch.delenv("PLT_LLM_MODEL")
    assert tv.common.make_llm(parse([])) is None  # a URL without a model is not enough


def test_llm_key_is_hidden_in_help(monkeypatch, capsys):
    monkeypatch.setenv("PLT_LLM_API_KEY", "SECRET-LLM-321")
    with pytest.raises(SystemExit):
        tv.main(["--help"])
    out = capsys.readouterr().out
    assert "--llm-key" in out and "--no-llm" in out and "SECRET" not in out


def test_the_old_db_title_flag_is_gone(cli, make_show, capsys):
    with pytest.raises(SystemExit) as stop:
        cli(make_show("Tokaren", ["Tokaren.2024.S01E01.mkv"]), "--db-title")
    assert stop.value.code == 2 and "--db-title" in capsys.readouterr().err


def overrides_file():
    """The overrides file under the HOME the tool sees (the cli fixture sets its own HOME)."""
    return Path(os.environ["HOME"]) / ".config" / "plex-library-tools" / "overrides.json"


@pytest.fixture
def home(monkeypatch, tmp_path_factory):
    path = tmp_path_factory.mktemp("home-overrides")
    monkeypatch.setenv("HOME", str(path))
    return path


def test_override_commands(home, capsys):
    assert tv.main(["--set-override", "Captain Meridian", "Captain Meridian (1963)"]) == 0
    assert tv.main(["--get-override", "captain meridian"]) == 0
    assert "Captain Meridian (1963)" in capsys.readouterr().out
    assert tv.main(["--list-overrides"]) == 0
    assert "captain meridian -> Captain Meridian (1963)" in capsys.readouterr().out
    assert tv.main(["--delete-override", "Captain Meridian"]) == 0
    capsys.readouterr()
    assert tv.main(["--get-override", "Captain Meridian"]) == 0  # nothing set is an answer
    assert tv.main(["--delete-override", "Captain Meridian"]) == 0  # already gone: a no-op
    assert capsys.readouterr().out == "no override for Captain Meridian\nno override for Captain Meridian (nothing to remove)\n"


def test_an_unsafe_override_is_refused_and_nothing_is_written(home, capsys):
    assert tv.main(["--set-override", "XR YT", "XR/YT"]) == 2
    assert "safe" in capsys.readouterr().err
    assert not overrides_file().exists()


def test_a_title_override_names_the_folder_and_the_evidence_gives_the_year(home, cli, make_show, capsys):
    # The folder's own title finds nothing; the title you set is searched instead, and kept exactly.
    folder = make_show("Keldar Remake", ["Season 4/Keldar Remake - S04E01.mkv"])
    assert tv.main(["--set-override", "Keldar Remake", "Starhold Keldar"]) == 0
    assert "year from the databases" in capsys.readouterr().out
    assert cli(folder.parent, "--verbose") == 0
    out = capsys.readouterr().out
    assert "[WOULD RENAME] Keldar Remake -> Starhold Keldar (2004)" in out
    assert "title from your override" in out


def test_a_title_override_without_clear_evidence_needs_you(home, cli, make_show, capsys):
    folder = make_show("SHV", ["Season 1/SHV - S01E01.mkv"])  # season 1 fits both shows: no year is picked
    tv.main(["--set-override", "SHV", "Starhold Keldar"])
    assert cli(folder.parent) == 3
    assert "[NEEDS YOU] SHV" in capsys.readouterr().out


def test_a_title_override_keeps_a_year_the_folder_already_has(home, cli, make_show, capsys):
    tv.main(["--set-override", "Keldar (1978)", "Starhold Keldar"])
    assert cli(make_show("Keldar (1978)", ["S01E01.mkv"])) == 0
    assert "[WOULD RENAME] Keldar (1978) -> Starhold Keldar (1978)" in capsys.readouterr().out
    tv.main(["--set-override", "Starhold Keldar (1978)", "Starhold Keldar"])
    assert cli(make_show("Starhold Keldar (1978)", ["S01E01.mkv"])) == 0
    assert "[OK] Starhold Keldar (1978)" in capsys.readouterr().out


def test_override_commands_need_no_database_key(home, monkeypatch):
    for name in ("TVDB_API_KEY", "TMDB_READ_ACCESS_TOKEN"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.chdir(home)
    assert tv.main(["--set-override", "Show", "Show (2020)"]) == 0


def test_an_override_wins_without_a_search(home, monkeypatch, make_show, tmp_path, capsys):
    made = []

    def fake_sources(args, cache):
        made.extend(sources())
        return made

    monkeypatch.setattr(tv, "make_sources", fake_sources)
    monkeypatch.setattr(runner.sys.stdin, "isatty", lambda: False, raising=False)
    make_show("Captain Meridian", ["Season 13/Captain Meridian - S13E01.mkv"])  # needs you without the override
    tv.main(["--set-override", "Captain Meridian", "Captain Meridian (1963)"])
    report = tmp_path / "r.json"
    assert tv.main([str(tmp_path), "--report", str(report)]) == 0
    assert "[WOULD RENAME] Captain Meridian -> Captain Meridian (1963)" in capsys.readouterr().out
    assert all(s.searches == [] for s in made)
    (folder,) = json.loads(report.read_text())["folders"]
    assert folder["decided_by"] == "override" and folder["status"] == "rename"


def test_an_override_that_already_matches_is_ok(home, cli, make_show, capsys):
    tv.main(["--set-override", "Captain Meridian (1963)", "Captain Meridian (1963)"])
    assert cli(make_show("Captain Meridian (1963)", ["S01E01.mkv"]), "--recheck-years") == 0
    assert "[OK] Captain Meridian (1963): override" in capsys.readouterr().out


def test_clear_cache_keeps_overrides(home, cli, make_show):
    tv.main(["--set-override", "Show", "Show (2020)"])
    cli(make_show("Copper Creek", ["Season 5/S05E16.mkv"]), "--clear-cache")
    assert tv.main(["--get-override", "Show"]) == 0


def test_a_broken_overrides_file_stops_the_run(home, cli, library, capsys):
    overrides_file().parent.mkdir(parents=True)
    overrides_file().write_text("{oops")
    assert cli(library) == 1
    assert "overrides" in capsys.readouterr().err
    assert overrides_file().read_text() == "{oops"


def test_only_one_override_command_at_a_time(home, capsys):
    with pytest.raises(SystemExit) as stop:
        tv.main(["--list-overrides", "--get-override", "x"])
    assert stop.value.code == 2


def test_override_commands_report_a_broken_file(home, capsys):
    overrides_file().parent.mkdir(parents=True)
    overrides_file().write_text("{oops")
    assert tv.main(["--list-overrides"]) == 1
    assert "not valid JSON" in capsys.readouterr().err


def test_a_hand_edited_unsafe_override_is_not_used(home, cli, make_show, capsys):
    overrides_file().parent.mkdir(parents=True)
    overrides_file().write_text(json.dumps({"plex_correct_tv_dirs": {"copper creek": "../Elsewhere (2008)"}}))
    folder = make_show("Copper Creek", ["Season 5/S05E16.mkv"])
    assert cli(folder, "--execute", "-y") == 3
    assert "[NEEDS YOU] Copper Creek: the override" in capsys.readouterr().out
    assert folder.exists()


def test_a_path_given_as_the_folder_uses_its_last_part(home, capsys):
    tv.main(["--set-override", "/mnt/media/TV/Captain Meridian/", "Captain Meridian (1963)"])
    assert tv.main(["--get-override", "Captain Meridian"]) == 0


def test_an_override_that_only_changes_accents_still_renames(home, cli, make_show, capsys):
    tv.main(["--set-override", "Tokaren (2024)", "Tōkaren (2024)"])
    assert cli(make_show("Tokaren (2024)", ["S01E01.mkv"])) == 0
    assert "[WOULD RENAME] Tokaren (2024) -> Tōkaren (2024)" in capsys.readouterr().out


def test_execute_with_an_override_renames(home, cli, make_show, tmp_path, capsys):
    tv.main(["--set-override", "Captain Meridian", "Captain Meridian (1963)"])
    make_show("Captain Meridian", ["Season 13/S13E01.mkv"])
    assert cli(tmp_path, "--execute", "-y") == 0
    assert (tmp_path / "Captain Meridian (1963)").is_dir() and not (tmp_path / "Captain Meridian").exists()
    assert "[RENAMED] Captain Meridian -> Captain Meridian (1963)" in capsys.readouterr().out


def test_execute_with_an_override_never_replaces_a_folder(home, cli, make_show, tmp_path, capsys):
    tv.main(["--set-override", "Captain Meridian", "Captain Meridian (1963)"])
    make_show("Captain Meridian", ["Season 13/S13E01.mkv"])
    make_show("Captain Meridian (1963)", ["Season 1/S01E01.mkv"])
    assert cli(tmp_path / "Captain Meridian", "--execute", "-y") == 1
    assert "[ERROR] Captain Meridian: cannot rename to Captain Meridian (1963)" in capsys.readouterr().out
    assert (tmp_path / "Captain Meridian" / "Season 13").is_dir()


@pytest.mark.parametrize("argv", [["--get-override", ""], ["--delete-override", "  "], ["--set-override", "", "Show (2020)"]])
def test_an_empty_folder_name_is_a_usage_error(home, argv, capsys):
    assert tv.main(argv) == 2
    assert "folder name" in capsys.readouterr().err
    assert not overrides_file().exists()


def test_an_override_changes_a_folder_that_already_has_a_year(home, cli, make_show, capsys):
    tv.main(["--set-override", "Show (2020)", "Show (2021)"])
    assert cli(make_show("Show (2020)", ["S01E01.mkv"])) == 0
    assert "[WOULD RENAME] Show (2020) -> Show (2021)" in capsys.readouterr().out


def test_review_asks_which_show_renames_and_saves_the_override(cli, library, monkeypatch, capsys):
    answers = iter(["9", "2"])  # a number out of range is asked again
    monkeypatch.setattr("builtins.input", lambda prompt: next(answers))
    assert cli(library, "--execute", "-y", "--review", tty=True) == 0
    out = capsys.readouterr().out
    assert "Which show is this folder?" in out and "    1) Captain Meridian (" in out and "    s) skip this folder" in out
    renamed = [p.name for p in library.iterdir() if p.name.startswith("Captain Meridian (")]
    assert len(renamed) == 1
    assert f"[RENAMED] Captain Meridian -> {renamed[0]}  (your choice)" in out
    capsys.readouterr()
    assert cli("--list-overrides") == 0
    assert renamed[0] in capsys.readouterr().out


def test_review_skip_leaves_the_folder_to_you(cli, library, monkeypatch):
    monkeypatch.setattr("builtins.input", lambda prompt: "s")
    assert cli(library, "--execute", "-y", "--review", tty=True) == 3
    assert (library / "Captain Meridian").exists()


@pytest.mark.parametrize("argv,tty,text", [
    (["--review"], True, "--review needs --execute"),
    (["--execute", "-y", "--review"], False, "--review needs a terminal"),
])
def test_review_needs_execute_and_a_terminal(cli, library, capsys, argv, tty, text):
    assert cli(library, *argv, tty=tty) == 2
    assert text in capsys.readouterr().err
    assert (library / "Starhold Keldar").exists()
