"""plex-library-tools with no arguments: the home view of the current folder (AXI principles 8 and 10)."""

import json
from pathlib import Path

import pytest

from plex_library_tools import __version__
from plex_library_tools.cli import home
from plex_library_tools.cli.toon import encode

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def run(monkeypatch, tmp_path_factory, capsys):
    home_dir = tmp_path_factory.mktemp("home")
    monkeypatch.setenv("HOME", str(home_dir))
    monkeypatch.setenv("PLT_OUTPUT", "axi")

    def call(*argv, cwd=None):
        if cwd is not None:
            monkeypatch.chdir(cwd)
        capsys.readouterr()
        try:
            code = home.main([str(a) for a in argv])
        except SystemExit as err:
            code = err.code
        out, err = capsys.readouterr()
        return code, out, err

    return call


def tree(root: Path, *rels: str) -> Path:
    for rel in rels:
        path = root / rel
        if rel.endswith("/"):
            path.mkdir(parents=True, exist_ok=True)
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch()
    return root


def view(run, cwd):
    code, out, err = run("--json", cwd=cwd)
    assert code == 0 and err == ""
    return json.loads(out)


def test_the_home_view_names_the_tool_and_lists_the_tools(run, tmp_path):
    data = view(run, tree(tmp_path, "Show (2001)/Season 1/Show - S01E01.mkv"))
    assert list(data)[:4] == ["bin", "description", "version", "folder"]
    assert data["version"] == __version__ and data["folder"] == str(tmp_path)
    assert data["description"].startswith("Command-line tools for large Plex libraries")
    assert [t["tool"] for t in data["tools"]] == [name for name, _ in home.TOOLS] and len(data["tools"]) == 9
    _, toon_out, _ = run(cwd=tmp_path)
    assert toon_out == encode(data) + "\n"


@pytest.mark.parametrize("rels,kind,first_step", [
    (["Show A/Season 1/Show A - S01E01.mkv", "Show B (2004)/Season 2/x.S02E01.mkv", "Show C/Show C - S01E02.mkv"],
     "tv library", "plex_correct_tv_dirs"),
    (["Movie A (2001)/Movie A (2001).mkv", "Movie B/Movie B.mkv", "2010/Movie C (2010)/c.mkv"], "movie library", "plex_make_movie_years"),
    (["Show.S01E01.1080p.WEB.mkv", "Movie.Name.2020.1080p.BluRay.x264-GRP/m.mkv", "Show.S02.1080p-GRP/"], "downloads", "plex_correct_dirs"),
    (["Season 1/Show - S01E01.mkv", "Show - S02E01.mkv"], "one show", "plex_make_seasons"),
    (["Movie (2020).mkv", "Extras/Trailer.mkv"], "one movie", "plex_make_movie_extras"),
    (["notes.txt", "src/"], "not a media folder", None),
])
def test_the_home_view_says_what_the_folder_looks_like(run, tmp_path, rels, kind, first_step):
    data = view(run, tree(tmp_path, *rels))
    assert data["looks_like"] == kind
    if first_step:
        assert data["help"][0].startswith(f"Run `{first_step} ")
    else:
        assert "Plex library folder" in data["help"][0]


def test_an_empty_folder_says_so(run, tmp_path):
    data = view(run, tmp_path)
    assert data["looks_like"] == "empty folder" and data["counts"] == {"folders": 0, "videos": 0}


def test_a_large_library_is_sampled_not_read_whole(run, tmp_path):
    tree(tmp_path, *[f"Show {i:03d}/Season 1/x - S01E01.mkv" for i in range(130)])
    data = view(run, tmp_path)
    assert data["counts"]["folders"] == 130 and data["sampled"] == "50 of 130 folders"


@pytest.mark.parametrize("flag", ["-v", "-V", "--version"])
def test_version_flags_print_the_bare_version(run, flag):
    assert run(flag) == (0, f"{__version__}\n", "")


def test_an_unknown_flag_is_a_structured_usage_error(run, tmp_path):
    code, out, _ = run("--bogus", cwd=tmp_path)
    assert code == 2 and out.startswith("error:\n  code: usage\n") and "--target" in out and "--bogus" in out


def test_the_human_view_is_plain_lines(run, tmp_path, monkeypatch):
    monkeypatch.setenv("PLT_OUTPUT", "human")
    code, out, _ = run(cwd=tree(tmp_path, "Show (2001)/Season 1/Show - S01E01.mkv"))
    assert code == 0 and out.startswith("plex-library-tools ") and "looks like: tv library" in out


def test_the_committed_skill_is_the_one_setup_writes():
    assert (ROOT / "skills" / "plex-library-tools" / "SKILL.md").read_text(encoding="utf-8") == home.skill_text()


def test_the_skill_names_every_tool():
    text = home.skill_text()
    assert text.startswith("---\nname: plex-library-tools\ndescription: ")
    assert all(f"`{name}" in text for name, _ in home.TOOLS)


def test_counts_name_what_was_read(run, tmp_path):
    data = view(run, tree(tmp_path, "Show A (2001)/Season 1/a - S01E01.mkv", "Show B/Season 1/b - S01E01.mkv",
                          "Movie C (1999)/c.mkv"))
    assert data["counts"] == {"folders": 3, "videos": 0, "shows": 2, "movies": 1, "with_year": 2}


def test_a_show_with_only_specials_is_one_show(run, tmp_path):
    assert view(run, tree(tmp_path, "Specials/Show - S00E01.mkv"))["looks_like"] == "one show"


def test_many_loose_movie_files_are_downloads_not_one_movie(run, tmp_path):
    data = view(run, tree(tmp_path, *[f"Movie {c} (2001).mkv" for c in "ABCDE"]))
    assert data["looks_like"] == "downloads" and data["help"][0].startswith("Run `plex_correct_dirs ")


def test_an_unreadable_folder_is_an_error(run, tmp_path, monkeypatch):
    def refuse(path):
        raise PermissionError(13, "Permission denied", str(path))

    monkeypatch.setattr(home.os, "scandir", refuse)
    monkeypatch.chdir(tmp_path)
    code, out, _ = run()
    assert code == 1 and "code: error" in out and "Permission denied" in out


@pytest.mark.parametrize("argv", [["--target", "claude"], ["--path", "."], ["--dry-run"]])
def test_setup_flags_without_setup_are_usage_errors(run, tmp_path, argv):
    code, out, _ = run(*argv, cwd=tmp_path)
    assert code == 2 and "only goes with setup" in out
