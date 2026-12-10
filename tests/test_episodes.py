from plex_library_tools.evidence.episodes import is_media_file, scan_episodes


def test_media_files_by_extension(tmp_path):
    assert is_media_file(tmp_path / "a.MKV")
    assert is_media_file(tmp_path / "a.mp4")
    assert not is_media_file(tmp_path / "a.srt")
    assert not is_media_file(tmp_path / "a.nfo")


def test_seasons_and_counts(make_show):
    # Acceptance criterion 4.
    show = make_show(
        "Show",
        [
            "Show.S04E10.mkv",
            "Season 2/Show - 2x01.mkv",
            "Season 2/Show - 2x02.mkv",
            "Season 2/Show - 2x02.srt",  # not a media file
            "Season 1/S01E01E02.mkv",  # double episode
            "Specials/Show S00E01.mkv",
        ],
    )
    ev = scan_episodes(show)
    assert ev.max_season == 4
    assert ev.counts == {0: 1, 1: 2, 2: 2, 4: 1}


def test_season_from_folder_when_file_has_only_an_episode_number(make_show):
    show = make_show("Show", ["Season 03/Show - 05.mkv", "S02/Show E07.mkv"])
    ev = scan_episodes(show)
    assert ev.counts == {2: 1, 3: 1}


def test_resolution_is_not_an_episode(make_show):
    show = make_show("Show", ["Show.1920x1080.mkv"])
    assert scan_episodes(show).counts == {}


def test_release_year(make_show):
    # Acceptance criterion 5.
    show = make_show("Tokaren", ["Tokaren.2024.S01E01.1080p.mkv", "Tokaren.2024.S01E02.mkv"])
    assert scan_episodes(show, title="Tokaren").release_years == {2024: 2}


def test_air_date_is_not_a_release_year(make_show):
    show = make_show("Show", ["Show.2021.03.04.mkv", "Show 2021-03-05.mkv"])
    assert scan_episodes(show, title="Show").release_years == {}


def test_year_in_the_title_is_not_a_release_year(make_show):
    show = make_show("1931", ["1931.S01E01.mkv", "1931.2022.S01E02.mkv"])
    assert scan_episodes(show, title="1931").release_years == {2022: 1}


def test_episode_titles_from_file_names(make_show):
    show = make_show(
        "Starhold Keldar",
        [
            "Starhold Keldar - S01E01 - 41.mkv",
            "Starhold Keldar - S01E02 - Drift [1080p].mkv",
            "Starhold.Keldar.S01E03.Harbor.Day.720p.HDTV.x264.mkv",
            "Starhold Keldar - S01E04.mkv",
        ],
    )
    titles = scan_episodes(show, title="Starhold Keldar").episode_titles
    assert titles == {(1, 1): ("41",), (1, 2): ("Drift",), (1, 3): ("Harbor Day",)}


def test_empty_and_missing_folders(tmp_path, make_show):
    empty = make_show("Empty")
    ev = scan_episodes(empty)
    assert (ev.max_season, ev.counts, ev.release_years, ev.episode_titles) == (None, {}, {}, {})
    assert scan_episodes(tmp_path / "missing").counts == {}


def test_specials_folder_without_season_in_the_name(make_show):
    show = make_show("Show", ["Specials/Show - 01.mkv", "Season 1/Show - 01.mkv"])
    assert scan_episodes(show).counts == {0: 1, 1: 1}


def test_day_first_air_date_and_impossible_years_are_not_release_years(make_show):
    show = make_show("Show", ["Show.04.03.2021.mkv", "Show.1850.S01E01.mkv", "Show.2099.S01E02.mkv"])
    assert scan_episodes(show, title="Show").release_years == {}


def test_files_in_other_folders_need_a_season_in_the_name(make_show):
    show = make_show("Show", ["Extras/Behind the Scenes - 01.mkv", "Extras/Show S01E05.mkv"])
    assert scan_episodes(show).counts == {1: 1}


def test_double_episodes_with_separators(make_show):
    show = make_show("Show", ["Show.S01E01-E02.mkv", "Show.S01E03.E04.mkv"])
    ev = scan_episodes(show, title="Show")
    assert ev.counts == {1: 4}
    assert ev.episode_titles == {}


def test_proper_and_repack_are_not_episode_titles(make_show):
    show = make_show("Show", ["Show.S01E06.PROPER.mkv", "Show.S01E07.REPACK.720p.mkv"])
    assert scan_episodes(show, title="Show").episode_titles == {}


def test_year_in_an_episode_title_is_not_a_release_year(make_show):
    show = make_show("Show", ["Show - S01E05 - 1984.mkv", "Show.2019.S01E06.Back.to.2020.mkv", "Show (2018) - Special.mkv"])
    assert scan_episodes(show, title="Show").release_years == {2019: 1, 2018: 1}


def test_episode_titles_with_only_an_episode_number(make_show):
    show = make_show("Lirien", ["Season 1/Lirien - 01 - The Journey.mkv", "Season 1/Lirien E02 Lumina.mkv"])
    assert scan_episodes(show, title="Lirien").episode_titles == {(1, 1): ("The Journey",), (1, 2): ("Lumina",)}


def test_every_distinct_episode_title_is_kept(make_show):
    show = make_show("Show", ["Show - S01E01 - Pilot.mkv", "Show - S01E01 - The Beginning.mkv", "Show.S01E01.Pilot.mp4"])
    assert scan_episodes(show, title="Show").episode_titles == {(1, 1): ("Pilot", "The Beginning")}


def test_episodes_without_a_season_are_counted_apart(make_show):
    show = make_show("Lirien", ["[SubsPlease] Hakuchou no Lirien - 01 (1080p).mkv", "[SubsPlease] Hakuchou no Lirien - 02 (1080p).mkv",
                                 "[SubsPlease] Hakuchou no Lirien - 02 (1080p) v2.mkv", "Season 1/Lirien - S01E05.mkv"])
    evidence = scan_episodes(show, "Hakuchou no Lirien")
    assert evidence.counts == {1: 1} and evidence.unseasoned == 2


def test_episode_numbers_are_kept_per_season(make_show):
    # The same episode named two ways is one episode: the numbers, not just the counts, are kept.
    show = make_show("Lirien", ["Lirien - S01E01.mkv", "Lirien - S01E02.mkv", "[SubsPlease] Hakuchou no Lirien - 01 (1080p).mkv"])
    evidence = scan_episodes(show, "Hakuchou no Lirien")
    assert evidence.numbers == {1: frozenset({1, 2})} and evidence.unseasoned_numbers == frozenset({1})
