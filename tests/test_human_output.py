"""The output people see at a terminal, byte for byte. AXI mode must never change it."""

from plex_library_tools.cli import make_movie_years, runner

GOLDEN = """[NEEDS YOU] Lowtide (2016): 2016/Lowtide (2016) already exists
[WOULD MOVE] Saltmere (2021) -> 2021/Saltmere (2021)
    the year is 2021
[OK] Some Movie: no year in the name; it stays
3 movies: 1 would move, 1 ok, 1 needs you (dry run: nothing was changed; add --execute to make the changes)
"""


def test_the_human_output_is_unchanged(tmp_path, tmp_path_factory, monkeypatch, capsys):
    monkeypatch.setenv("HOME", str(tmp_path_factory.mktemp("home")))
    monkeypatch.setattr(runner.sys.stdin, "isatty", lambda: False, raising=False)
    for name in ("Saltmere (2021)", "Lowtide (2016)", "Some Movie", "2016/Lowtide (2016)"):
        (tmp_path / name).mkdir(parents=True)
    assert make_movie_years.main([str(tmp_path), "--verbose"]) == 3
    captured = capsys.readouterr()
    assert captured.out == GOLDEN and captured.err == ""


def test_the_terminal_output_of_errors_and_overrides_is_unchanged(tmp_path, tmp_path_factory, monkeypatch, capsys):
    from plex_library_tools.cli import correct_dirs, tv

    monkeypatch.setenv("HOME", str(tmp_path_factory.mktemp("home")))
    assert correct_dirs.main([str(tmp_path / "missing")]) == 2
    assert capsys.readouterr() == ("", f"plex_correct_dirs: {tmp_path / 'missing'} is not a folder\n")
    assert tv.main(["--set-override", "Qwzx Show", "Qwzx Show"]) == 0
    assert capsys.readouterr().out == "override set: Qwzx Show -> Qwzx Show (year from the databases)\n"
    assert tv.main(["--get-override", "Missing"]) == 0  # nothing set is an answer, not an error
    assert capsys.readouterr() == ("no override for Missing\n", "")
