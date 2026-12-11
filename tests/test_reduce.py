from dataclasses import replace

import pytest

from plex_library_tools.evidence.media import MediaFile
from plex_library_tools.reduce import (SOURCES, STEPS, Settings, censor_of, load_settings, load_workers, movie_folders, parse_prefer,
                                       plan_movie, plan_show, source_of)
from plex_library_tools.seasons import apply_moves

TV = Settings(language="en", prefer=("dub", "original+subs", "original"), rank_by="language")
ANIME = Settings(language="en", prefer=("original+subs", "original+burned", "dub"), rank_by="language")


def media(height=1080, duration=1400.0, codec="h264", hdr=False, audio=("en",), subtitles=(), size=100):
    return MediaFile(height=height, duration=duration, codec=codec, hdr=hdr, audio=audio, subtitles=subtitles, size=size)


@pytest.fixture
def lib(tmp_path):
    """Files and what ffprobe reads from them: lib({"Show/a.mkv": media(...), "Show/a.en.srt": None})."""
    infos = {}

    def build(files):
        for rel, info in files.items():
            path = tmp_path / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch()
            infos[path] = info
        return tmp_path

    build.probe = lambda path: infos.get(path)
    return build


def show(lib, files, settings=TV):
    root = lib(files)
    return plan_show(root / "Show", root, root / ".plex_trash", settings, lib.probe)


def moved(decision):
    return {m["from"]: m["to"] for m in decision.moves}


def test_the_dub_wins_for_tv_and_the_loser_goes_to_the_trash_with_its_subtitles(lib):
    decision = show(lib, {
        "Show/Show.S01E01.720p.mkv": media(height=720, audio=("en",)),
        "Show/Season 1/Show.S01E01.1080p.mkv": media(height=1080, audio=("ja",), subtitles=("en",)),
        "Show/Season 1/Show.S01E01.1080p.en.srt": None,
    })
    assert decision.status == "move" and decision.proposed is None
    assert moved(decision) == {
        "Show/Season 1/Show.S01E01.1080p.mkv": ".plex_trash/Show/Season 1/Show.S01E01.1080p.mkv",
        "Show/Season 1/Show.S01E01.1080p.en.srt": ".plex_trash/Show/Season 1/Show.S01E01.1080p.en.srt",
    }
    assert decision.reason == "1 duplicate -> .plex_trash"
    assert decision.skipped == [{"file": "Show/Show.S01E01.720p.mkv", "reason": "kept S01E01 720p dub; trash 1080p original+subs"}]


def test_rank_by_resolution_flips_the_result(lib):
    settings = Settings(language="en", prefer=TV.prefer, rank_by="resolution")
    decision = show(lib, {
        "Show/Show.S01E01.720p.mkv": media(height=720, audio=("en",)),
        "Show/Show.S01E01.1080p.mkv": media(height=1080, audio=("ja",)),
    }, settings)
    assert list(moved(decision)) == ["Show/Show.S01E01.720p.mkv"]


def test_anime_prefers_the_original_with_subtitles(lib):
    decision = show(lib, {
        "Show/Show - S01E05 [Dub].mkv": media(audio=("en",)),
        "Show/Show - S01E05.mkv": media(audio=("ja",), subtitles=("en",)),
        "Show/Show - S01E05 HardSub.mkv": media(audio=("ja",)),
    }, ANIME)
    assert set(moved(decision)) == {"Show/Show - S01E05 [Dub].mkv", "Show/Show - S01E05 HardSub.mkv"}


def test_a_sidecar_subtitle_in_your_language_counts(lib):
    decision = show(lib, {
        "Show/Show.S01E01.a.mkv": media(audio=("ja",)),
        "Show/Show.S01E01.b.mkv": media(audio=("ja",)),
        "Show/Show.S01E01.b.eng.srt": None,
    }, ANIME)
    assert list(moved(decision)) == ["Show/Show.S01E01.a.mkv"]


