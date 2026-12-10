import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("sample_library", ROOT / "scripts" / "sample_library.py")
sample = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = sample  # dataclasses look their module up while the file runs
spec.loader.exec_module(sample)

MANIFEST = ROOT / "samples" / "library.txt"


def test_ranges_expand_and_keep_their_zeros():
    assert sample.expand("Season 01/Show - S01E{01..03}.mkv") == [
        "Season 01/Show - S01E01.mkv", "Season 01/Show - S01E02.mkv", "Season 01/Show - S01E03.mkv"]
    assert sample.expand("Show - {8..10}.mkv") == ["Show - 8.mkv", "Show - 9.mkv", "Show - 10.mkv"]
    assert sample.expand("Show {2}.mkv") == ["Show {2}.mkv"]  # not a range: left as it is


def test_every_folder_has_files_and_an_expected_result():
    folders = sample.parse(MANIFEST.read_text(encoding="utf-8"))
    assert {f.library for f in folders} == {"TV", "Anime"}
    assert len(folders) >= 12
    for f in folders:
        assert f.files and f.expect, f.name
        assert f.expect == "needs you" or f.expect.endswith(")"), f.name


def test_build_makes_empty_files_under_the_target_only(tmp_path):
    out = tmp_path / "library"
    made = sample.build(MANIFEST, out)
    files = [p for p in out.rglob("*") if p.is_file()]
    assert made == len(files) > 100
    assert all(p.stat().st_size == 0 for p in files)
    assert (out / "TV" / "Flash Gordon").is_dir() and (out / "Anime").is_dir()


@pytest.mark.parametrize("line", ["../escape.mkv", "/etc/escape.mkv", "Season 1/../../escape.mkv"])
def test_a_path_that_leaves_its_folder_is_refused(tmp_path, line):
    manifest = tmp_path / "m.txt"
    manifest.write_text(f"[TV]\n\n## Show\nexpect: Show (2000)\n{line}\n", encoding="utf-8")
    with pytest.raises(ValueError):
        sample.build(manifest, tmp_path / "out")
    assert not (tmp_path / "escape.mkv").exists()


def test_build_refuses_a_folder_that_is_not_empty(tmp_path):
    (tmp_path / "x").write_text("keep")
    with pytest.raises(ValueError):
        sample.build(MANIFEST, tmp_path)


def report(tmp_path, folders):
    path = tmp_path / "report.json"
    path.write_text(json.dumps({"folders": folders}), encoding="utf-8")
    return path


def test_check_lists_each_folder_that_differs(tmp_path, capsys):
    manifest = tmp_path / "m.txt"
    manifest.write_text("[TV]\n\n## A\nexpect: A (2001)\nA - S01E01.mkv\n\n## B (2002)\nexpect: B (2002)\nB - S01E01.mkv\n\n"
                        "## C\nexpect: needs you\nC - S01E01.mkv\n\n## D\nexpect: D (2004)\nD - S01E01.mkv\n", encoding="utf-8")
    folders = [
        {"folder": "A", "status": "rename", "proposed": "A (2001)"},
        {"folder": "B (2002)", "status": "ok", "proposed": None},
        {"folder": "C", "status": "rename", "proposed": "C (1999)"},
    ]
    assert sample.check(manifest, report(tmp_path, folders)) == 1
    out = capsys.readouterr().out
    assert "C: expected needs you, got C (1999)" in out
    assert "D: not in the report" in out
    assert "2 of 4 match" in out


def test_check_passes_when_all_match(tmp_path, capsys):
    manifest = tmp_path / "m.txt"
    manifest.write_text("[Anime]\n\n## A\nexpect: needs you\nA - 01.mkv\n", encoding="utf-8")
    assert sample.check(manifest, report(tmp_path, [{"folder": "A", "status": "needs_you", "proposed": None}])) == 0
    assert "1 of 1 match" in capsys.readouterr().out


def test_check_compares_only_the_library_of_the_reporting_tool(tmp_path, capsys):
    manifest = tmp_path / "m.txt"
    manifest.write_text("[TV]\n\n## A\nexpect: A (2001)\nA - S01E01.mkv\n\n[Anime]\n\n## B\nexpect: B (2002)\nB - 01.mkv\n", encoding="utf-8")
    path = tmp_path / "report.json"
    path.write_text(json.dumps({"tool": "plex_correct_anime_dirs", "folders": [{"folder": "B", "status": "rename", "proposed": "B (2002)"}]}))
    assert sample.check(manifest, path) == 0
    assert "1 of 1 match" in capsys.readouterr().out
