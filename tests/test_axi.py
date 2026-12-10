"""AXI output mode: a compact TOON result for agents, chosen with --axi or by itself when stdout is not a terminal."""

import json
import os

import pytest

from plex_library_tools.cli import make_movie_years, runner, tv
from plex_library_tools.cli.toon import encode


@pytest.fixture
def run(monkeypatch, tmp_path_factory, capsys):
    home = tmp_path_factory.mktemp("home")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.chdir(home)  # no ./.env from the repo

    def call(*argv, tty=False, tool=make_movie_years):
        monkeypatch.setattr(runner.sys.stdin, "isatty", lambda: tty, raising=False)
        capsys.readouterr()
        try:
            code = tool.main([str(a) for a in argv])
        except SystemExit as err:
            code = err.code
        out, err = capsys.readouterr()
        return code, out, err

    return call


@pytest.fixture
def movies(tmp_path):
    for name in ("Saltmere (2021)", "Lowtide (2016)", "Some Movie", "2016/Lowtide (2016)"):
        (tmp_path / name).mkdir(parents=True)
    return tmp_path


def test_axi_prints_one_toon_result_with_counts_rows_and_next_steps(run, movies):
    code, out, err = run(movies, "--axi")
    assert code == 3 and err == ""
    _, json_out, _ = run(movies, "--json")
    data = json.loads(json_out)
    assert out == encode(data) + "\n"  # the same data, as TOON
    assert data["tool"] == "plex_make_movie_years" and data["dry_run"] is True
    assert data["counts"] == {"total": 3, "move": 1, "ok": 1, "needs_you": 1}
    assert [r["status"] for r in data["folders"]] == ["move", "needs_you", "ok"]  # changes first, then what needs you
    assert data["folders"][0] == {"folder": "Saltmere (2021)", "status": "move", "to": "2021", "reason": "the year is 2021"}
    assert any("--execute -y" in line for line in data["help"])
    assert out.startswith("tool: plex_make_movie_years\n") and "folders[3]{folder,status,to,reason}:" in out


def test_axi_is_the_default_when_stdout_is_not_a_terminal(run, movies, monkeypatch):
    monkeypatch.delenv("PLT_OUTPUT")
    assert run(movies)[1].startswith("tool: plex_make_movie_years\n")
    monkeypatch.setenv("PLT_OUTPUT", "human")
    assert run(movies)[1].startswith("[NEEDS YOU] Lowtide (2016)")
    monkeypatch.setenv("PLT_OUTPUT", "axi")
    assert run(movies)[1].startswith("tool: plex_make_movie_years\n")


def test_a_bad_output_setting_is_a_usage_error(run, movies, monkeypatch):
    monkeypatch.setenv("PLT_OUTPUT", "fancy")
    code, out, err = run(movies)
    assert code == 2 and "PLT_OUTPUT" in out + err


def test_min_prints_only_the_changed_paths(run, movies):
    code, out, _ = run(movies, "--min")
    assert code == 3 and out == f"{movies / 'Saltmere (2021)'}\n"


def test_execute_with_yes_moves_and_never_asks(run, movies):
    code, out, _ = run(movies, "--axi", "--execute", "-y", tty=True)
    assert code == 3 and (movies / "2021" / "Saltmere (2021)").is_dir()
    assert "dry_run: false" in out and 'Saltmere (2021),moved,"2021",the year is 2021' in out  # "2021" is quoted: it looks like a number


def test_execute_without_yes_is_a_usage_error_even_at_a_terminal(run, movies):
    code, out, _ = run(movies, "--axi", "--execute", tty=True)
    assert code == 2 and out.startswith("error:\n  code: usage\n") and "-y" in out
    assert not (movies / "2021").exists()


def test_errors_are_structured_on_stdout(run, tmp_path):
    code, out, err = run(tmp_path / "missing", "--axi")
    assert code == 2 and err == ""
    assert out == encode({"error": {"code": "usage", "message": f"{tmp_path / 'missing'} is not a folder",
                                    "hint": "Run `plex_make_movie_years <folder>` with a folder that exists"}}) + "\n"


def test_a_held_lock_is_exit_1(run, movies, monkeypatch):
    from plex_library_tools.rename import LockedError

    def locked(*args, **kwargs):
        raise LockedError("another run holds the lock")

    monkeypatch.setattr(runner.RunLock, "__enter__", locked)
    code, out, _ = run(movies, "--axi")
    assert code == 1 and "code: error" in out and "another run holds the lock" in out


@pytest.mark.parametrize("argv,word", [(["--axi", "--no-color"], "--no-color"), (["--axi", "--verbose"], "--verbose"),
                                       (["--json", "--min"], "--min"), (["--axi", "--bogus"], "--bogus")])
