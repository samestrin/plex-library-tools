import pytest

from plex_library_tools.seasons import apply_moves, apply_seasons, plan_show


def moved(decision):
    return {m["from"]: m["to"] for m in decision.moves}


def test_a_release_tree_goes_into_season_folders(make_show):
    show = make_show("Copper Creek", [
        "Copper.Creek.S01.1080p-GRP/Copper.Creek.S01E01.1080p.mkv",
        "Copper.Creek.S01.1080p-GRP/Copper.Creek.S01E02.1080p.mkv",
        "Copper.Creek.S01.1080p-GRP/Copper.Creek.S01E01.1080p-sample.mkv",
        "Copper.Creek.S01.1080p-GRP/Sample/sample.mkv",
        "Copper.Creek.S01.1080p-GRP/Copper.Creek.S01E01.1080p.en.srt",
        "Copper.Creek.S01.1080p-GRP/Subs/Copper.Creek.S01E02.1080p/2_English.srt",
        "Copper.Creek.S01.1080p-GRP/release.nfo",
        "Copper.Creek.S02E01.mkv",
    ])
    decision = plan_show(show)
    assert decision.status == "move", decision.reason
    assert moved(decision) == {
        "Copper.Creek.S01.1080p-GRP/Copper.Creek.S01E01.1080p.mkv": "Season 1/Copper.Creek.S01E01.1080p.mkv",
        "Copper.Creek.S01.1080p-GRP/Copper.Creek.S01E02.1080p.mkv": "Season 1/Copper.Creek.S01E02.1080p.mkv",
        "Copper.Creek.S01.1080p-GRP/Copper.Creek.S01E01.1080p.en.srt": "Season 1/Copper.Creek.S01E01.1080p.en.srt",
        "Copper.Creek.S01.1080p-GRP/Subs/Copper.Creek.S01E02.1080p/2_English.srt": "Season 1/Copper.Creek.S01E02.1080p.2_English.srt",
        "Copper.Creek.S02E01.mkv": "Season 2/Copper.Creek.S02E01.mkv",
    }
    assert decision.reason == "5 files into Season 1-2 (2 subtitles)"


def test_existing_season_folders_are_used_and_files_in_them_stay(make_show):
    show = make_show("Show", ["Season 01/Show.S01E01.mkv", "Show.S01E02.mkv", "Specials/Show.S00E01.mkv", "Show.S00E02.mkv"])
    assert moved(plan_show(show)) == {"Show.S01E02.mkv": "Season 01/Show.S01E02.mkv", "Show.S00E02.mkv": "Specials/Show.S00E02.mkv"}


def test_a_sorted_show_is_ok(make_show):
    decision = plan_show(make_show("Show", ["Season 1/Show.S01E01.mkv", "Season 2/Show - 2x01.mkv"]))
    assert decision.status == "ok" and decision.moves == []


def test_files_without_a_season_stay_and_are_listed(make_show):
    decision = plan_show(make_show("Show", ["Show.S01E01.mkv", "Show - 05.mkv", "Show.en.srt"]))
    assert moved(decision) == {"Show.S01E01.mkv": "Season 1/Show.S01E01.mkv"}
    assert {s["file"] for s in decision.skipped} == {"Show - 05.mkv", "Show.en.srt"}


def test_videos_with_no_season_and_nothing_to_move_need_you(make_show):
    decision = plan_show(make_show("Show", ["Show - 05.mkv", "Show - 06.mkv"]))
    assert decision.status == "needs_you" and decision.reason == "2 videos have no season number; they stay where they are"


def test_an_episode_in_the_wrong_season_folder_moves(make_show):
    decision = plan_show(make_show("Show", ["Season 1/Show.S01E01.mkv", "Season 1/Show.S02E01.mkv"]))
    assert moved(decision) == {"Season 1/Show.S02E01.mkv": "Season 2/Show.S02E01.mkv"}


def test_a_subtitle_with_its_own_season_goes_there(make_show):
    decision = plan_show(make_show("Show", ["Show.S01E01.mkv", "subs/Show.S03E01.en.srt"]))
    assert moved(decision)["subs/Show.S03E01.en.srt"] == "Season 3/Show.S03E01.en.srt"