def test_burned_subtitles_come_from_the_name(lib):
    decision = show(lib, {
        "Show/Show.S01E01.HC.mkv": media(audio=("ja",)),
        "Show/Show.S01E01.mkv": media(audio=("ja",)),
    }, ANIME)
    assert list(moved(decision)) == ["Show/Show.S01E01.mkv"]


def test_a_dual_audio_copy_counts_as_its_best_kind(lib):
    decision = show(lib, {
        "Show/Show.S01E01.dual.mkv": media(height=720, audio=("ja", "en")),
        "Show/Show.S01E01.mkv": media(height=1080, audio=("ja",)),
    })
    assert list(moved(decision)) == ["Show/Show.S01E01.mkv"]


def test_a_show_in_your_language_is_decided_by_resolution_then_hdr_codec_and_size(lib):
    decision = show(lib, {
        "Show/Show.S01E01.720p.mkv": media(height=720),
        "Show/Show.S01E01.1080p.mkv": media(height=1080),
        "Show/Show.S01E02.a.mkv": media(hdr=True),
        "Show/Show.S01E02.b.mkv": media(codec="hevc"),
        "Show/Show.S01E03.a.mkv": media(codec="hevc"),
        "Show/Show.S01E03.b.mkv": media(codec="h264", size=500),
        "Show/Show.S01E04.a.mkv": media(size=100),
        "Show/Show.S01E04.b.mkv": media(size=200),
    })
    assert set(moved(decision)) == {"Show/Show.S01E01.720p.mkv", "Show/Show.S01E02.b.mkv", "Show/Show.S01E03.b.mkv", "Show/Show.S01E04.a.mkv"}
    assert decision.reason == "4 duplicates -> .plex_trash"


def test_a_short_copy_always_loses(lib):
    decision = show(lib, {
        "Show/Show.S01E01.2160p.mkv": media(height=2160, duration=600.0),
        "Show/Show.S01E01.720p.mkv": media(height=720, duration=1400.0),
    })
    assert list(moved(decision)) == ["Show/Show.S01E01.2160p.mkv"]


@pytest.mark.parametrize("files,reason", [
    ({"Show/Show.S01E01.a.mkv": media(), "Show/Show.S01E01.b.mkv": None}, "S01E01: Show/Show.S01E01.b.mkv could not be read with ffprobe"),
    ({"Show/Show.S01E01.a.mkv": media(audio=("ja",)), "Show/Show.S01E01.b.mkv": media(audio=(None,))},
     "S01E01: the audio language of Show/Show.S01E01.b.mkv is not known"),
    ({"Show/Show.S01E01E02.mkv": media(), "Show/Show.S01E01.mkv": media(), "Show/Show.S01E02.mkv": media()},
     "S01E01-E02: a multi-episode file overlaps single episodes"),
])
def test_what_cannot_be_decided_needs_you_and_nothing_moves(lib, files, reason):
    decision = show(lib, dict(files, **{"Show/Show.S01E05.a.mkv": media(height=720), "Show/Show.S01E05.b.mkv": media()}))
    assert decision.status == "needs_you" and decision.moves == []
    assert decision.reason.startswith(reason)


def test_an_unknown_language_does_not_matter_when_resolution_decides_first(lib):
    settings = Settings(language="en", prefer=TV.prefer, rank_by="resolution")
    decision = show(lib, {"Show/Show.S01E01.a.mkv": media(height=720, audio=("ja",)), "Show/Show.S01E01.b.mkv": media(audio=(None,))}, settings)
    assert list(moved(decision)) == ["Show/Show.S01E01.a.mkv"]


def test_samples_and_extras_are_not_duplicates(lib):
    decision = show(lib, {
        "Show/Show.S01E01.mkv": media(),
        "Show/Show.S01E01-sample.mkv": media(),
        "Show/Sample/Show.S01E01.mkv": media(),
        "Show/Featurettes/Show.S01E01.mkv": media(),
        "Show/.plex_trash/Show.S01E01.mkv": media(),
    })
    assert (decision.status, decision.reason) == ("ok", "no duplicates")