def test_flags_that_do_not_apply_are_usage_errors_with_the_valid_flags(run, movies, argv, word):
    code, out, _ = run(movies, *argv)
    error = json.loads(out)["error"] if "--json" in argv else None  # with --json the error is JSON too
    assert code == 2 and word in out
    assert error["code"] == "usage" if error else out.startswith("error:\n  code: usage\n")
    assert "--execute" in out  # the hint lists the valid flags


def test_long_results_are_cut_with_a_count_and_full_shows_all(run, tmp_path):
    for i in range(60):
        (tmp_path / f"Movie {i:02d} (2001)").mkdir()
    data = json.loads(run(tmp_path, "--json")[1])
    assert len(data["folders"]) == 50 and data["shown"] == "50 of 60"
    assert any("--full" in line for line in data["help"])
    data = json.loads(run(tmp_path, "--json", "--full")[1])
    assert len(data["folders"]) == 60 and "shown" not in data


def test_an_empty_library_says_so(run, tmp_path):
    code, out, _ = run(tmp_path, "--axi")
    data = json.loads(run(tmp_path, "--json")[1])
    assert code == 0 and data["counts"] == {"total": 0} and data["folders"] == []
    assert "folders: []" in out and data["help"]


def test_a_report_that_cannot_be_written_is_in_the_result(run, movies, tmp_path_factory):
    blocked = tmp_path_factory.mktemp("r") / "missing-dir" / "r.json"
    code, out, _ = run(movies, "--axi", "--report", blocked)
    assert code == 1 and "report_error:" in out


def test_override_commands_answer_in_toon(run, monkeypatch):
    code, out, _ = run("--axi", "--set-override", "Qwzx Show", "Qwzx Show (2001)", tool=tv)
    assert code == 0 and out == encode({"override": {"folder": "Qwzx Show", "name": "Qwzx Show (2001)", "action": "set"}}) + "\n"
    code, out, _ = run("--axi", "--list-overrides", tool=tv)
    assert code == 0 and "overrides[1]{folder,name}:" in out and "qwzx show,Qwzx Show (2001)" in out


def test_human_flags_still_work_without_axi(run, movies, monkeypatch):
    monkeypatch.setenv("PLT_OUTPUT", "human")
    code, out, _ = run(movies, "--verbose", "--no-color")
    assert code == 3 and "[WOULD MOVE] Saltmere (2021) -> 2021/Saltmere (2021)" in out


def test_the_axi_setting_is_read_from_the_config_file(run, movies, monkeypatch):
    monkeypatch.delenv("PLT_OUTPUT")
    config = os.path.join(os.environ["HOME"], ".config", "plex-library-tools")
    os.makedirs(config)
    with open(os.path.join(config, ".env"), "w") as f:
        f.write("PLT_OUTPUT=human\n")
    assert run(movies)[1].startswith("[NEEDS YOU]")


@pytest.mark.parametrize("argv", [["--js"], ["--exec", "-y"], ["--ax"]])
def test_abbreviated_flags_are_refused(run, movies, argv):
    code, out, _ = run(movies, "--axi", *argv)
    assert code == 2 and "code: usage" in out and argv[0] in out


def test_a_closed_stdout_counts_as_not_a_terminal(monkeypatch):
    class Closed:
        def isatty(self):
            raise ValueError("I/O operation on closed file")

    monkeypatch.setenv("PLT_OUTPUT", "auto")
    monkeypatch.setattr(runner.common.sys, "stdout", Closed())
    assert runner.common.wants_axi([]) is True  # checked on its own: newer argparse reads stdout itself


def test_min_reports_an_error_on_stdout(run, movies, tmp_path_factory):
    blocked = tmp_path_factory.mktemp("r") / "missing-dir" / "r.json"
    code, out, _ = run(movies, "--min", "--report", blocked)
    lines = out.split("\n")
    assert code == 1 and lines[0] == str(movies / "Saltmere (2021)") and "error:" in out and "cannot write the report" in out


def test_import_overrides_answers_in_toon(run, tmp_path):
    import sqlite3

    from plex_library_tools.cli import anime

    db = tmp_path / "cache.db"
    with sqlite3.connect(db) as con:
        con.execute("CREATE TABLE cache (namespace TEXT, key TEXT, value TEXT)")
        con.execute("INSERT INTO cache VALUES ('plex_anime_overrides', 'qwzx show', ?)", (json.dumps({"value": "Qwzx Show (2001)"}),))
        con.execute("INSERT INTO cache VALUES ('plex_anime_overrides', 'broken', 'not json')")
    code, out, _ = run("--axi", "--import-overrides", db, tool=anime)
    assert code == 0 and "imported:\n  added: 1\n  skipped: 1\n  already: 0" in out
    assert "skipped[1]{folder,reason}:" in out
    code, out, _ = run("--axi", "--import-overrides", tmp_path / "missing.db", tool=anime)
    assert code == 1 and "code: error" in out and "does not exist" in out


