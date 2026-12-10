import pytest

from plex_library_tools.extras import apply_extras, extra_kind, movie_targets, plan_movie
from plex_library_tools.models import Decision


@pytest.fixture
def lib(tmp_path):
    """Files with sizes in bytes (the length when there is no ffprobe): lib({"Movie (2020)/m.mkv": 1000})."""

    def build(files):
        for rel, size in files.items():
            path = tmp_path / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"x" * size)
        return tmp_path

    return build


def plan(root, name="Movie (2020)", measure=None):
    return plan_movie(root / name, root, measure)


def moved(decision):
    return {m["from"]: m["to"] for m in decision.moves}


MOVIE = {"Movie (2020)/Movie (2020).mkv": 10_000}


@pytest.mark.parametrize("folder", ["Extras", "Bonus", "Special Features", "bonus features", "EXTRA", "Bonus_Material", "Featurette"])
def test_extras_folders_go_to_plex_folders_with_their_subtitles(lib, folder):
    root = lib({**MOVIE, f"Movie (2020)/{folder}/Official Trailer.mkv": 100, f"Movie (2020)/{folder}/Official Trailer.en.srt": 1,
                f"Movie (2020)/{folder}/Making Of.mkv": 100, f"Movie (2020)/{folder}/Director Interview.mkv": 100,
                f"Movie (2020)/{folder}/Gag Reel.mkv": 100})
    decision = plan(root)
    assert decision.status == "move"
    assert moved(decision) == {
        f"Movie (2020)/{folder}/Official Trailer.mkv": "Movie (2020)/Trailers/Official Trailer.mkv",
        f"Movie (2020)/{folder}/Official Trailer.en.srt": "Movie (2020)/Trailers/Official Trailer.en.srt",
        f"Movie (2020)/{folder}/Making Of.mkv": "Movie (2020)/Behind The Scenes/Making Of.mkv",
        f"Movie (2020)/{folder}/Director Interview.mkv": "Movie (2020)/Interviews/Director Interview.mkv",
        f"Movie (2020)/{folder}/Gag Reel.mkv": "Movie (2020)/Other/Gag Reel.mkv",
    }
    assert decision.reason == "4 extras -> Behind The Scenes, Interviews, Other, Trailers"


@pytest.mark.parametrize("name,kind", [
    ("Official Trailer", "Trailers"), ("Teaser 2", "Trailers"), ("Deleted Scene - Kitchen", "Deleted Scenes"),
    ("Alternate Ending", "Deleted Scenes"), ("Behind the Scenes", "Behind The Scenes"), ("BTS Featurette", "Behind The Scenes"),
    ("Cast Interviews", "Interviews"), ("Featurette - Sets", "Featurettes"), ("A Documentary", "Featurettes"),
    ("Animated Short", "Shorts"), ("Opening Scene", "Scenes"), ("Gag Reel", None), ("Extended Cut", None), ("Director's Cut", None),
])
def test_the_kind_comes_from_keywords(name, kind):
    assert extra_kind(name) == kind


def test_loose_keyword_files_move_and_other_videos_stay(lib):
    root = lib({**MOVIE, "Movie (2020)/Movie.2020.Trailer.1080p.mkv": 100, "Movie (2020)/Movie (2020) - Deleted Scenes.mkv": 100,
                "Movie (2020)/Random Clip.mkv": 100, "Movie (2020)/Movie.2020.sample.mkv": 100})
    assert moved(plan(root)) == {
        "Movie (2020)/Movie.2020.Trailer.1080p.mkv": "Movie (2020)/Trailers/Movie.2020.Trailer.1080p.mkv",
        "Movie (2020)/Movie (2020) - Deleted Scenes.mkv": "Movie (2020)/Deleted Scenes/Movie (2020) - Deleted Scenes.mkv",
    }


def test_a_keyword_in_the_movie_title_is_not_an_extra(lib):
    root = lib({"The Short Interview (2020)/The Short Interview (2020).mkv": 10_000,
                "The Short Interview (2020)/The.Short.Interview.2020.Teaser.mkv": 100})
    decision = plan(root, "The Short Interview (2020)")
    assert moved(decision) == {"The Short Interview (2020)/The.Short.Interview.2020.Teaser.mkv":
                               "The Short Interview (2020)/Trailers/The.Short.Interview.2020.Teaser.mkv"}


def test_parts_and_editions_are_never_extras(lib):
    root = lib({"Movie (2020)/Movie.2020.cd1.mkv": 10_000, "Movie (2020)/Movie.2020.cd2.mkv": 9_000,
                "Movie (2020)/Movie (2020) {edition-Extended Cut}.mkv": 11_000, "Movie (2020)/Movie.2020.Short.Version.Part2.mkv": 100})
    decision = plan(root)
    assert decision.status == "ok" and decision.moves == []


