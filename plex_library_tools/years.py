"""plex_make_movie_years' rules: move each movie folder into a folder named after its year.

`Saltmere (2021)` goes to `2021/Saltmere (2021)`. The year is the last `(YYYY)` or `[YYYY]` in
the name, so `Movie (2001) Remastered (2020)` goes to `2020/`. Nothing is written over.
"""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import List, Optional

from .evidence.episodes import is_media_file
from .evidence.folder import valid_year
from .models import Decision

YEAR_RE = re.compile(r"\(([0-9]{4})\)|\[([0-9]{4})\]")
YEAR_FOLDER_RE = re.compile(r"[0-9]{4}")  # used with fullmatch: four ASCII digits, nothing else


def year_of(name: str) -> Optional[int]:
    """The last valid bracketed year in a folder name, or None."""
    years = [int(y) for m in YEAR_RE.finditer(name) for y in [m.group(1) or m.group(2)] if valid_year(int(y))]
    return years[-1] if years else None


def _has_video(folder: Path) -> bool:
    return any(c.is_file() and is_media_file(c) for c in folder.iterdir())


def is_year_folder(folder: Path) -> bool:
    """A folder named only by a year that holds no videos itself; "2011" with 2011.mkv in it is a movie."""
    return bool(YEAR_FOLDER_RE.fullmatch(folder.name)) and folder.is_dir() and not _has_video(folder)


def plan_movie(folder: Path) -> Decision:
    """Move one movie folder into its year folder, or say why it stays."""
    folder = Path(folder).resolve()
    decision = Decision(folder=folder.name, path=str(folder), status="ok", reason="no year in the name; it stays", decided_by="rules")
    year = year_of(folder.name)
    if year is None:
        return decision
    if is_year_folder(folder.parent):  # the run is inside a year folder: never nest another
        if folder.parent.name == str(year):
            decision.reason = "already in its year folder"
        else:
            decision.status = "needs_you"
            decision.reason = f"it is in the year folder {folder.parent.name}, but its name says {year}"
        return decision
    year_dir = folder.parent / str(year)
    if os.path.lexists(year_dir) and not year_dir.is_dir():
        decision.status, decision.reason = "needs_you", f"{year} already exists and is not a folder"
        return decision
    if year_dir.is_dir() and not is_year_folder(year_dir):
        decision.status, decision.reason = "needs_you", f"{year} is a movie folder (it has videos), not a year folder"
        return decision
    target = f"{year}/{folder.name}"
    if os.path.lexists(year_dir / folder.name):
        decision.status, decision.reason = "needs_you", f"{target} already exists"
        return decision
    decision.status, decision.proposed, decision.reason = "move", str(year), f"the year is {year}"
    decision.moves = [{"from": folder.name, "to": target}]
    return decision


def plan_library(root: Path) -> List[Decision]:
    """One decision per movie folder; year folders, hidden folders and files are not listed."""
    folders = (c for c in Path(root).resolve().iterdir() if c.is_dir() and not c.name.startswith(".") and not is_year_folder(c))
    return [plan_movie(f) for f in sorted(folders, key=lambda p: p.name.lower())]
