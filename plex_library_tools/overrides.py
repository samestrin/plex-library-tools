"""Overrides: a folder name you set by hand always wins over the databases.

They live in one JSON file, one section per tool, outside the cache, so
--clear-cache never removes them. Folder names are matched without case. A file
that can't be read is reported and never written over.
"""

from __future__ import annotations

import json
import os
import re
import tempfile
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

from .evidence.folder import valid_year
from .rename import LockedError, RunLock

TARGET_RE = re.compile(r"^(.+) \((\d{4})\)$")
UNSAFE_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def default_path() -> Path:
    return Path.home() / ".config" / "plex-library-tools" / "overrides.json"


class OverridesError(Exception):
    """The overrides file can't be read or written."""


def check_target(target: str) -> Optional[str]:
    """None for a good override; otherwise why it is not one.

    An override is a folder name `Title (YYYY)`, or a title alone: then the year
    comes from the evidence.
    """
    if not target.strip():
        return "the name is empty"
    match = TARGET_RE.match(target)
    if match:
        if not match.group(1).strip():
            return f"{target!r} is not a title or a folder name of the form Title (YYYY)"
        if not valid_year(int(match.group(2))):
            return f"{match.group(2)} is not a valid year"
    if UNSAFE_RE.search(target) or "  " in target or target != target.strip():
        return f"{target!r} is not a safe folder name (no / \\ : * ? \" < > |, no double spaces)"
    return None


def has_year(target: str) -> bool:
    """True for a full folder name `Title (YYYY)`; False for a title alone."""
    return TARGET_RE.match(target) is not None


class Overrides:
    def __init__(self, path: Optional[Path], tool: str):
        self.path = Path(path) if path is not None else default_path()
        self.tool = tool

    @staticmethod
    def key(folder: str) -> str:
        """Folder names are matched without case; for a path, its last part is the folder."""
        folder = folder.strip()
        if "/" in folder:
            folder = Path(folder.rstrip("/")).name
        return folder.strip().lower()

    def _load(self) -> Dict[str, Dict[str, str]]:
        try:
            text = self.path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return {}
        except (OSError, UnicodeError) as err:
            why = err.strerror if isinstance(err, OSError) and err.strerror else err
            raise OverridesError(f"cannot read the overrides file {self.path}: {why}") from err
        try:
            data = json.loads(text)
        except ValueError as err:
            raise OverridesError(f"the overrides file {self.path} is not valid JSON ({err}); fix or remove it") from err
        if not isinstance(data, dict) or not all(
            isinstance(section, dict) and all(isinstance(v, str) for v in section.values()) for section in data.values()
        ):
            raise OverridesError(f"the overrides file {self.path} is not in the expected form; fix or remove it")
        return data

    def _save(self, data: Dict[str, Dict[str, str]]) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            fd, tmp = tempfile.mkstemp(prefix=".overrides-", suffix=".json", dir=str(self.path.parent))
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as out:
                    json.dump(data, out, indent=2, ensure_ascii=False, sort_keys=True)
                    out.write("\n")
                os.replace(tmp, self.path)
            except BaseException:
                os.unlink(tmp)
                raise
        except OSError as err:
            raise OverridesError(f"cannot write the overrides file {self.path}: {err.strerror or err}") from err

    def get(self, folder: str) -> Optional[str]:
        return self.table().get(self.key(folder))

    def table(self) -> Dict[str, str]:
        """Every override of this tool, read once: lowercased folder name -> target."""
        return {self.key(k): v for k, v in self._load().get(self.tool, {}).items()}

    def items(self) -> List[Tuple[str, str]]:
        return sorted(self.table().items())

    @property
    def lock_path(self) -> Path:
        return self.path.with_name(self.path.name + ".lock")

    def _change(self, edit: Callable[[Dict[str, str]], bool]) -> bool:
        """Read, edit and write the file under a lock, so two commands can't drop each other's change."""
        try:
            with RunLock(self.lock_path):
                data = self._load()
                section = {self.key(k): v for k, v in data.get(self.tool, {}).items()}
                changed = edit(section)
                if changed:
                    data[self.tool] = section
                    self._save(data)
                return changed
        except LockedError as err:
            raise OverridesError(f"another command is changing the overrides ({err}); try again") from err

    def set(self, folder: str, target: str) -> None:
        self._change(lambda section: section.__setitem__(self.key(folder), target) or True)

    def delete(self, folder: str) -> bool:
        return self._change(lambda section: section.pop(self.key(folder), None) is not None)

    def add_new(self, entries: List[Tuple[str, str]]) -> Tuple[int, List[Tuple[str, str]]]:
        """Add overrides for folders that have none; an override already set is never replaced.

        Returns how many were added, and each skipped folder with the reason.
        """
        added, skipped = 0, []

        def edit(section: Dict[str, str]) -> bool:
            nonlocal added
            for folder, target in entries:
                key = self.key(folder)
                problem = check_target(target) if key else "the folder name is empty"
                if problem:
                    skipped.append((folder, problem))
                elif key in section:
                    if section[key] != target:
                        skipped.append((folder, f"already set to {section[key]!r}"))
                else:
                    section[key] = target
                    added += 1
            return added > 0

        self._change(edit)
        return added, skipped