def test_a_trash_target_that_exists_needs_you(lib):
    decision = show(lib, {
        "Show/Show.S01E01.720p.mkv": media(height=720),
        "Show/Show.S01E01.1080p.mkv": media(),
        ".plex_trash/Show/Show.S01E01.720p.mkv": None,
    })
    assert decision.status == "needs_you" and decision.moves == []
    assert "already exists" in decision.reason


def test_the_moves_are_made_and_a_second_plan_has_no_duplicates(lib):
    root = lib({"Show/Show.S01E01.720p.mkv": media(height=720), "Show/Season 1/Show.S01E01.1080p.mkv": media()})
    apply_moves(plan_show(root / "Show", root, root / ".plex_trash", TV, lib.probe), root)
    assert (root / ".plex_trash" / "Show" / "Show.S01E01.720p.mkv").is_file()
    assert (root / "Show" / "Season 1" / "Show.S01E01.1080p.mkv").is_file()
    assert plan_show(root / "Show", root, root / ".plex_trash", TV, lib.probe).status == "ok"


# Movies


def movie(lib, files, settings=TV):
    root = lib(files)
    return plan_movie(root / "Movie (2020)", root, root / ".plex_trash", settings, lib.probe)


def test_two_copies_of_a_movie_are_duplicates(lib):
    decision = movie(lib, {"Movie (2020)/Movie.2020.720p.mkv": media(height=720), "Movie (2020)/Movie.2020.1080p.mkv": media()})
    assert moved(decision) == {"Movie (2020)/Movie.2020.720p.mkv": ".plex_trash/Movie (2020)/Movie.2020.720p.mkv"}
    assert decision.skipped == [{"file": "Movie (2020)/Movie.2020.1080p.mkv", "reason": "kept 1080p original; trash 720p original"}]


@pytest.mark.parametrize("files", [
    {"Movie (2020)/Movie.2020.cd1.mkv": media(), "Movie (2020)/Movie.2020.cd2.mkv": media()},
    {"Movie (2020)/Movie.2020.part1.mkv": media(), "Movie (2020)/Movie.2020.part2.mkv": media()},
    {"Movie (2020)/Movie (2020) {edition-Extended}.mkv": media(), "Movie (2020)/Movie (2020).mkv": media()},
    {"Movie (2020)/Movie.2020.Directors.Cut.mkv": media(), "Movie (2020)/Movie.2020.Theatrical.mkv": media()},
    {"Movie (2020)/Movie.2020.mkv": media(), "Movie (2020)/Trailers/Movie.2020.mkv": media(), "Movie (2020)/Movie.2020-sample.mkv": media()},
])
def test_parts_editions_extras_and_samples_are_not_duplicates(lib, files):
    assert movie(lib, files).status == "ok"


def test_copies_of_the_same_edition_are_duplicates(lib):
    decision = movie(lib, {
        "Movie (2020)/Movie.2020.Extended.720p.mkv": media(height=720),
        "Movie (2020)/Movie.2020.Extended.1080p.mkv": media(),
        "Movie (2020)/Movie.2020.Theatrical.mkv": media(height=480),
    })
    assert list(moved(decision)) == ["Movie (2020)/Movie.2020.Extended.720p.mkv"]


def test_movie_folders_are_found_inside_year_folders(tmp_path):
    for rel in ("2020/Movie (2020)/m.mkv", "Other (2019)/o.mkv", ".plex_trash/Stale (2001)/x.mkv"):
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).touch()
    assert [p.relative_to(tmp_path).as_posix() for p in movie_folders(tmp_path)] == ["2020/Movie (2020)", "Other (2019)"]


def test_a_single_movie_folder_is_its_own_list(tmp_path):
    (tmp_path / "m.mkv").touch()
    assert movie_folders(tmp_path) == [tmp_path]


# Settings


def test_parse_prefer():
    assert parse_prefer(" dub, original+subs ,original ") == ("dub", "original+subs", "original")


@pytest.mark.parametrize("text", ["", "dub,sub", "dub,dub", "original+subs,,dub"])
def test_a_bad_prefer_order_is_an_error(text):
    with pytest.raises(ValueError):
        parse_prefer(text)


