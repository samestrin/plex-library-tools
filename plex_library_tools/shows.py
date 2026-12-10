"""plex_make_shows' rules: gather loose episode releases into one folder per show.

A top-level folder, video or subtitle whose name has a season or episode number
(`Show.S01`, `Show.S01E02.mkv`, `Show - 1x02`, `[Group] Show - 05`) is a release. Releases
with the same title go into the show's folder: one that is already there, or a new one.
Any other folder is a show folder and never moves. Nothing is written over or deleted.
"""

from __future__ import annotations

import os
import re
from collections import Counter
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from .dirs import clean_name
from .evidence.episodes import NXN_RE, is_media_file
from .evidence.folder import EPISODE_RE, parse_folder_name, valid_year
from .evidence.text import squash
from .models import Decision
from .seasons import SUBTITLE_EXTENSIONS

SEASON_TAG_RE = re.compile(r"^(?:S\d{1,2}|Season\s*\d{1,2})", re.IGNORECASE)


def _release(entry: Path) -> Optional[Tuple[str, Optional[int]]]:
    """(title, year) when the entry is an episode release, else None. The title can be empty."""
    if entry.name.startswith("."):
        return None
    if entry.is_dir():
        name = entry.name
    elif is_media_file(entry) or entry.suffix.lower() in SUBTITLE_EXTENSIONS:
        name = entry.stem
    else:
        return None
    parsed = parse_folder_name(clean_name(name))  # the clean name keeps acronyms ("S.T.R.I.K.E.")
    nxn = NXN_RE.search(parsed.title)
    if not (any(SEASON_TAG_RE.match(t) for t in parsed.tags) or nxn or _episode_number(name)):
        return None
    title = parsed.title[: nxn.start()] if nxn else parsed.title  # "Show - 1x02": the parser keeps 1x02
    return " ".join(title.strip(" -_").split()), parsed.year


def _episode_number(name: str) -> bool:
    """An anime-style " - 05"; " - 2019" is a year, not an episode."""
    for match in EPISODE_RE.finditer(name):
        number = match.group(0).strip(" -").split("v")[0]
        if not (len(number) == 4 and valid_year(int(number))):
            return True
    return False


def plan_library(root: Path) -> List[Decision]:
    """One decision per show title that has releases; show folders that already exist are only targets."""
    root = Path(root)
    entries = sorted((e for e in root.iterdir()), key=lambda p: p.name.lower())
    groups: Dict[str, List[Tuple[Path, str, Optional[int]]]] = {}
    folders: Dict[str, List[Tuple[str, Optional[int]]]] = {}  # title key -> existing show folders (name, year)
    decisions: List[Decision] = []
    for entry in entries:
        release = _release(entry)
        if release is None:
            if entry.is_dir() and not entry.name.startswith("."):
                parsed = parse_folder_name(entry.name)
                folders.setdefault(squash(parsed.title), []).append((entry.name, parsed.year))
            continue
        title, year = release
        if not squash(title):
            decisions.append(Decision(folder=entry.name, path=str(entry), status="needs_you",
                                      reason="no show title in the name", decided_by="rules"))
            continue
        groups.setdefault(squash(title), []).append((entry, title, year))
    for key, releases in groups.items():
        decisions.append(_plan_group(root, releases, folders.get(key, [])))
    return sorted(decisions, key=lambda d: d.folder.lower())


def _plan_group(root: Path, releases: List[Tuple[Path, str, Optional[int]]], folders: List[Tuple[str, Optional[int]]]) -> Decision:
    titles = Counter(title for _, title, _ in releases)
    title = sorted(titles, key=lambda t: (-titles[t], t))[0]  # the most common spelling
    decision = Decision(folder=title, path=str(root), status="needs_you", reason="", decided_by="rules")
    years = sorted({year for _, _, year in releases if year is not None})
    if len(years) > 1:
        decision.reason = f"the releases give different years: {', '.join(map(str, years))}"
        return decision
    year = years[0] if years else None
    fits = _fits(year, folders)
    if len(fits) > 1:
        decision.reason = f"more than one folder fits: {', '.join(fits)}"
        return decision
    target = fits[0] if fits else (f"{title} ({year})" if year is not None else title)
    decision.proposed, decision.path = target, str(root / target)
    if os.path.lexists(root / target) and not (root / target).is_dir():
        decision.reason = f"{target} already exists and is not a folder"
        return decision
    for entry, _, _ in releases:
        if os.path.lexists(root / target / entry.name):
            decision.reason = f"{target}/{entry.name} already exists; {entry.name} would replace it"
            return decision
    decision.status = "move"
    decision.moves = [{"from": entry.name, "to": f"{target}/{entry.name}"} for entry, _, _ in releases]
    count = len(releases)
    decision.reason = f"{count} release{'s' if count != 1 else ''}"
    return decision


def _fits(year: Optional[int], folders: List[Tuple[str, Optional[int]]]) -> List[str]:
    """The existing folders the releases fit: the one with their year, else those without a year."""
    if year is None:
        return [name for name, _ in folders]
    exact = [name for name, y in folders if y == year]
    return exact or [name for name, y in folders if y is None]
