"""Evidence from the media files inside a show folder."""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Optional

from ..models import EpisodeEvidence
from .folder import TAG_RE, valid_year

MEDIA_EXTENSIONS = {
    ".mkv", ".mp4", ".m4v", ".avi", ".mov", ".wmv", ".ts", ".m2ts", ".webm", ".flv", ".mpg", ".mpeg",
}
SXE_RE = re.compile(r"(?<![A-Za-z0-9])S(\d{1,2})((?:[-. ]?E\d{1,3})+)(?![0-9])", re.IGNORECASE)
NXN_RE = re.compile(r"(?<![0-9])(\d{1,2})x(\d{2,3})(?![0-9p])", re.IGNORECASE)
EPISODE_ONLY_RE = re.compile(r"(?:(?<![A-Za-z0-9])(?:E|Ep\.?\s?|Episode\s)(\d{1,3})|\s-\s(\d{1,3}))(?![0-9])", re.IGNORECASE)
SEASON_DIR_RE = re.compile(r"^(?:(?:Season|Series)\s*(\d{1,2})|S(\d{1,2}))$", re.IGNORECASE)
YEAR_RE = re.compile(r"(?<![A-Za-z0-9])((?:19|20)\d{2})(?![A-Za-z0-9])")
DATE_AFTER_RE = re.compile(r"^[.\-_ ]\d{1,2}[.\-_ ]\d{1,2}(?![0-9])")
DATE_BEFORE_RE = re.compile(r"(?<![0-9])\d{1,2}[.\-_ ]\d{1,2}[.\-_ ]$")
TRIM = " -_."


def is_media_file(path: Path) -> bool:
    return Path(path).suffix.lower() in MEDIA_EXTENSIONS


def _folder_season(path: Path, root: Path) -> Optional[int]:
    """The season a file's parent folders name ("Season 2", "S02", "Specials")."""
    for parent in path.relative_to(root).parents:
        name = parent.name
        if not name:
            continue
        if name.lower() == "specials":
            return 0
        match = SEASON_DIR_RE.match(name)
        if match:
            return int(match.group(1) or match.group(2))
    return None


def _release_years(stem: str, title_numbers: set) -> set:
    """Years in a release name, without air dates or numbers that belong to the title."""
    years = set()
    for match in YEAR_RE.finditer(stem):
        year = int(match.group(1))
        if match.group(1) in title_numbers or not valid_year(year):
            continue
        if DATE_AFTER_RE.match(stem[match.end():]) or DATE_BEFORE_RE.search(stem[: match.start()]):
            continue
        years.add(year)
    return years


def _episode_title(rest: str) -> Optional[str]:
    """The episode title after the episode number, without release tags."""
    if " " not in rest:
        rest = re.sub(r"[._]+", " ", rest)
    match = TAG_RE.search(rest)
    if match:
        rest = rest[: match.start()]
    rest = re.split(r"[\[(]", rest, maxsplit=1)[0]
    title = " ".join(rest.strip(TRIM).split())
    if not title or (title.isdigit() and len(title) == 4 and valid_year(int(title))):
        return None
    return title


def scan_episodes(folder: Path, title: str = "") -> EpisodeEvidence:
    """Read season and episode numbers, release years and episode titles from file names."""
    evidence = EpisodeEvidence()
    root = Path(folder)
    if not root.is_dir():
        return evidence
    title_numbers = set(re.findall(r"\d{4}", title))
    episodes = {}  # season -> set of episode numbers
    unseasoned = set()  # episode numbers of files that name no season
    titles = {}  # (season, episode) -> distinct titles, in file order

    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if not d.startswith("."))
        for filename in sorted(filenames):
            path = Path(dirpath) / filename
            if filename.startswith(".") or not is_media_file(path):
                continue
            stem = path.stem
            season, numbers, rest, episode_at = None, [], None, None
            match = SXE_RE.search(stem)
            if match:
                season = int(match.group(1))
                numbers = [int(n) for n in re.findall(r"\d+", match.group(2))]
                rest, episode_at = stem[match.end():], match.start()
            else:
                match = NXN_RE.search(stem)
                if match:
                    season, numbers = int(match.group(1)), [int(match.group(2))]
                    rest, episode_at = stem[match.end():], match.start()
                else:
                    season = _folder_season(path, root)
                    only = EPISODE_ONLY_RE.search(stem)
                    if only:
                        episode_at = only.start()
                        if season is not None:
                            numbers = [int(only.group(1) or only.group(2))]
                            rest = stem[only.end():]
                        else:
                            unseasoned.add(int(only.group(1) or only.group(2)))
            if season is not None and numbers:
                episodes.setdefault(season, set()).update(numbers)
                if rest is not None:
                    episode_title = _episode_title(rest)
                    seen = titles.setdefault((season, numbers[0]), [])
                    if episode_title and episode_title not in seen:
                        seen.append(episode_title)
            # Release names put the year before the episode number; a year after it
            # belongs to the episode title ("Show - S01E05 - 1984").
            for year in _release_years(stem[:episode_at], title_numbers):
                evidence.release_years[year] = evidence.release_years.get(year, 0) + 1

    evidence.counts = {season: len(numbers) for season, numbers in sorted(episodes.items())}
    evidence.unseasoned = len(unseasoned)
    evidence.numbers = {season: frozenset(numbers) for season, numbers in sorted(episodes.items())}
    evidence.unseasoned_numbers = frozenset(unseasoned)
    evidence.episode_titles = {key: tuple(names) for key, names in titles.items() if names}
    return evidence