def test_settings_come_from_the_flag_then_the_environment_then_the_files(tmp_path):
    env_file = tmp_path / ".env"
    env_file.write_text("PLT_REDUCE_ANIME=dub\nPLT_REDUCE_RANK_BY=resolution\nPLT_LANGUAGE=de\n")
    from_file = load_settings("anime", env={}, files=[env_file])
    assert from_file == Settings(language="de", prefer=("dub",), rank_by="resolution")
    from_env = load_settings("anime", env={"PLT_REDUCE_ANIME": "original,dub", "PLT_LANGUAGE": "fr"}, files=[env_file])
    assert from_env.prefer == ("original", "dub") and from_env.language == "fr"
    from_flag = load_settings("anime", prefer="original+burned", rank_by="language", language="ja", env={"PLT_REDUCE_ANIME": "dub"}, files=[env_file])
    assert from_flag == Settings(language="ja", prefer=("original+burned",), rank_by="language")


def test_the_defaults(tmp_path):
    assert load_settings("tv", env={}, files=[]) == TV
    assert load_settings("anime", env={}, files=[]) == ANIME
    assert load_settings("movies", env={}, files=[]).prefer == TV.prefer


@pytest.mark.parametrize("kwargs", [{"rank_by": "size"}, {"prefer": "best"}, {"language": "english"}])
def test_bad_settings_are_errors(kwargs):
    with pytest.raises(ValueError):
        load_settings("tv", env={}, files=[], **kwargs)


# Review fixes


def test_one_loose_video_in_a_movie_library_root_does_not_make_the_library_one_movie(tmp_path):
    for rel in ("Loose (2019).mkv", "Movie (2020)/m.mkv", "Other (2021)/o.mkv", "2020/Third (2020)/t.mkv"):
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).touch()
    assert [p.relative_to(tmp_path).as_posix() for p in movie_folders(tmp_path)] == ["2020/Third (2020)", "Movie (2020)", "Other (2021)"]


def test_a_movie_folder_is_not_walked_into_other_movie_folders(lib):
    decision = movie(lib, {"Movie (2020)/Movie.2020.mkv": media(), "Movie (2020)/Old/Movie.2020.720p.mkv": media(height=720)})
    assert decision.status == "ok"


def test_different_movies_in_one_folder_are_not_copies(lib):
    root = lib({"Owlman/Owlman Rises (2005).mkv": media(), "Owlman/The Night Warden (2008).mkv": media(height=720)})
    assert plan_movie(root / "Owlman", root, root / ".plex_trash", TV, lib.probe).status == "ok"


def test_copies_with_different_release_tags_are_still_copies(lib):
    decision = movie(lib, {"Movie (2020)/Movie.2020.1080p.BluRay.x264-GRP.mkv": media(), "Movie (2020)/Movie (2020) [720p] WEB.mkv": media(height=720)})
    assert list(moved(decision)) == ["Movie (2020)/Movie (2020) [720p] WEB.mkv"]


def test_parts_of_an_episode_are_not_copies(lib):
    decision = show(lib, {"Show/Show.S01E01.cd1.mkv": media(), "Show/Show.S01E01.cd2.mkv": media(height=720)})
    assert decision.status == "ok"


def test_copies_of_the_same_part_are_copies(lib):
    decision = show(lib, {"Show/Show.S01E01.cd1.720p.mkv": media(height=720), "Show/Show.S01E01.cd1.1080p.mkv": media()})
    assert list(moved(decision)) == ["Show/Show.S01E01.cd1.720p.mkv"]


def test_a_visible_trash_folder_inside_the_show_is_never_scanned(lib):
    root = lib({"Show/Show.S01E01.mkv": media(), "Show/trash/Show/Show.S01E01.mkv": media(height=720)})
    assert plan_show(root / "Show", root, root / "Show" / "trash", TV, lib.probe).status == "ok"


