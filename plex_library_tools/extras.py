"""plex_make_movie_extras' rules: move a movie's extras into the folders Plex reads for them.

Plex shows a video in `Trailers/`, `Featurettes/`, `Deleted Scenes/` and the like as an extra of
the movie, with its file name as the title. A video in any other folder (`Extras/`, `Bonus/`,
`Special Features/`), or loose next to the movie, can show up as a second version of the movie
instead. Each extra keeps its name and takes its subtitles along. Nothing is written over, and
only an extras folder that ends up empty is removed.
"""

from __future__ import annotations

import os
import re
from pathlib import Path, PurePosixPath
from typing import Callable, Dict, List, Optional, Tuple

from .evidence.episodes import is_media_file
from .evidence.folder import parse_folder_name
from .evidence.text import fold
from .models import Decision
from .reduce import EDITION_RE, PART_RE, movie_folders
from .seasons import SAMPLE_RE, SUBTITLE_EXTENSIONS, apply_moves

# Plex's extras folders, by a squashed key ("behindthescenes").
PLEX_FOLDERS = ("Behind The Scenes", "Deleted Scenes", "Featurettes", "Interviews", "Other", "Scenes", "Shorts", "Trailers")
PLEX_KEYS = {re.sub(r"[^a-z]", "", f.lower()): f for f in PLEX_FOLDERS}
# Other folder names that hold extras (squashed); their videos go to the folder their name or keywords give.
EXTRAS_KEYS = {"extras", "extra", "bonus", "bonuses", "bonusfeatures", "bonusmaterial", "specialfeatures", "featurette"}
# Plex's name endings for an extra next to the movie ("Movie (2020)-trailer.mkv").
PLEX_SUFFIX_RE = re.compile(r"-(?:behindthescenes|deleted|featurette|interview|scene|short|trailer|other)$", re.IGNORECASE)
KINDS: Tuple[Tuple[str, "re.Pattern"], ...] = tuple(  # the first that matches wins
    (folder, re.compile(r"(?<![a-z0-9])(?:" + words + r")(?![a-z0-9])"))
    for folder, words in (
        ("Trailers", r"trailers?|teasers?|previews?"),
        ("Deleted Scenes", r"deleted|alternate (?:scenes?|endings?|openings?)"),
        ("Behind The Scenes", r"behind the scenes|making of|bts"),
        ("Interviews", r"interviews?"),
        ("Featurettes", r"featurettes?|documentar(?:y|ies)"),
        ("Shorts", r"shorts?"),
        ("Scenes", r"scenes?"),
    )
)
LONG = 0.5  # a candidate at least half as long as the movie may be the movie itself, or another cut