@pytest.mark.parametrize("flag", ["-v", "-V", "--version"])
@pytest.mark.parametrize("tool", [make_movie_years, tv])
def test_every_version_flag_prints_the_bare_version(run, flag, tool):
    from plex_library_tools import __version__

    code, out, err = run(flag, tool=tool)
    assert (code, out, err) == (0, f"{__version__}\n", "")


def test_a_long_reason_is_cut_with_its_size_and_full_shows_it(run, tmp_path, monkeypatch):
    from plex_library_tools.models import Decision

    long = "x" * 450
    monkeypatch.setattr(make_movie_years, "plan_library", lambda root: [
        Decision(folder="A", path=str(root / "A"), status="needs_you", reason=long)])
    data = json.loads(run(tmp_path, "--json")[1])
    assert data["folders"][0]["reason"] == "x" * 200 + "... (truncated, 450 chars total)"
    assert any("--full" in line and "reason" in line for line in data["help"])
    data = json.loads(run(tmp_path, "--json", "--full")[1])
    assert data["folders"][0]["reason"] == long and not any("--full" in line for line in data.get("help", []))


def test_fields_adds_columns(run, movies):
    data = json.loads(run(movies, "--json", "--fields", "path,decided_by,moves")[1])
    row = data["folders"][0]
    assert list(row) == ["folder", "status", "to", "reason", "path", "decided_by", "moves"]
    assert row["path"] == str(movies / "Saltmere (2021)") and row["decided_by"] == "rules" and row["moves"] == 1
    code, out, _ = run(movies, "--fields", "path")
    assert code == 3 and "folders[3]{folder,status,to,reason,path}:" in out  # --fields turns AXI output on


def test_an_unknown_field_is_a_usage_error_listing_the_fields(run, movies):
    code, out, _ = run(movies, "--fields", "path,colour")
    assert code == 2 and "colour" in out and "decided_by" in out


def test_the_home_view_names_the_tool_when_no_path_is_given(run, movies, monkeypatch):
    import os

    fake = os.path.join(os.environ["HOME"], "bin", "plex_make_movie_years")
    monkeypatch.setattr(runner.common.sys, "argv", [fake])
    monkeypatch.chdir(movies)
    data = json.loads(run("--json")[1])
    assert data["bin"] == "~/bin/plex_make_movie_years"
    assert data["description"].startswith("Move each movie folder into a folder named after its year")
    assert "bin" not in json.loads(run(movies, "--json")[1])  # a run on a named folder is not the home view


def test_bin_finds_a_bare_program_name_on_path(monkeypatch, tmp_path):
    tool = tmp_path / "plex_make_movie_years"
    tool.write_text("")
    monkeypatch.setattr(runner.common.sys, "argv", ["plex_make_movie_years"])
    monkeypatch.setattr(runner.common.shutil, "which", lambda name: str(tool))
    assert runner.common.executable() == str(tool.resolve())


def test_overrides_are_idempotent(run, monkeypatch):
    code, out, _ = run("--axi", "--delete-override", "Missing", tool=tv)
    assert code == 0 and out == encode({"override": {"folder": "Missing", "action": "none", "note": "no override to remove (no-op)"}}) + "\n"
    code, out, _ = run("--axi", "--get-override", "Missing", tool=tv)
    assert code == 0 and out == encode({"override": {"folder": "Missing", "name": None}, "help": [
        'Run `plex_correct_tv_dirs --set-override "Missing" "<name>"` to set one']}) + "\n"
    run("--axi", "--set-override", "Qwzx Show", "Qwzx Show (2001)", tool=tv)
    code, out, _ = run("--axi", "--set-override", "Qwzx Show", "Qwzx Show (2001)", tool=tv)
    assert code == 0 and "action: unchanged" in out
    monkeypatch.setenv("PLT_OUTPUT", "human")
    assert run("--set-override", "Qwzx Show", "Qwzx Show (2001)", tool=tv)[1] == "override unchanged: Qwzx Show -> Qwzx Show (2001)\n"


@pytest.mark.parametrize("tool_name", ["make_movie_years", "make_movie_extras", "correct_dirs", "make_shows", "reduce_duplicates", "tv", "anime"])
def test_every_help_ends_with_its_own_examples(tool_name):
    import importlib

    module = importlib.import_module(f"plex_library_tools.cli.{tool_name}")
    parser = module.build_parser() if tool_name != "tv" else module.common.build_parser(module.PROG, module.DESCRIPTION)
    examples = parser.format_help().rstrip().split("examples:\n")[1].splitlines()
    assert len(examples) >= 3 and all(line.startswith(f"  {module.PROG} ") for line in examples)  # examples come last
    assert any("--execute -y" not in line and " . " not in line for line in examples)  # at least one of the tool's own