@pytest.mark.parametrize("duration", ['"0.000000"', '"-1"', '"nan"', '"inf"'])
def test_a_length_that_is_not_a_real_length_is_unreadable(tmp_path, duration):
    from plex_library_tools.evidence.media import probe_file

    video = tmp_path / "a.mkv"
    video.touch()
    output = '{"streams": [{"codec_type": "video", "height": 720}], "format": {"duration": ' + duration + "}}"
    assert probe_file(video, runner=lambda p: output) is None


def test_subtitles_in_a_folder_named_after_the_video_go_with_it(lib):
    decision = show(lib, {
        "Show/Show.S01E01.720p.mkv": media(height=720),
        "Show/Show.S01E01.1080p.mkv": media(),
        "Show/Subs/Show.S01E01.720p/2_English.srt": None,
    })
    assert moved(decision)["Show/Subs/Show.S01E01.720p/2_English.srt"] == ".plex_trash/Show/Subs/Show.S01E01.720p/2_English.srt"


def test_hcsubs_is_burned_subtitles(lib):
    decision = show(lib, {"Show/Show.S01E01.HCSubs.mkv": media(audio=("ja",)), "Show/Show.S01E01.mkv": media(audio=("ja",))}, ANIME)
    assert list(moved(decision)) == ["Show/Show.S01E01.mkv"]


def test_anime_absolute_numbers_are_compared(lib):
    decision = show(lib, {"Show/[Group] Show - 05 [720p].mkv": media(height=720), "Show/[Other] Show - 05 (1080p).mkv": media(), "Show/[Group] Show - 06 [720p].mkv": media()}, ANIME)
    assert list(moved(decision)) == ["Show/[Group] Show - 05 [720p].mkv"]
    assert decision.skipped[0]["reason"].startswith("kept E05 1080p")


def test_an_unreadable_subfolder_is_an_error_not_no_duplicates(lib, monkeypatch):
    import os

    root = lib({"Show/Show.S01E01.mkv": media()})
    real = os.walk

    def walk(top, onerror=None, **kw):
        yield from real(top, onerror=onerror, **kw)
        onerror(PermissionError(13, "Permission denied", str(root / "Show" / "locked")))

    monkeypatch.setattr(os, "walk", walk)
    with pytest.raises(OSError):
        plan_show(root / "Show", root, root / ".plex_trash", TV, lib.probe)


CENSOR = ("uncensored", "untagged", "censored")


@pytest.mark.parametrize("name,tag", [
    ("Show.S01E01.UNCENSORED.1080p", "uncensored"), ("Show S01E01 [Unc] 1080p", "uncensored"), ("Show.S01E01.Decensored", "uncensored"),
    ("Show.S01E01.Censored.1080p", "censored"), ("Show.S01E01.1080p", "untagged"), ("Uncle.Show.S01E01", "untagged"),
    ("Season 1/Show_S01E01_uncensored", "uncensored"),
])
def test_the_censor_tag_comes_from_the_name(name, tag):
    assert censor_of(name) == tag


@pytest.mark.parametrize("name,source", [
    ("Show.S01E01.1080p.BluRay.x264", "bluray"), ("Show.S01E01.Blu-ray", "bluray"), ("Show.S01E01.BDRip", "bluray"),
    ("[Group] Show - 01 [BD 1080p]", "bluray"), ("Show.S01E01.1080p.WEB-DL", "web-dl"), ("Show_S01E01_WEB_1080p", "web-dl"),
    ("Show.S01E01.WEBRip", "webrip"), ("Show.S01E01.WEB-Rip", "webrip"), ("Show.S01E01.HDTV.x264", "hdtv"),
    ("Show.S01E01.1080p", None), ("Webster.S01E01", None),
])
def test_the_source_comes_from_the_name(name, source):
    assert source_of(name) == source


def test_the_new_rules_are_off_by_default():
    settings = load_settings("tv", env={}, files=[])
    assert settings.censor is None and settings.sources is None and settings.min_length == 0.9
    assert settings.rank_by == STEPS == ("language", "resolution", "censor", "source")
    assert Settings(rank_by="resolution").rank_by == ("resolution", "language", "censor", "source")


