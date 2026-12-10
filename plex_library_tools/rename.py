"""Rename a folder safely: never over an existing folder, never into another folder."""

from __future__ import annotations

import os
from pathlib import Path

try:
    import fcntl
except ImportError:  # pragma: no cover - Windows
    fcntl = None
try:
    import msvcrt
except ImportError:  # Linux and macOS
    msvcrt = None


class RenameError(Exception):
    pass


class LockedError(Exception):
    pass


def _same_folder(path: Path, target: Path) -> bool:
    """True when target is path itself under another case (a case-insensitive file system)."""
    try:
        return path.name.lower() == target.name.lower() and os.path.samefile(path, target)
    except OSError:
        return False


def rename_folder(path: Path, new_name: str) -> Path:
    path = Path(path)
    if not new_name or new_name in (".", "..") or "/" in new_name or "\0" in new_name or os.sep in new_name:
        raise RenameError(f"unsafe folder name {new_name!r}")
    if not path.is_dir():
        raise RenameError(f"{path.name} no longer exists")
    target = path.with_name(new_name)
    # os.rename replaces an empty folder on Linux, so check first; the race is accepted
    # (the tools hold a run lock, and nothing else creates show folders mid-run).
    if os.path.lexists(target) and not _same_folder(path, target):
        raise RenameError(f"{new_name} already exists")
    os.rename(path, target)
    return target


class RunLock:
    """One run at a time (cron and a manual run must not rename the same library together)."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.handle = None

    def __enter__(self) -> "RunLock":
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.handle = open(self.path, "a")
        try:
            if fcntl is not None:
                fcntl.flock(self.handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            elif msvcrt is not None:
                self.handle.seek(0)
                msvcrt.locking(self.handle.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            self.handle.close()
            self.handle = None
            raise LockedError(f"another run holds {self.path}") from None
        return self

    def __exit__(self, *exc) -> None:
        if self.handle is not None:
            if fcntl is not None:
                fcntl.flock(self.handle, fcntl.LOCK_UN)
            elif msvcrt is not None:
                self.handle.seek(0)
                msvcrt.locking(self.handle.fileno(), msvcrt.LK_UNLCK, 1)
            self.handle.close()
            self.handle = None
