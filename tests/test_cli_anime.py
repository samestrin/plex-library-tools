import hashlib
import json
import os
import sqlite3
from pathlib import Path

import pytest

from plex_library_tools.cli import anime, runner, tv
from tests.test_scoring import LIRIEN, LIRIEN_2, Everything


@pytest.fixture
def home(monkeypatch, tmp_path_factory):
    path = tmp_path_factory.mktemp("home")
    monkeypatch.setenv("HOME", str(path))
    return path


@pytest.fixture
def cli(monkeypatch, home):
    monkeypatch.setattr(anime, "make_sources", lambda args, cache: [Everything("anilist", [LIRIEN, LIRIEN_2])])
    monkeypatch.setattr(runner.sys.stdin, "isatty", lambda: False, raising=False)
    return lambda *argv: anime.main([str(a) for a in argv])


def overrides():
    path = Path(os.environ["HOME"]) / ".config" / "plex-library-tools" / "overrides.json"
    return json.loads(path.read_text()) if path.exists() else None


def test_a_dry_run_renames_lirien_with_the_anime_profile(cli, make_show, tmp_path, capsys):
    make_show("[SubsPlease] Hakuchou no Lirien - 01 (1080p)", [f"Hakuchou no Lirien - {n:02d}.mkv" for n in range(1, 29)])
    assert cli(tmp_path) == 0
    out = capsys.readouterr().out
    assert "-> Lirien - Beyond the Long Road’s End (2023)" in out and "dry run" in out


def test_overrides_are_kept_per_tool(cli, capsys):
    assert cli("--set-override", "Kougeki no Kyoshin", "Siege of Colossi (2013)") == 0
    capsys.readouterr()
    assert tv.main(["--get-override", "Kougeki no Kyoshin"]) == 0
    assert capsys.readouterr().out == "no override for Kougeki no Kyoshin\n"  # the TV tool has its own section
    assert list(overrides()) == ["plex_correct_anime_dirs"]


def test_both_tools_share_the_same_flags():
    def flags(parser):
        return {a.dest: (tuple(a.option_strings), a.default, a.help, a.nargs) for a in parser._actions}

    tv_flags = flags(tv.common.build_parser(tv.PROG, tv.DESCRIPTION))
    anime_flags = flags(anime.build_parser())
    only_anime = set(anime_flags) - set(tv_flags)
    assert only_anime == {"import_overrides"}
    assert {k: v for k, v in anime_flags.items() if k != "import_overrides"} == tv_flags


def test_sources_are_anilist_always_and_the_others_with_keys(monkeypatch, tmp_path):
    from plex_library_tools.net.cache import Cache

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("HOME", str(tmp_path))
    for name in ("TVDB_API_KEY", "TMDB_READ_ACCESS_TOKEN"):
        monkeypatch.delenv(name, raising=False)
    args = anime.build_parser().parse_args([])
    assert [s.name for s in anime.make_sources(args, Cache(None))] == ["anilist"]
    monkeypatch.setenv("TMDB_READ_ACCESS_TOKEN", "t-1234")
    monkeypatch.setenv("TVDB_API_KEY", "k-1234")
    assert [s.name for s in anime.make_sources(args, Cache(None))] == ["anilist", "tmdb", "tvdb"]


def old_cache(path, rows):
    """The old plex_correct_anime_dirs cache.db, with its schema."""
    db = sqlite3.connect(str(path))
    db.execute("CREATE TABLE cache (namespace TEXT NOT NULL, key TEXT NOT NULL, value TEXT NOT NULL,"
               " created_at INTEGER NOT NULL, ttl_seconds INTEGER NOT NULL, PRIMARY KEY (namespace, key))")
    db.executemany("INSERT INTO cache VALUES (?, ?, ?, 0, 0)", rows)
    db.commit()
    db.close()
    return path