def test_uncensored_beats_censored_only_when_the_order_is_set(lib):
    files = {"Show/Show.S01E01.Censored.720p.mkv": media(height=720), "Show/Show.S01E01.Uncensored.720p.mkv": media(height=720)}
    assert list(moved(show(lib, files))) == ["Show/Show.S01E01.Uncensored.720p.mkv"]  # off: equal, the shortest name stays
    assert list(moved(show(lib, files, replace(TV, censor=CENSOR)))) == ["Show/Show.S01E01.Censored.720p.mkv"]


def test_the_rank_order_decides_between_resolution_and_censor(lib):
    files = {"Show/Show.S01E01.Censored.1080p.mkv": media(height=1080), "Show/Show.S01E01.Uncensored.720p.mkv": media(height=720)}
    resolution_first = replace(TV, censor=CENSOR, rank_by="resolution,censor")
    assert list(moved(show(lib, files, resolution_first))) == ["Show/Show.S01E01.Uncensored.720p.mkv"]
    censor_first = replace(TV, censor=CENSOR, rank_by="censor,language,resolution")
    decision = show(lib, files, censor_first)
    assert list(moved(decision)) == ["Show/Show.S01E01.Censored.1080p.mkv"]
    assert decision.skipped[0]["reason"] == "kept S01E01 720p original uncensored; trash 1080p original censored"


def test_the_source_order_ranks_each_source(lib):
    best_first = ["BluRay", "WEB-DL", "WEBRip", "HDTV", "XviD"]  # XviD names no source: it ranks last
    files = {f"Show/Show.S01E01.{n}.mkv": media() for n in best_first}
    assert show(lib, files).skipped[0]["file"] == "Show/Show.S01E01.HDTV.mkv"  # off: equal, the shortest name stays
    decision = show(lib, files, replace(TV, sources=SOURCES))
    assert decision.skipped[0]["file"] == "Show/Show.S01E01.BluRay.mkv"
    for rel in files:
        (lib({}) / rel).unlink()
    for better, worse in zip(best_first, best_first[1:]):
        pair = {f"Show/Show.S01E02.{better}.mkv": media(), f"Show/Show.S01E02.{worse}.mkv": media()}
        assert list(moved(show(lib, pair, replace(TV, sources=SOURCES)))) == [f"Show/Show.S01E02.{worse}.mkv"], (better, worse)
        for rel in pair:
            (lib({}) / rel).unlink()


def test_a_source_left_out_of_the_order_ranks_after_the_listed_ones(lib):
    files = {"Show/Show.S01E01.BluRay.mkv": media(), "Show/Show.S01E01.WEBRip.mkv": media()}
    assert list(moved(show(lib, files, replace(TV, sources=("webrip",))))) == ["Show/Show.S01E01.BluRay.mkv"]


def test_min_length_zero_lets_a_short_copy_win(lib):
    files = {"Show/Show.S01E01.1080p.mkv": media(height=1080, duration=600.0), "Show/Show.S01E01.720p.mkv": media(height=720)}
    decision = show(lib, files)
    assert list(moved(decision)) == ["Show/Show.S01E01.1080p.mkv"]
    assert decision.skipped[0]["reason"] == "kept S01E01 720p original; trash 1080p original (short)"
    assert list(moved(show(lib, files, replace(TV, min_length=0.0)))) == ["Show/Show.S01E01.720p.mkv"]
    assert list(moved(show(lib, files, replace(TV, min_length=0.4)))) == ["Show/Show.S01E01.720p.mkv"]  # 600 of 1400 is 43%