def test_files_already_laid_out_the_plex_way_are_ok(lib):
    root = lib({**MOVIE, "Movie (2020)/Trailers/Trailer.mkv": 100, "Movie (2020)/Featurettes/Sets.mkv": 100,
                "Movie (2020)/Movie (2020)-trailer.mkv": 100, "Movie (2020)/Movie (2020)-behindthescenes.mkv": 100})
    decision = plan(root)
    assert (decision.status, decision.reason) == ("ok", "the extras are already in Plex's folders")


def test_a_movie_with_no_extras_is_ok(lib):
    assert (plan(lib(MOVIE)).status, plan(lib(MOVIE)).reason) == ("ok", "no extras")


def test_a_plex_folder_spelled_another_way_is_renamed(lib):
    root = lib({**MOVIE, "Movie (2020)/BehindTheScenes/Sets.mkv": 100, "Movie (2020)/deleted_scenes/Kitchen.mkv": 100})
    assert moved(plan(root)) == {
        "Movie (2020)/BehindTheScenes/Sets.mkv": "Movie (2020)/Behind The Scenes/Sets.mkv",
        "Movie (2020)/deleted_scenes/Kitchen.mkv": "Movie (2020)/Deleted Scenes/Kitchen.mkv",
    }


def test_a_subfolder_name_in_an_extras_folder_gives_the_kind(lib):
    root = lib({**MOVIE, "Movie (2020)/Extras/Interviews/Director.mkv": 100})
    assert moved(plan(root)) == {"Movie (2020)/Extras/Interviews/Director.mkv": "Movie (2020)/Interviews/Director.mkv"}


def test_a_long_candidate_needs_you_and_nothing_moves(lib):
    root = lib({**MOVIE, "Movie (2020)/Extras/Trailer.mkv": 100, "Movie (2020)/Extras/Theatrical Trailer Cut.mkv": 6_000})
    decision = plan(root)
    assert decision.status == "needs_you" and decision.moves == []
    assert decision.reason == "Extras/Theatrical Trailer Cut.mkv is 60% as long as the movie; it may be the movie or another cut"


def test_the_length_comes_from_ffprobe_when_it_can_read_every_video(lib):
    root = lib({**MOVIE, "Movie (2020)/Extras/Trailer.mkv": 9_000})  # big file, short video
    lengths = {"Movie (2020).mkv": 7200.0, "Trailer.mkv": 120.0}
    assert plan(root, measure=lambda p: lengths[p.name]).status == "move"
    assert plan(root, measure=lambda p: None).status == "needs_you"  # ffprobe can't read one: sizes decide


def test_no_main_movie_needs_you(lib):
    root = lib({"Movie (2020)/Extras/Trailer.mkv": 100})
    decision = plan(root)
    assert (decision.status, decision.reason) == ("needs_you", "no movie file in the folder, so the extras have no movie to go with")


def test_a_target_that_exists_needs_you(lib):
    root = lib({**MOVIE, "Movie (2020)/Extras/Trailer.mkv": 100, "Movie (2020)/Trailers/Trailer.mkv": 100})
    decision = plan(root)
    assert decision.status == "needs_you" and decision.moves == []
    assert "Trailers/Trailer.mkv already exists" in decision.reason


def test_two_files_with_one_target_need_you(lib):
    root = lib({**MOVIE, "Movie (2020)/Extras/Trailer.mkv": 100, "Movie (2020)/Bonus/Trailer.mkv": 100})
    assert "two files would both be" in plan(root).reason


def test_apply_moves_the_files_and_removes_only_empty_extras_folders(lib):
    root = lib({**MOVIE, "Movie (2020)/Extras/Trailer.mkv": 100, "Movie (2020)/Bonus/Trailer 2.mkv": 100,
                "Movie (2020)/Bonus/notes.txt": 1})
    decision = plan(root)
    apply_extras(decision, root)
    assert (root / "Movie (2020)/Trailers/Trailer.mkv").is_file() and (root / "Movie (2020)/Trailers/Trailer 2.mkv").is_file()
    assert not (root / "Movie (2020)/Extras").exists()
    assert (root / "Movie (2020)/Bonus/notes.txt").is_file()  # not empty: it stays
    assert plan(root).status == "ok"  # a second run has nothing to do


def test_apply_never_writes_over_a_file(lib):
    root = lib({**MOVIE, "Movie (2020)/Extras/Trailer.mkv": 100})
    decision = plan(root)
    (root / "Movie (2020)/Trailers").mkdir()
    (root / "Movie (2020)/Trailers/Trailer.mkv").write_bytes(b"keep")
    with pytest.raises(OSError):
        apply_extras(decision, root)
    assert (root / "Movie (2020)/Trailers/Trailer.mkv").read_bytes() == b"keep"
    assert (root / "Movie (2020)/Extras/Trailer.mkv").is_file()