ROWS = [
    ("plex_anime_overrides", "kougeki no kyoshin", json.dumps({"value": "Siege of Colossi (2013)"})),
    ("plex_anime_overrides", "Tsumiki No Ko", json.dumps({"value": "[Tsumiki no Ko] (2023)"})),
    ("plex_anime_overrides", "no year", json.dumps({"value": "Some Show"})),  # a title alone imports too
    ("plex_anime_overrides", "keibu", json.dumps({"value": "Framed Again, Mr. Inspector?"})),  # made safe, as a database title
    ("plex_anime_overrides", "nightmare mode", json.dumps({"value": "Nightmare Mode: The Grinder"})),
    ("plex_anime_overrides", "bad year", json.dumps({"value": "Old Show (1800)"})),
    ("plex_anime_overrides", "broken", "{not json"),
    ("plex_anime_cache", "anilist|lirien|", json.dumps([{"title": "x"}])),  # another namespace: not an override
]


def test_import_adds_the_good_overrides_once_and_never_changes_the_old_file(cli, tmp_path, capsys):
    old = old_cache(tmp_path / "cache.db", ROWS)
    before = hashlib.sha256(old.read_bytes()).hexdigest()
    assert cli("--import-overrides", old) == 0
    out = capsys.readouterr().out
    assert "5 added" in out and "bad year" in out and "broken" in out
    assert overrides() == {"plex_correct_anime_dirs": {
        "kougeki no kyoshin": "Siege of Colossi (2013)", "tsumiki no ko": "[Tsumiki no Ko] (2023)", "no year": "Some Show",
        "keibu": "Framed Again, Mr. Inspector", "nightmare mode": "Nightmare Mode - The Grinder"}}
    assert cli("--import-overrides", old) == 0
    assert "0 added" in capsys.readouterr().out
    assert hashlib.sha256(old.read_bytes()).hexdigest() == before


def test_import_never_replaces_an_override_you_set(cli, tmp_path, capsys):
    cli("--set-override", "Kougeki no Kyoshin", "Kougeki no Kyoshin (2013)")
    cli("--import-overrides", old_cache(tmp_path / "cache.db", ROWS[:1]))
    assert "already set" in capsys.readouterr().out
    assert overrides()["plex_correct_anime_dirs"]["kougeki no kyoshin"] == "Kougeki no Kyoshin (2013)"


def test_import_from_a_missing_file_is_an_error(cli, tmp_path, capsys):
    assert cli("--import-overrides", tmp_path / "nope.db") == 1
    assert "nope.db" in capsys.readouterr().err
    assert overrides() is None


def test_import_without_a_path_reads_the_old_default(cli, home, capsys):
    old_dir = home / ".cache" / "media-library-tools"
    old_dir.mkdir(parents=True)
    old_cache(old_dir / "cache.db", ROWS[:1])
    assert cli("--import-overrides") == 0
    assert "1 added" in capsys.readouterr().out


def test_help_and_version(capsys):
    with pytest.raises(SystemExit):
        anime.main(["--help"])
    out = capsys.readouterr().out
    assert "--import-overrides" in out and "AniList" in out
    with pytest.raises(SystemExit):
        anime.main(["--version"])
    assert capsys.readouterr().out == f"{anime.common.__version__}\n"


def test_import_from_a_file_that_is_not_a_database_is_an_error(cli, tmp_path, capsys):
    bad = tmp_path / "cache.db"
    bad.write_text("not sqlite")
    assert cli("--import-overrides", bad) == 1
    assert "cannot read" in capsys.readouterr().err


def test_import_into_a_broken_overrides_file_is_an_error(cli, home, tmp_path, capsys):
    target = home / ".config" / "plex-library-tools" / "overrides.json"
    target.parent.mkdir(parents=True)
    target.write_text("{oops")
    assert cli("--import-overrides", old_cache(tmp_path / "cache.db", ROWS[:1])) == 1
    assert "not valid JSON" in capsys.readouterr().err and target.read_text() == "{oops"
