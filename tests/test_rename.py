import pytest

from plex_library_tools.rename import LockedError, RenameError, RunLock, rename_folder


def test_rename(tmp_path):
    old = tmp_path / "Tokaren"
    old.mkdir()
    (old / "S01E01.mkv").touch()
    new = rename_folder(old, "Tokaren (2024)")
    assert new == tmp_path / "Tokaren (2024)" and (new / "S01E01.mkv").exists() and not old.exists()


def test_an_existing_target_is_never_replaced(tmp_path):
    (tmp_path / "Tokaren").mkdir()
    (tmp_path / "Tokaren (2024)").mkdir()  # even an empty folder, which os.rename would replace on Linux
    with pytest.raises(RenameError, match="already exists"):
        rename_folder(tmp_path / "Tokaren", "Tokaren (2024)")
    assert (tmp_path / "Tokaren").exists()


@pytest.mark.parametrize("bad", ["", ".", "..", "a/b", "a\0b"])
def test_unsafe_names_are_refused(tmp_path, bad):
    (tmp_path / "Show").mkdir()
    with pytest.raises(RenameError):
        rename_folder(tmp_path / "Show", bad)


def test_missing_folder(tmp_path):
    with pytest.raises(RenameError, match="no longer exists"):
        rename_folder(tmp_path / "Vanishing Qwzx", "Vanishing Qwzx (2001)")


def test_run_lock_allows_one_run_at_a_time(tmp_path):
    path = tmp_path / "locks" / "run.lock"
    with RunLock(path):
        with pytest.raises(LockedError):
            with RunLock(path):
                pass
    with RunLock(path):
        pass  # free again


def test_windows_lock_is_used_when_there_is_no_fcntl(tmp_path, monkeypatch):
    import plex_library_tools.rename as rename_module

    calls = []

    class FakeMsvcrt:
        LK_NBLCK, LK_UNLCK = 2, 0

        @staticmethod
        def locking(fd, mode, size):
            calls.append(mode)
            if mode == 2 and calls.count(2) > 1 and 0 not in calls:
                raise OSError("locked")

    monkeypatch.setattr(rename_module, "fcntl", None)
    monkeypatch.setattr(rename_module, "msvcrt", FakeMsvcrt)
    path = tmp_path / "run.lock"
    with RunLock(path):
        with pytest.raises(LockedError):
            with RunLock(path):
                pass
    assert calls[-1] == 0  # released


def test_a_case_only_rename_works_on_any_file_system(tmp_path):
    old = tmp_path / "tokaren (2024)"
    old.mkdir()
    new = rename_folder(old, "Tokaren (2024)")
    assert [p.name for p in tmp_path.iterdir()] == ["Tokaren (2024)"] and new.name == "Tokaren (2024)"
