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


@pytest.mark.parametrize("argv,word", [(["--axi", "--no-color"], "--no-color"), (["--axi", "-v"], "--verbose"),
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
    code, out, _ = run("--axi", "--get-override", "Missing", tool=tv)
    assert code == 1 and "code: error" in out


def test_human_flags_still_work_without_axi(run, movies, monkeypatch):
    monkeypatch.setenv("PLT_OUTPUT", "human")
    code, out, _ = run(movies, "-v", "--no-color")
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