def test_an_unreadable_subfolder_is_an_error_not_a_quiet_ok(make_show, monkeypatch):
    import os

    show = make_show("Show", ["Season 1/Show.S01E01.mkv", "locked/Show.S01E02.mkv"])
    real = os.walk

    def walk(top, onerror=None, **kw):
        for item in real(top, onerror=onerror, **kw):
            yield item
        if onerror:
            onerror(PermissionError(13, "Permission denied", str(show / "locked")))

    monkeypatch.setattr(os, "walk", walk)
    with pytest.raises(OSError):
        plan_show(show)


def test_moves_are_relative_to_the_given_base(make_show):
    show = make_show("Show", ["Show.S01E01.mkv"])
    decision = plan_show(show, base=show.parent)
    assert decision.moves == [{"from": "Show/Show.S01E01.mkv", "to": "Show/Season 1/Show.S01E01.mkv"}]
    apply_moves(decision, show.parent)
    assert (show / "Season 1" / "Show.S01E01.mkv").is_file()


@pytest.mark.parametrize("files", [
    ["Show.S01.rar", "Show.S01.r00", "Show.S01.r01", "Show.S01.nfo"],
    ["Show.S01.part1.rar", "Show.S01.part2.rar"],
    ["Show.S01.zip"],
    ["Show.S01.7z", "Show.S01E01-sample.mkv"],  # a sample is not a video
])
def test_a_folder_with_archives_and_no_video_is_flagged(make_show, files):
    decision = plan_show(make_show("Show", files))
    assert decision.status == "archives" and "extract" in decision.reason and decision.moves == []


def test_archives_next_to_videos_are_noted(make_show):
    decision = plan_show(make_show("Show", ["Show.S01E01.mkv", "extras.rar"]))
    assert decision.status == "move" and "archives" in decision.reason


def fill(show, sizes):
    """Give files different contents: fill(show, {"a/x.mkv": 3}) writes 3 bytes."""
    for rel, size in sizes.items():
        (show / rel).write_bytes(rel.encode()[:1] * size)


def test_a_clash_needs_you_and_nothing_moves(make_show):
    show = make_show("Show", ["Season 1/Show.S01E01.mkv", "Show.S01E01.mkv", "Show.S01E02.mkv"])
    fill(show, {"Season 1/Show.S01E01.mkv": 1, "Show.S01E01.mkv": 2})
    decision = plan_show(show)
    assert decision.status == "needs_you" and decision.moves == []
    assert "Season 1/Show.S01E01.mkv already exists" in decision.reason


def test_two_files_with_the_same_name_need_you(make_show):
    show = make_show("Show", ["a/Show.S01E01.mkv", "b/Show.S01E01.mkv"])
    fill(show, {"a/Show.S01E01.mkv": 1, "b/Show.S01E01.mkv": 2})
    decision = plan_show(show)
    assert decision.status == "needs_you" and "two files" in decision.reason


def test_an_identical_copy_goes_to_the_trash_and_the_first_name_stays(make_show, tmp_path):
    show = make_show("Show", ["Show.S01E01.GRP/Show.S01E01.mkv", "Show.S01E01.GRP.1/Show.S01E01.mkv"])
    fill(show, {"Show.S01E01.GRP/Show.S01E01.mkv": 5, "Show.S01E01.GRP.1/Show.S01E01.mkv": 5})
    decision = plan_show(show, tmp_path)
    assert decision.status == "move", decision.reason
    assert moved(decision) == {
        "Show/Show.S01E01.GRP.1/Show.S01E01.mkv": ".plex_trash/Show/Show.S01E01.GRP.1/Show.S01E01.mkv",
        "Show/Show.S01E01.GRP/Show.S01E01.mkv": "Show/Season 1/Show.S01E01.mkv",
    }
    assert decision.moves[0]["to"].startswith(".plex_trash")  # the trash first
    assert decision.reason == "1 file into Season 1; 1 identical copy -> .plex_trash"
    apply_seasons(decision, tmp_path)
    assert (show / "Season 1" / "Show.S01E01.mkv").is_file()
    assert (tmp_path / ".plex_trash" / "Show" / "Show.S01E01.GRP.1" / "Show.S01E01.mkv").is_file()
    assert sorted(p.name for p in show.iterdir()) == ["Season 1"]


