import pytest

from plex_library_tools.seasons import apply_moves
from plex_library_tools.years import plan_library


@pytest.fixture
def movies(tmp_path):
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


def test_a_movie_folder_goes_into_its_year_folder(movies):
    decision = plan_library(movies("Saltmere (2021)/Saltmere.mkv"))[0]
    assert (decision.status, decision.proposed) == ("move", "2021")
    assert decision.moves == [{"from": "Saltmere (2021)", "to": "2021/Saltmere (2021)"}]


def test_the_last_year_in_the_name_counts(movies):
    decision = plan_library(movies("Movie (2001) Remastered (2020)/"))[0]
    assert decision.moves == [{"from": "Movie (2001) Remastered (2020)", "to": "2020/Movie (2001) Remastered (2020)"}]


@pytest.mark.parametrize("name", ["1915 (2019)/", "Neon Courier 2049 (2017)/", "Movie [2020]/"])
def test_years_in_the_title_are_not_the_year(movies, name):
    decision = plan_library(movies(name))[0]
    assert decision.moves[0]["to"].split("/")[0] == ("2019" if "1915" in name else "2017" if "2049" in name else "2020")


def test_year_folders_hidden_folders_and_files_are_not_listed(movies):
    assert plan_library(movies("2021/Saltmere (2021)/", ".plex_trash/", "Loose (2020).mkv", "notes.txt")) == []


def test_a_folder_with_no_year_stays(movies):
    decision = plan_library(movies("Some Movie/", "Bad Year (1800)/"))
    assert {d.folder: (d.status, d.reason) for d in decision} == {
        "Some Movie": ("ok", "no year in the name; it stays"),
        "Bad Year (1800)": ("ok", "no year in the name; it stays"),
    }


def test_a_target_that_exists_needs_you(movies):
    decision = plan_library(movies("2021/Saltmere (2021)/", "Saltmere (2021)/"))[0]
    assert decision.status == "needs_you" and decision.moves == []
    assert decision.reason == "2021/Saltmere (2021) already exists"


def test_a_year_name_taken_by_a_file_needs_you(movies):
    decision = plan_library(movies("2021", "Saltmere (2021)/"))[0]
    assert decision.status == "needs_you" and "2021 already exists and is not a folder" in decision.reason


def test_the_moves_are_made_and_a_second_plan_has_nothing_to_move(movies):
    root = movies("Saltmere (2021)/Saltmere.mkv", "Lowtide (2016)/", "2021/")
    for decision in plan_library(root):
        apply_moves(decision, root)
    assert (root / "2021" / "Saltmere (2021)" / "Saltmere.mkv").is_file() and (root / "2016" / "Lowtide (2016)").is_dir()
    assert plan_library(root) == []


def test_a_run_inside_a_year_folder_does_not_nest_year_folders(movies):
    root = movies("2021/Saltmere (2021)/", "2021/Wrong (2019)/") / "2021"
    decisions = by_folder(plan_library(root))
    assert decisions["Saltmere (2021)"].status == "ok" and decisions["Saltmere (2021)"].reason == "already in its year folder"
    wrong = decisions["Wrong (2019)"]
    assert wrong.status == "needs_you" and wrong.moves == [] and "in the year folder 2021" in wrong.reason


@pytest.mark.parametrize("name", ["Saltmere (2021]/", "Saltmere [2021)/"])
def test_brackets_that_do_not_match_are_not_a_year(movies, name):
    assert plan_library(movies(name))[0].reason == "no year in the name; it stays"


def test_an_invalid_last_year_leaves_the_valid_one(movies):
    assert plan_library(movies("Movie (2020) (1800)/"))[0].proposed == "2020"


def test_a_year_folder_name_is_four_ascii_digits_only(movies):
    names = {d.folder for d in plan_library(movies("２０２１/", "2021 Odyssey (2021)/"))}
    assert names == {"２０２１", "2021 Odyssey (2021)"}


def test_a_relative_path_still_never_nests_year_folders(movies, monkeypatch):
    root = movies("2021/Saltmere (2021)/")
    monkeypatch.chdir(root / "2021")
    assert plan_library(".")[0].reason == "already in its year folder"


def test_a_movie_named_like_a_year_is_listed_and_never_a_target(movies):
    root = movies("2011/2011.mkv", "Something (2011)/")
    decisions = by_folder(plan_library(root))
    assert decisions["2011"].status == "ok" and decisions["2011"].reason == "no year in the name; it stays"
    something = decisions["Something (2011)"]
    assert something.status == "needs_you" and something.moves == []
    assert something.reason == "2011 is a movie folder (it has videos), not a year folder"