def test_the_new_settings_load_and_a_per_library_key_wins(tmp_path):
    env_file = tmp_path / ".env"
    env_file.write_text("PLT_REDUCE_CENSOR=censored,uncensored\nPLT_REDUCE_ANIME_CENSOR=uncensored,untagged,censored\n")
    assert load_settings("anime", env={}, files=[env_file]).censor == CENSOR
    assert load_settings("tv", env={}, files=[env_file]).censor == ("censored", "uncensored")
    assert load_settings("anime", censor="off", env={}, files=[env_file]).censor is None  # the flag beats both
    env = {"PLT_REDUCE_SOURCES": "bluray,web-dl", "PLT_REDUCE_MIN_LENGTH": "0.5", "PLT_REDUCE_TV_RANK_BY": "resolution"}
    settings = load_settings("tv", env=env, files=[])
    assert settings.sources == ("bluray", "web-dl") and settings.min_length == 0.5
    assert settings.rank_by == ("resolution", "language", "censor", "source")
    assert load_settings("movies", env=env, files=[]).rank_by == STEPS  # PLT_REDUCE_TV_RANK_BY is for tv only
    assert load_settings("tv", min_length="0", env=env, files=[]).min_length == 0.0


@pytest.mark.parametrize("kwargs,name", [
    ({"censor": "nice"}, "PLT_REDUCE_CENSOR"), ({"censor": "uncensored,uncensored"}, "PLT_REDUCE_CENSOR"),
    ({"sources": "dvd"}, "PLT_REDUCE_SOURCES"), ({"min_length": "1.5"}, "PLT_REDUCE_MIN_LENGTH"),
    ({"min_length": "-0.1"}, "PLT_REDUCE_MIN_LENGTH"), ({"min_length": "most"}, "PLT_REDUCE_MIN_LENGTH"),
    ({"rank_by": "language,language"}, "PLT_REDUCE_RANK_BY"), ({"rank_by": "language,size"}, "PLT_REDUCE_RANK_BY"),
])
def test_bad_new_values_are_errors_that_name_the_setting(kwargs, name):
    with pytest.raises(ValueError, match=name):
        load_settings("tv", env={}, files=[], **kwargs)


def test_a_bad_per_library_value_names_its_own_key():
    with pytest.raises(ValueError, match="PLT_REDUCE_ANIME_SOURCES"):
        load_settings("anime", env={"PLT_REDUCE_ANIME_SOURCES": "vhs"}, files=[])


def test_workers():
    assert load_workers(env={}, files=[]) == 8
    assert load_workers("2", env={"PLT_WORKERS": "3"}, files=[]) == 2
    assert load_workers(env={"PLT_WORKERS": "3"}, files=[]) == 3
    for bad in ("0", "-1", "65", "many"):
        with pytest.raises(ValueError, match="PLT_WORKERS"):
            load_workers(bad, env={}, files=[])


def test_tags_in_the_show_folder_name_do_not_count(lib):
    root = lib({"Unc BluRay Show/Show.S01E01.Censored.WEBRip.mkv": media(), "Unc BluRay Show/Show.S01E01.HDTV.mkv": media()})
    settings = replace(TV, censor=CENSOR, sources=SOURCES)
    decision = plan_show(root / "Unc BluRay Show", root, root / ".plex_trash", settings, lib.probe)
    assert list(moved(decision)) == ["Unc BluRay Show/Show.S01E01.Censored.WEBRip.mkv"]  # untagged beats censored


def test_plan_library_reads_every_copy_first_and_reports_an_unreadable_folder(lib):
    from plex_library_tools.reduce import plan_library

    root = lib({"Show/Show.S01E01.720p.mkv": media(height=720), "Show/Show.S01E01.1080p.mkv": media()})
    seen = []

    class Recording:
        def __call__(self, path):
            return lib.probe(path)

        def prefetch(self, paths):
            seen.extend(paths)

    decisions = plan_library([root / "Show", root / "Missing"], "tv", root, root / ".plex_trash", TV, Recording())
    assert sorted(p.name for p in seen) == ["Show.S01E01.1080p.mkv", "Show.S01E01.720p.mkv"]
    assert [d.status for d in decisions] == ["move", "error"]