def test_a_file_identical_to_its_target_goes_to_the_trash(make_show):
    show = make_show("Show", ["Season 1/Show.S01E01.mkv", "Show.S01E01.mkv"])
    decision = plan_show(show)
    assert (decision.status, moved(decision)) == ("move", {"Show.S01E01.mkv": ".plex_trash/Show.S01E01.mkv"})
    assert decision.reason == "1 identical copy -> .plex_trash"


def test_the_trash_holding_a_copy_already_needs_you(make_show):
    show = make_show("Show", ["a/Show.S01E01.mkv", "b/Show.S01E01.mkv", ".plex_trash/b/Show.S01E01.mkv"])
    decision = plan_show(show)
    assert (decision.status, decision.reason) == ("needs_you", ".plex_trash/b/Show.S01E01.mkv already exists")


def test_preserve_best_keeps_the_best_copy_and_trashes_the_others(make_show):
    show = make_show("Show", ["Season 1/Show.S01E01.mkv", "a/Show.S01E01.mkv", "b/Show.S01E01.mkv"])
    fill(show, {"Season 1/Show.S01E01.mkv": 1, "a/Show.S01E01.mkv": 2, "b/Show.S01E01.mkv": 3})
    seen = []

    def best(paths):
        seen.append(sorted(p.relative_to(show).as_posix() for p in paths))
        return show / "a/Show.S01E01.mkv"

    decision = plan_show(show, best=best)
    assert seen == [["Season 1/Show.S01E01.mkv", "a/Show.S01E01.mkv", "b/Show.S01E01.mkv"]]
    assert decision.status == "move", decision.reason
    assert [(m["from"], m["to"]) for m in decision.moves] == [
        ("b/Show.S01E01.mkv", ".plex_trash/b/Show.S01E01.mkv"),
        ("Season 1/Show.S01E01.mkv", ".plex_trash/Season 1/Show.S01E01.mkv"),
        ("a/Show.S01E01.mkv", "Season 1/Show.S01E01.mkv"),
    ]
    assert "2 other copies -> .plex_trash (the best stays)" in decision.reason
    apply_seasons(decision)
    assert (show / "Season 1" / "Show.S01E01.mkv").read_bytes() == b"a" * 2


def test_preserve_best_that_cannot_tell_leaves_the_clash_to_you(make_show):
    show = make_show("Show", ["a/Show.S01E01.mkv", "b/Show.S01E01.mkv"])
    fill(show, {"a/Show.S01E01.mkv": 1, "b/Show.S01E01.mkv": 2})
    decision = plan_show(show, best=lambda paths: None)
    assert decision.status == "needs_you" and "two files" in decision.reason


def test_a_clash_offers_to_keep_both_or_the_larger_copy(make_show):
    show = make_show("Show", ["Season 1/Show.S01E01.mkv", "Show.S01E01.mkv", "a/Show.S01E02.mkv", "b/Show.S01E02.mkv", "Show.S01E03.mkv"])
    fill(show, {"Season 1/Show.S01E01.mkv": 1, "Show.S01E01.mkv": 2, "a/Show.S01E02.mkv": 3, "b/Show.S01E02.mkv": 4})
    decision = plan_show(show)
    assert decision.reason == "Season 1/Show.S01E01.mkv already exists; Show.S01E01.mkv would replace it (and 1 more)"
    choices = decision.choices
    assert choices["moves"] == [{"from": "Show.S01E03.mkv", "to": "Season 1/Show.S01E03.mkv"}]
    question = choices["questions"][0]
    assert question["question"] == "Copies clash on 2 names. What should happen?"
    both, larger = (o["moves"] for o in question["options"])
    assert both == [
        {"from": "Show.S01E01.mkv", "to": "Season 1/Show.S01E01_1.mkv"},
        {"from": "a/Show.S01E02.mkv", "to": "Season 1/Show.S01E02.mkv"},
        {"from": "b/Show.S01E02.mkv", "to": "Season 1/Show.S01E02_1.mkv"},
    ]
    assert larger == [
        {"from": "Season 1/Show.S01E01.mkv", "to": ".plex_trash/Season 1/Show.S01E01.mkv"},
        {"from": "Show.S01E01.mkv", "to": "Season 1/Show.S01E01.mkv"},
        {"from": "a/Show.S01E02.mkv", "to": ".plex_trash/a/Show.S01E02.mkv"},
        {"from": "b/Show.S01E02.mkv", "to": "Season 1/Show.S01E02.mkv"},
    ]