def test_movie_targets_finds_movie_folders_and_one_movie(lib):
    root = lib({**MOVIE, "2019/Other (2019)/Other (2019).mkv": 10, "Third (2021)/Third (2021).mkv": 10})
    assert [p.name for p in movie_targets(root)] == ["Other (2019)", "Movie (2020)", "Third (2021)"]  # library order: 2019/ first
    assert movie_targets(root / "Movie (2020)") == [root / "Movie (2020)"]


def test_a_decision_is_relative_to_the_library(lib):
    root = lib({**MOVIE, "Movie (2020)/Extras/Trailer.mkv": 100})
    decision = plan(root)
    assert isinstance(decision, Decision) and decision.folder == "Movie (2020)"


def test_the_movie_itself_is_never_a_candidate(lib):
    root = lib({"The Qwzx Interview (2014)/[GRP] The Qwzx Interview (2014).mkv": 10_000})
    assert plan(root, "The Qwzx Interview (2014)").status == "ok"
    root = lib({"Teaser Town (2014)/Teaser.Town.2014.1080p.mkv": 10_000, "Teaser Town (2014)/Teaser.Town.2014.Trailer.mkv": 100})
    assert moved(plan(root, "Teaser Town (2014)")) == {
        "Teaser Town (2014)/Teaser.Town.2014.Trailer.mkv": "Teaser Town (2014)/Trailers/Teaser.Town.2014.Trailer.mkv"}


def test_a_leading_group_tag_does_not_hide_the_title(lib):
    root = lib({"The Short (2020)/[GRP] The Short (2020).mkv": 10_000, "The Short (2020)/[GRP] The Short (2020) Trailer.mkv": 100})
    assert moved(plan(root, "The Short (2020)")) == {
        "The Short (2020)/[GRP] The Short (2020) Trailer.mkv": "The Short (2020)/Trailers/[GRP] The Short (2020) Trailer.mkv"}


def test_an_empty_movie_file_needs_you(lib):
    root = lib({"Movie (2020)/Movie (2020).mkv": 0, "Movie (2020)/Extras/Trailer.mkv": 100})
    decision = plan(root)
    assert (decision.status, decision.reason) == ("needs_you", "the movie's length can't be read, so a long extra can't be told from another cut")


@pytest.mark.parametrize("name,kind", [("Theatrical Trailer", "Trailers"), ("Extended Trailer", "Trailers"), ("Extended Scene", "Scenes")])
def test_an_edition_word_next_to_a_keyword_is_an_extra(name, kind):
    assert extra_kind(name) == kind


def test_a_loose_edition_trailer_moves(lib):
    root = lib({**MOVIE, "Movie (2020)/Movie.2020.Extended.Trailer.mkv": 100})
    assert list(moved(plan(root))) == ["Movie (2020)/Movie.2020.Extended.Trailer.mkv"]


def test_a_subtitle_goes_with_the_video_whose_name_fits_best(lib):
    root = lib({**MOVIE, "Movie (2020)/Extras/Clip.mkv": 100, "Movie (2020)/Extras/Clip.Deleted Scene.mkv": 100,
                "Movie (2020)/Extras/Clip.Deleted Scene.en.srt": 1, "Movie (2020)/Extras/Clip.en.srt": 1})
    assert moved(plan(root)) == {
        "Movie (2020)/Extras/Clip.mkv": "Movie (2020)/Other/Clip.mkv",
        "Movie (2020)/Extras/Clip.en.srt": "Movie (2020)/Other/Clip.en.srt",
        "Movie (2020)/Extras/Clip.Deleted Scene.mkv": "Movie (2020)/Deleted Scenes/Clip.Deleted Scene.mkv",
        "Movie (2020)/Extras/Clip.Deleted Scene.en.srt": "Movie (2020)/Deleted Scenes/Clip.Deleted Scene.en.srt",
    }


def test_parts_and_editions_in_an_extras_folder_stay(lib):
    root = lib({**MOVIE, "Movie (2020)/Extras/Movie.2020.cd2.mkv": 100, "Movie (2020)/Bonus/Movie {edition-Extended Cut}.mkv": 100})
    assert plan(root).moves == []


def test_a_file_where_a_plex_folder_should_be_needs_you(lib):
    root = lib({**MOVIE, "Movie (2020)/Extras/Trailer.mkv": 100, "Movie (2020)/Trailers": 1})
    decision = plan(root)
    assert decision.status == "needs_you" and "Trailers is a file" in decision.reason


def test_a_library_with_a_stray_loose_video_is_still_a_library(lib):
    root = lib({**MOVIE, "Stray Clip.mkv": 10})
    assert movie_targets(root) == [root / "Movie (2020)"]


def test_a_movie_folder_with_only_extras_is_one_movie(lib):
    root = lib({"Movie (2020)/Extras/Trailer.mkv": 100})
    assert movie_targets(root / "Movie (2020)") == [root / "Movie (2020)"]
    assert movie_targets(root) == [root / "Movie (2020)"]
