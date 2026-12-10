import pytest

from plex_library_tools.seasons import apply_moves
from plex_library_tools.shows import plan_library


@pytest.fixture
def library(tmp_path):
    def build(*names):
        for name in names:
            path = tmp_path / name
            if name.endswith("/"):
                path.mkdir(parents=True)
            else:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.touch()
        return tmp_path

    return build


def by_folder(decisions):
    return {d.folder: d for d in decisions}


def moved(decision):
    return {m["from"]: m["to"] for m in decision.moves}


def test_releases_with_the_same_title_go_into_one_new_show_folder(library):
    root = library("A.Trunk.in.the.Attic.S01/", "Flipping.Roommates.S01/", "Show.S01E01.mkv", "Show.S01E02.mkv", "Show.S02.1080p-GRP/")
    decisions = by_folder(plan_library(root))
    assert moved(decisions["A Trunk in the Attic"]) == {"A.Trunk.in.the.Attic.S01": "A Trunk in the Attic/A.Trunk.in.the.Attic.S01"}
    assert moved(decisions["Flipping Roommates"]) == {"Flipping.Roommates.S01": "Flipping Roommates/Flipping.Roommates.S01"}
    show = decisions["Show"]
    assert show.status == "move" and show.proposed == "Show" and show.reason == "3 releases"
    assert moved(show) == {
        "Show.S01E01.mkv": "Show/Show.S01E01.mkv",
        "Show.S01E02.mkv": "Show/Show.S01E02.mkv",
        "Show.S02.1080p-GRP": "Show/Show.S02.1080p-GRP",
    }


@pytest.mark.parametrize("name", ["Show - 1x02.mkv", "Show.Season.2.720p/", "[SubsPlease] Show - 05 (1080p) [ABCD1234].mkv", "Show.S01E01.en.srt"])
def test_each_kind_of_release_name_is_found(library, name):
    decisions = by_folder(plan_library(library(name)))
    assert list(decisions) == ["Show"] and decisions["Show"].status == "move"


def test_an_existing_show_folder_is_used_and_never_moves(library):
    root = library("Ashfall (2014)/", "Ashfall.S05E06.mkv", "Copper Creek/", "Saltmere (2021)/")
    decisions = plan_library(root)
    assert [d.folder for d in decisions] == ["Ashfall"]
    assert decisions[0].proposed == "Ashfall (2014)"
    assert moved(decisions[0]) == {"Ashfall.S05E06.mkv": "Ashfall (2014)/Ashfall.S05E06.mkv"}


def test_a_release_year_picks_the_folder_and_makes_a_new_one_when_none_has_it(library):
    root = library("Captain Meridian (1963)/", "Captain.Meridian.2005.S01/", "Tokaren.2024.S01E01.mkv")
    decisions = by_folder(plan_library(root))
    assert decisions["Captain Meridian"].proposed == "Captain Meridian (2005)"  # 1963 is another show
    assert decisions["Tokaren"].proposed == "Tokaren (2024)"


def test_the_folder_with_the_release_year_wins_over_one_without_a_year(library):
    root = library("Captain Meridian/", "Captain Meridian (2005)/", "Captain.Meridian.2005.S02/")
    assert plan_library(root)[0].proposed == "Captain Meridian (2005)"


def test_two_folders_that_fit_need_you(library):
    root = library("Captain Meridian (1963)/", "Captain Meridian (2005)/", "Captain.Meridian.S01E01.mkv")
    decision = plan_library(root)[0]
    assert decision.status == "needs_you" and decision.moves == []
    assert "Captain Meridian (1963)" in decision.reason and "Captain Meridian (2005)" in decision.reason


def test_releases_with_different_years_need_you(library):
    root = library("Show.2005.S01/", "Show.2019.S01/")
    decision = plan_library(root)[0]
    assert decision.status == "needs_you" and decision.moves == [] and "2005" in decision.reason and "2019" in decision.reason


def test_a_target_that_exists_needs_you(library):
    root = library("Ashfall (2014)/Ashfall.S05E06.mkv", "Ashfall.S05E06.mkv", "Ashfall.S05E07.mkv")
    decision = plan_library(root)[0]
    assert decision.status == "needs_you" and decision.moves == []
    assert "Ashfall (2014)/Ashfall.S05E06.mkv already exists" in decision.reason


def test_a_new_folder_name_taken_by_a_file_needs_you(library):
    root = library("Show", "Show.S01E01.mkv")  # a file named "Show" with no extension
    decision = plan_library(root)[0]
    assert decision.status == "needs_you" and "Show already exists" in decision.reason


def test_a_release_with_no_title_needs_you(library):
    decision = plan_library(library("S01E01.mkv"))[0]
    assert decision.status == "needs_you" and decision.folder == "S01E01.mkv" and "no show title" in decision.reason


def test_other_entries_are_left_alone(library):
    root = library(".dotfile.S01E01.mkv", "Show.S01.rar", "notes.txt", "Movie (2020)/")
    assert plan_library(root) == []


def test_the_moves_are_made_and_a_second_plan_has_nothing_to_move(library):
    root = library("Ashfall (2014)/", "Ashfall.S05E06.mkv", "Show.S01.GRP/Show.S01E01.mkv", "Show.S01E02.mkv")
    for decision in plan_library(root):
        apply_moves(decision, root)
    assert (root / "Ashfall (2014)" / "Ashfall.S05E06.mkv").is_file()
    assert (root / "Show" / "Show.S01.GRP" / "Show.S01E01.mkv").is_file()
    assert (root / "Show" / "Show.S01E02.mkv").is_file()
    assert plan_library(root) == []


def test_a_year_after_a_dash_is_not_an_episode_number(library):
    assert plan_library(library("Some Film - 2019/", "Other Film - 1999.mkv")) == []


def test_an_acronym_title_keeps_its_last_dot(library):
    assert plan_library(library("S.T.R.I.K.E.2017.S01/"))[0].proposed == "S.T.R.I.K.E. (2017)"


def test_a_folder_without_a_year_is_used_when_none_has_the_release_year(library):
    root = library("Captain Meridian/", "Captain Meridian (1963)/", "Captain.Meridian.2005.S01/")
    assert plan_library(root)[0].proposed == "Captain Meridian"


def test_a_four_digit_number_that_is_not_a_year_is_an_episode(library):
    assert plan_library(library("Show - 9999.mkv"))[0].proposed == "Show"


def test_the_most_common_spelling_names_the_new_folder(library):
    root = library("The.Show.S01E01.mkv", "The.Show.S01E02.mkv", "the show - 1x03.mkv")
    decision = plan_library(root)[0]
    assert decision.folder == "The Show" and decision.proposed == "The Show" and len(decision.moves) == 3