def test_moves_are_made_and_a_second_plan_is_ok(make_show):
    show = make_show("Show", ["Show.S01.GRP/Show.S01E01.mkv", "Show.S01.GRP/Show.S01E01.en.srt", "Show.S02E01.mkv"])
    apply_moves(plan_show(show))
    assert (show / "Season 1" / "Show.S01E01.mkv").is_file() and (show / "Season 1" / "Show.S01E01.en.srt").is_file()
    assert (show / "Season 2" / "Show.S02E01.mkv").is_file()
    assert (show / "Show.S01.GRP").is_dir()  # nothing is deleted
    assert plan_show(show).status == "ok"


def test_a_target_that_appears_before_the_move_is_never_written_over(make_show):
    show = make_show("Show", ["Show.S01E01.mkv", "Show.S01E02.mkv"])
    decision = plan_show(show)
    (show / "Season 1").mkdir()
    (show / "Season 1" / "Show.S01E02.mkv").write_text("keep")
    with pytest.raises(OSError) as err:
        apply_moves(decision)
    assert "1 of 2 files were moved" in str(err.value)
    assert (show / "Season 1" / "Show.S01E02.mkv").read_text() == "keep" and (show / "Show.S01E02.mkv").exists()


def test_the_move_itself_never_replaces_a_file(make_show, monkeypatch):
    import os

    from plex_library_tools import seasons

    show = make_show("Show", ["Show.S01E01.mkv"])
    decision = plan_show(show)
    real_link = os.link

    def racing_link(src, dst):  # another program writes the target between the check and the move
        open(dst, "w").write("keep")
        return real_link(src, dst)

    monkeypatch.setattr(seasons.os, "link", racing_link)
    with pytest.raises(OSError):
        apply_moves(decision)
    assert (show / "Season 1" / "Show.S01E01.mkv").read_text() == "keep" and (show / "Show.S01E01.mkv").exists()


def test_the_tool_removes_the_release_folders_its_moves_left_empty(make_show):
    from plex_library_tools.seasons import apply_seasons

    show = make_show("Show", [
        "Show.S01.GRP/Show.S01E01.mkv",
        "Show.S01.GRP/Subs/Show.S01E01/2_English.srt",
        "Show.S02.GRP/Show.S02E01.mkv",
        "Show.S02.GRP/release.nfo",
    ])
    apply_seasons(plan_show(show))
    assert (show / "Season 1" / "Show.S01E01.mkv").is_file()
    assert not (show / "Show.S01.GRP").exists()  # empty after the moves, Subs/ included
    assert (show / "Show.S02.GRP" / "release.nfo").is_file()  # a folder with a file left in it stays
    assert (show / "Season 2" / "Show.S02E01.mkv").is_file()


def test_a_season_folder_and_the_show_folder_are_never_removed(make_show, tmp_path):
    from plex_library_tools.seasons import apply_seasons

    show = make_show("Show", ["Season 5/Show.S01E01.mkv"])
    (show / "Season 2").mkdir()
    apply_seasons(plan_show(show))
    assert (show / "Season 1" / "Show.S01E01.mkv").is_file()
    assert not (show / "Season 5").exists()  # emptied by the move
    assert (show / "Season 2").is_dir()  # empty before the run: not ours to remove
    assert show.is_dir()


def test_folders_are_removed_relative_to_the_given_base(make_show):
    from plex_library_tools.seasons import apply_seasons

    show = make_show("Show", ["Show.S01.GRP/Show.S01E01.mkv"])
    library = show.parent
    apply_seasons(plan_show(show, library), library)
    assert not (show / "Show.S01.GRP").exists() and (show / "Season 1" / "Show.S01E01.mkv").is_file()