@pytest.mark.parametrize("name,tag,source", [
    ("The.Web.S01E01.1080p.mkv", "untagged", None), ("Unc.S01E01.1080p.mkv", "untagged", None),
    ("Unc.S01E01.1080p.WEB.Uncensored.mkv", "uncensored", "web-dl"), ("Web Show (2020) 1080p BluRay.mkv", "untagged", "bluray"),
    ("Season 1/The Web - S01E01 - Pilot.mkv", "untagged", None), ("Show.S01.1080p.WEB-DL/Show.S01E01.mkv", "untagged", "web-dl"),
    ("[Unc] Show - 01 [1080p].mkv", "untagged", None), ("[Group] Show - 01 [UNC][BD 1080p].mkv", "uncensored", "bluray"),
])
def test_tags_are_read_after_the_title(name, tag, source):
    assert (censor_of(name), source_of(name)) == (tag, source)


def test_rank_by_naming_a_step_that_is_off_is_an_error():
    for rank_by, name in (("censor", "--censor"), ("source,language", "--sources")):
        with pytest.raises(ValueError, match=name):
            load_settings("tv", rank_by=rank_by, env={}, files=[])
    assert load_settings("tv", rank_by="censor", censor="uncensored", env={}, files=[]).rank_by[0] == "censor"
    with pytest.raises(ValueError, match="PLT_REDUCE_CENSOR"):
        load_settings("tv", env={"PLT_REDUCE_RANK_BY": "censor"}, files=[])


@pytest.mark.parametrize("kwargs", [{"censor": ""}, {"sources": " "}, {"min_length": ""}, {"rank_by": ""}])
def test_an_empty_flag_is_an_error_not_unset(kwargs):
    with pytest.raises(ValueError):
        load_settings("tv", env={"PLT_REDUCE_CENSOR": "uncensored"}, files=[], **kwargs)


def test_parts_of_a_movie_are_ok(lib):
    root = lib({"Movie (2020)/Movie.2020.cd1.mkv": media(), "Movie (2020)/Movie.2020.cd2.mkv": media()})
    decision = plan_movie(root / "Movie (2020)", root, root / ".plex_trash", TV, lib.probe)
    assert (decision.status, decision.reason) == ("ok", "the videos are parts of one movie")


def test_copies_that_tie_keep_the_shortest_name(lib):
    decision = show(lib, {"Show/Show.S01E01.1.mkv": media(), "Show/Show.S01E01.mkv": media(), "Show/Show.S01E01.b.mkv": media(height=720)})
    assert decision.status == "move"
    assert decision.skipped[0]["file"] == "Show/Show.S01E01.mkv"
    assert sorted(moved(decision)) == ["Show/Show.S01E01.1.mkv", "Show/Show.S01E01.b.mkv"]


def test_a_problem_with_nothing_to_choose_offers_no_review(lib):
    files = {"Show/Show.S01E01E02.mkv": media(), "Show/Show.S01E01.mkv": media(), "Show/Show.S01E02.mkv": media(),
             "Show/Show.S01E05.a.mkv": media(audio=("ja",)), "Show/Show.S01E05.b.mkv": media(audio=(None,))}
    decision = show(lib, files)
    assert decision.status == "needs_you" and decision.choices is None


def test_a_language_problem_offers_each_copy(lib):
    decision = show(lib, {"Show/Show.S01E05.a.mkv": media(audio=("ja",)), "Show/Show.S01E05.b.mkv": media(audio=(None,)),
                          "Show/Show.S01E06.720p.mkv": media(height=720), "Show/Show.S01E06.mkv": media()})
    assert decision.status == "needs_you"
    assert decision.choices["moves"] == [{"from": "Show/Show.S01E06.720p.mkv", "to": ".plex_trash/Show/Show.S01E06.720p.mkv"}]
    question = decision.choices["questions"][0]
    assert question["question"] == "S01E05: the audio language of Show/Show.S01E05.b.mkv is not known"
    assert [o["label"].split(" (")[0] for o in question["options"]] == ["keep Show.S01E05.a.mkv", "keep Show.S01E05.b.mkv"]
    assert question["options"][0]["moves"] == [{"from": "Show/Show.S01E05.b.mkv", "to": ".plex_trash/Show/Show.S01E05.b.mkv"}]