def _words(text: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", fold(text).replace("'", "")))


def extra_kind(name: str) -> Optional[str]:
    """The Plex folder an extra's name points to ("Official Trailer" -> "Trailers"), or None. An edition word
    alone ("Extended Cut", "Director's Cut") is not an extra; next to a keyword ("Extended Trailer") it is."""
    text = _words(name)
    return next((folder for folder, regex in KINDS if regex.search(text)), None)


def _without_title(stem: str, title: str) -> str:
    """The name after a leading [Group] tag and the movie's title and year, so a keyword in the title
    ("The Short ...") does not count."""
    stem = re.sub(r"^\s*\[[^\]]*\]\s*", "", stem)
    words, title_words = _words(stem).split(), _words(title).split()
    if title_words and words[:len(title_words)] == title_words:
        words = words[len(title_words):]
    while words and re.fullmatch(r"(?:19|20)\d\d", words[0]):
        words = words[1:]
    return " ".join(words)


def _is_movie_version(stem: str, title: str) -> bool:
    """A part of the movie (cd1, part2) or an edition with no extras keyword ("Extended Cut"): never an extra."""
    return bool(PART_RE.search(stem)) or (bool(EDITION_RE.search(stem)) and extra_kind(_without_title(stem, title)) is None)


def _squash(name: str) -> str:
    return re.sub(r"[^a-z]", "", name.lower())


def _is_extras_folder(name: str) -> bool:
    return _squash(name) in PLEX_KEYS or _squash(name) in EXTRAS_KEYS or name.lower() in ("sample", "samples")


def _subtitles(video: Path) -> List[Path]:
    """The subtitles named after a video ("Trailer.en.srt"), unless another video's longer name fits them better
    ("Trailer.Deleted Scene.en.srt" belongs to "Trailer.Deleted Scene.mkv")."""
    siblings = [p for p in video.parent.iterdir() if p.is_file() and is_media_file(p)]
    found = []
    for sub in sorted(p for p in video.parent.iterdir() if p.is_file() and p.suffix.lower() in SUBTITLE_EXTENSIONS):
        owners = [v for v in siblings if sub.name.startswith(v.stem + ".")]
        if owners and max(owners, key=lambda v: len(v.stem)) == video:
            found.append(sub)
    return found


def _videos(folder: Path) -> List[Path]:
    """Every video below a folder, hidden files and folders skipped; an unreadable folder is an error."""
    found = []

    def fail(err: OSError) -> None:
        raise err

    for dirpath, dirnames, filenames in os.walk(folder, onerror=fail):
        dirnames[:] = sorted(d for d in dirnames if not d.startswith("."))
        found += [Path(dirpath, n) for n in sorted(filenames) if not n.startswith(".") and is_media_file(Path(dirpath, n))]
    return found


def plan_movie(folder: Path, root: Path, measure: Optional[Callable[[Path], Optional[float]]] = None) -> Decision:
    """What to move in one movie folder. `measure` gives a video's length (ffprobe); when it can't read
    every video involved, file sizes compare the lengths instead."""
    folder, root = Path(folder), Path(root)
    decision = Decision(folder=folder.name, path=str(folder), status="ok", reason="no extras", decided_by="rules")
    title = parse_folder_name(folder.name).title
    entries = sorted(folder.iterdir(), key=lambda p: p.name.lower())
    loose = [p for p in entries if p.is_file() and not p.name.startswith(".") and is_media_file(p) and not SAMPLE_RE.search(p.stem)]
    candidates: List[Tuple[Path, str]] = []  # (video, Plex folder)
    already = 0
    for sub in (p for p in entries if p.is_dir() and not p.name.startswith(".")):
        key = _squash(sub.name)
        if sub.name in PLEX_FOLDERS or (key in PLEX_KEYS and sub.name.lower() == PLEX_KEYS[key].lower()):
            already += len(_videos(sub))
            continue
        if key not in PLEX_KEYS and key not in EXTRAS_KEYS:
            continue  # not an extras folder: left alone
        for video in _videos(sub):
            if SAMPLE_RE.search(video.stem) or _is_movie_version(video.stem, title):
                continue
            inner = " ".join(video.relative_to(sub).with_suffix("").parts)
            kind = extra_kind(_without_title(inner, title)) or PLEX_KEYS.get(key, "Other")
            candidates.append((video, kind))
    length = _lengths(loose + [v for v, _ in candidates], measure)
    movie_file = max(loose, key=lambda v: (length[v], v.name)) if loose else None  # the longest is the movie itself
    for video in loose:
        if video == movie_file or _is_movie_version(video.stem, title):
            continue
        if PLEX_SUFFIX_RE.search(video.stem):
            already += 1
            continue
        kind = extra_kind(_without_title(video.stem, title))
        if kind is not None:
            candidates.append((video, kind))
    if not candidates:
        if already:
            decision.reason = "the extras are already in Plex's folders"
        return decision
    if movie_file is None:
        return _needs_you(decision, "no movie file in the folder, so the extras have no movie to go with")
    movie = length[movie_file]
    if movie <= 0:
        return _needs_you(decision, "the movie's length can't be read, so a long extra can't be told from another cut")
    for video, _ in candidates:
        if length[video] >= LONG * movie:
            return _needs_you(decision, f"{video.relative_to(folder).as_posix()} is {round(100 * length[video] / movie)}% as long "
                                        "as the movie; it may be the movie or another cut")
    moves: List[Dict[str, str]] = []
    seen: Dict[str, str] = {}
    for video, kind in candidates:
        if os.path.lexists(folder / kind) and not (folder / kind).is_dir():
            return _needs_you(decision, f"{kind} is a file, so it can't hold the extras")
        for path in [video, *_subtitles(video)]:
            src, here = path.relative_to(root).as_posix(), path.relative_to(folder).as_posix()
            dst = (PurePosixPath(folder.relative_to(root).as_posix()) / kind / path.name).as_posix()
            if dst.lower() in seen:
                return _needs_you(decision, f"two files would both be {kind}/{path.name}: {seen[dst.lower()]} and {here}")
            if os.path.lexists(root / dst):
                return _needs_you(decision, f"{kind}/{path.name} already exists; {here} would replace it")
            seen[dst.lower()] = here
            moves.append({"from": src, "to": dst})
    kinds = sorted({kind for _, kind in candidates})
    decision.status, decision.moves = "move", moves
    decision.reason = f"{len(candidates)} extra{'s' if len(candidates) != 1 else ''} -> {', '.join(kinds)}"
    return decision


def _needs_you(decision: Decision, reason: str) -> Decision:
    decision.status, decision.reason, decision.moves = "needs_you", reason, []
    return decision


def _lengths(videos: List[Path], measure: Optional[Callable[[Path], Optional[float]]]) -> Dict[Path, float]:
    """Each video's length from `measure`; if it can't read every one, each file's size instead."""
    if measure is not None and videos:
        lengths = {v: measure(v) for v in videos}
        if all(isinstance(x, (int, float)) and x > 0 for x in lengths.values()):
            return lengths
    return {v: float(v.stat().st_size) for v in videos}


def apply_extras(decision: Decision, root: Path) -> None:
    """Make the moves (never over a file), then remove the extras folders the moves left empty."""
    root = Path(root)
    apply_moves(decision, root)
    movie = Path(decision.path)
    emptied = {(root / m["from"]).parent for m in decision.moves}
    for folder in sorted(emptied, key=lambda p: len(p.parts), reverse=True):
        while folder != movie and movie in folder.parents:
            try:
                folder.rmdir()  # only an empty folder can be removed
            except OSError:
                break
            folder = folder.parent


def movie_targets(path: Path) -> List[Path]:
    """The movie folders to look at. The path itself is one movie when its only subfolders are extras folders
    and it holds a video or an extras folder; otherwise each movie folder in it (inside year folders too)."""
    path = Path(path)
    children = list(path.iterdir())
    folders = [c for c in children if c.is_dir() and not c.name.startswith(".")]
    has_video = any(c.is_file() and is_media_file(c) for c in children)
    if all(_is_extras_folder(f.name) for f in folders) and (has_video or folders):
        return [path]
    return movie_folders(path)
