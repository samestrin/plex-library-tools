import json

import pytest

from plex_library_tools.overrides import Overrides, OverridesError, check_target


def store(tmp_path, tool="plex_correct_tv_dirs"):
    return Overrides(tmp_path / "config" / "overrides.json", tool)


def test_a_missing_file_has_no_overrides(tmp_path):
    assert store(tmp_path).items() == [] and store(tmp_path).get("Show") is None


def test_set_get_delete_with_case_insensitive_folder_names(tmp_path):
    s = store(tmp_path)
    s.set("Kougeki no Kyoshin", "Siege of Colossi (2013)")
    again = store(tmp_path)  # read back from the file
    assert again.get("KOUGEKI NO KYOSHIN") == "Siege of Colossi (2013)"
    assert again.items() == [("kougeki no kyoshin", "Siege of Colossi (2013)")]
    assert again.delete("Kougeki No Kyoshin") is True and again.delete("Kougeki no Kyoshin") is False
    assert store(tmp_path).get("Kougeki no Kyoshin") is None


def test_each_tool_has_its_own_section(tmp_path):
    store(tmp_path, "plex_correct_anime_dirs").set("Ginkaze", "Ginkaze (2006)")
    store(tmp_path, "plex_correct_tv_dirs").set("Office", "Cubicle Fernwick (US) (2005)")
    data = json.loads((tmp_path / "config" / "overrides.json").read_text())
    assert data == {"plex_correct_anime_dirs": {"ginkaze": "Ginkaze (2006)"}, "plex_correct_tv_dirs": {"office": "Cubicle Fernwick (US) (2005)"}}
    assert store(tmp_path).get("Ginkaze") is None


def test_a_broken_file_is_reported_and_never_overwritten(tmp_path):
    path = tmp_path / "config" / "overrides.json"
    path.parent.mkdir()
    path.write_text("{not json")
    with pytest.raises(OverridesError):
        store(tmp_path).get("Show")
    with pytest.raises(OverridesError):
        store(tmp_path).set("Show", "Show (2020)")
    assert path.read_text() == "{not json"


@pytest.mark.parametrize(
    "target",
    ["Siege of Colossi (2013)", "Cubicle Fernwick (US) (2005)", "S.T.R.I.K.E. (2017)", "Tōkaren (2024)",
     "Siege of Colossi", "Star Hat Workshop", "[Tsumiki no Ko]"],  # a title alone: the year comes from the evidence
)
def test_good_targets(target):
    assert check_target(target) is None


@pytest.mark.parametrize(
    "target,why",
    [("", "empty"), ("   ", "empty"), ("Show (1800)", "year"), ("XR/YT", "safe"), ("Show: Part", "safe"),
     ("Show  Two", "safe"), (" Show", "safe"), ("Show ", "safe"), ("XR/YT Story (2020)", "safe"),
     ("Show: Part (2020)", "safe"), ("  (2020)", "Title (YYYY)"), ("Show  (2020)", "safe"), (" Show (2020)", "safe")],
)
def test_bad_targets_say_why(target, why):
    assert why in check_target(target)


def test_a_failed_write_leaves_no_temp_file(tmp_path, monkeypatch):
    s = store(tmp_path)
    s.set("A", "A (2020)")

    def broken(*args, **kwargs):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr("plex_library_tools.overrides.os.replace", broken)
    with pytest.raises(OverridesError, match="No space left"):
        s.set("B", "B (2020)")
    assert sorted(p.name for p in (tmp_path / "config").iterdir()) == ["overrides.json", "overrides.json.lock"]  # no temp file
    assert store(tmp_path).get("B") is None


@pytest.mark.parametrize("content", ['["a list"]', '{"plex_correct_tv_dirs": "not a table"}', '{"plex_correct_tv_dirs": {"show": null}}', '{"plex_correct_tv_dirs": {"show": 123}}'])
def test_a_file_in_the_wrong_form_is_reported(tmp_path, content):
    path = tmp_path / "config" / "overrides.json"
    path.parent.mkdir()
    path.write_text(content)
    with pytest.raises(OverridesError, match="expected form"):
        store(tmp_path).items()


def test_an_unreadable_file_is_reported(tmp_path):
    (tmp_path / "config" / "overrides.json").mkdir(parents=True)  # a folder where the file should be
    with pytest.raises(OverridesError, match="cannot read"):
        store(tmp_path).get("Show")


def test_a_file_that_is_not_utf8_is_reported(tmp_path):
    path = tmp_path / "config" / "overrides.json"
    path.parent.mkdir()
    path.write_bytes(b'{"plex_correct_tv_dirs": {"canga\xe7o": "Canga\xe7o Novo (2023)"}}')
    with pytest.raises(OverridesError, match="cannot read"):
        store(tmp_path).get("Show")


def test_hand_written_keys_are_matched_without_case(tmp_path):
    path = tmp_path / "config" / "overrides.json"
    path.parent.mkdir()
    path.write_text('{"plex_correct_tv_dirs": {"  Captain Meridian ": "Captain Meridian (1963)"}}')
    assert store(tmp_path).get("captain meridian") == "Captain Meridian (1963)"
    assert store(tmp_path).items() == [("captain meridian", "Captain Meridian (1963)")]
    assert store(tmp_path).delete("Captain Meridian") is True and store(tmp_path).items() == []


def test_a_change_fails_cleanly_while_another_command_holds_the_lock(tmp_path):
    from plex_library_tools.rename import RunLock

    s = store(tmp_path)
    with RunLock(s.lock_path):
        with pytest.raises(OverridesError, match="another"):
            s.set("A", "A (2020)")
    s.set("A", "A (2020)")
    assert s.get("A") == "A (2020)"