@pytest.mark.parametrize("field", runner.common.FIELDS)
def test_every_field_is_a_decision_field(run, movies, field):
    from dataclasses import fields as dataclass_fields

    from plex_library_tools.models import Decision

    assert field in {f.name for f in dataclass_fields(Decision)}
    data = json.loads(run(movies, "--json", f"--fields={field}")[1])
    assert field in data["folders"][0]


@pytest.mark.parametrize("value", ["", " , "])
def test_empty_fields_is_a_usage_error(run, movies, value):
    code, out, _ = run(movies, "--fields", value)
    assert code == 2 and "--fields" in out


def test_the_home_view_always_suggests_a_next_step(run, tmp_path, monkeypatch):
    (tmp_path / "Clean Movie (2001)").mkdir()
    (tmp_path / "Clean Movie (2001)" / "m.mkv").touch()
    monkeypatch.chdir(tmp_path)
    from plex_library_tools.cli import correct_dirs

    data = json.loads(run("--json", tool=correct_dirs)[1])
    assert data["counts"] == {"total": 1, "ok": 1} and data["help"]
    data = json.loads(run(tmp_path, "--json", tool=correct_dirs)[1])
    assert "help" not in data  # a run on a named folder with nothing to do is self-contained


def test_a_show_tool_without_a_key_shows_the_folder_and_how_to_add_a_key(run, tmp_path, monkeypatch):
    for name in ("TMDB_READ_ACCESS_TOKEN", "TVDB_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    for rel in ("Show A/Season 1/a.S01E01.mkv", "Show B (2004)/Season 1/b.S01E01.mkv"):
        (tmp_path / rel).parent.mkdir(parents=True)
        (tmp_path / rel).touch()
    monkeypatch.chdir(tmp_path)
    code, out, err = run("--json", tool=tv)
    data = json.loads(out)
    assert code == 0 and err == ""
    assert data["database"] == "none" and data["counts"] == {"total": 2, "with_year": 1}
    assert data["folders"] == [{"folder": "Show A", "with_year": False}, {"folder": "Show B (2004)", "with_year": True}]
    assert data["help"][0].startswith("Set TMDB_READ_ACCESS_TOKEN or TVDB_API_KEY")
    code, out, _ = run(tmp_path, "--axi", tool=tv)  # a named folder is real work: no key is an error
    assert code == 1 and "code: error" in out


def test_the_home_view_exits_0_when_folders_need_you(run, movies, monkeypatch):
    monkeypatch.chdir(movies)
    code, out, _ = run("--json")
    assert code == 0 and json.loads(out)["counts"]["needs_you"] == 1  # orientation: still counted, not an exit code
    assert run(movies, "--json")[0] == 3  # a run on a named folder keeps exit 3 for scripts
    assert run("--json", "--execute", "-y")[0] == 3  # making changes is real work, even with no folder named


def test_execute_with_no_key_is_an_error_even_with_no_folder_named(run, tmp_path, monkeypatch):
    for name in ("TMDB_READ_ACCESS_TOKEN", "TVDB_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    (tmp_path / "Show A" / "Season 1").mkdir(parents=True)
    monkeypatch.chdir(tmp_path)
    code, out, _ = run("--axi", "--execute", "-y", tool=tv)
    assert code == 1 and "code: error" in out and "no database key" in out


def test_the_no_key_view_is_a_dry_run_and_refuses_fields(run, tmp_path, monkeypatch):
    for name in ("TMDB_READ_ACCESS_TOKEN", "TVDB_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    (tmp_path / "Show A" / "Season 1").mkdir(parents=True)
    monkeypatch.chdir(tmp_path)
    assert json.loads(run("--json", tool=tv)[1])["dry_run"] is True
    code, out, _ = run("--json", "--fields", "path", tool=tv)
    assert code == 2 and json.loads(out)["error"]["code"] == "usage" and "database key" in out


def test_the_no_key_view_closes_the_cache(run, tmp_path, monkeypatch):
    for name in ("TMDB_READ_ACCESS_TOKEN", "TVDB_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    (tmp_path / "Show A" / "Season 1").mkdir(parents=True)
    monkeypatch.chdir(tmp_path)
    closed = []
    real_close = runner.Cache.close
    monkeypatch.setattr(runner.Cache, "close", lambda self: closed.append(True) or real_close(self))
    run("--json", tool=tv)
    assert closed
