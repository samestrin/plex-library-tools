"""plex_correct_dirs' rules: clean a release name, and put a loose video in a folder of its own.

A release name is a title, then maybe a year, then tags: `Movie.Name.2020.1080p.BluRay.x264-GRP`.
The clean name keeps the title, the year in parentheses, a season tag (`S01`, so the
show tools can still read it) and the resolution in brackets: `Movie Name (2020) [1080p]`.
With resolution=False the resolution is left out: `Movie Name (2020)`.
"""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import List, Optional, Tuple

from .evidence.episodes import is_media_file
from .evidence.folder import unglue
from .models import Decision

ACRONYM_RE = re.compile(r"(?<![A-Za-z0-9])(?:[A-Za-z]\.){2,}")  # S.T.R.I.K.E. and R.A.V.E.N. keep their dots
BRACKET_RE = re.compile(r"[\[(]([^\[\]()]*)[\])]")
RESOLUTION_RE = re.compile(r"^(\d{3,4})[pi]$|^(4k|uhd)$", re.IGNORECASE)
YEAR_RE = re.compile(r"^(19|20)\d{2}$")
SEASON_RE = re.compile(r"^S\d{1,2}(E\d{1,3})*$", re.IGNORECASE)
CODEC_RE = re.compile(r"(?<![A-Za-z0-9])([HhXx])[. ](26[45])(?![0-9])")
HASH_RE = re.compile(r"^[0-9A-F]{8}$", re.IGNORECASE)  # a fansub release's checksum
# Words that always start the release tags; they and everything after them go (the resolution is kept).
STRONG_TAGS = {
    "bluray", "blu-ray", "bdrip", "brrip", "webrip", "web-dl", "webdl", "hdtv", "dvdrip", "hdrip", "remux",
    "x264", "x265", "h264", "h265", "hevc", "avc", "xvid", "divx", "av1", "10bit", "8bit", "hdr10",
    "amzn", "nflx", "hulu", "dsnp", "atvp", "hmax", "pcok", "pmtp", "crav", "repack", "rerip",
    "dts", "ac3", "aac", "ddp5", "dd5", "truehd", "flac",
    "yts", "yify", "rarbg", "eztv", "eztvx", "tgx", "ettv", "multisub", "multisubs", "multi-subs",
}
# Words that are tags only when more tags (or the end of the name) follow: "The Italian Teapot" keeps "Italian".
WEAK_TAGS = {
    "web", "hdr", "dv", "stan", "proper", "internal", "atmos", "multi", "dual", "french", "german", "spanish",
    "italian", "subbed", "dubbed", "extended", "unrated", "remastered", "imax",
}
TAG_WORDS = STRONG_TAGS | WEAK_TAGS
# Bracketed tags that are dropped wherever they are ([YTS.MX], [BluRay]).
BRACKET_TAGS = TAG_WORDS | {"yts.mx", "yts.am", "yts.lt", "eztvx.to"}
SITE_RE = re.compile(r"^\s*www\.\S+?\.(?:org|com|net|to|me|cc)\s*-*\s*", re.IGNORECASE)  # "www.ExampleSite.org - Show ..."


def _is_tag(word: str) -> bool:
    word = word.lower()
    return word in BRACKET_TAGS or word.split("-")[0] in TAG_WORDS


def _resolution(word: str) -> str:
    m = RESOLUTION_RE.match(word)
    return "[2160p]" if m.group(2) else f"[{m.group(1)}p]"


def _words(name: str) -> Tuple[List[str], Optional[str]]:
    """The name's words, and the resolution of a bracketed tag group (`[CR WEB-DL 720p H264]`) if there is one."""
    name = SITE_RE.sub("", unglue(name).replace("_", " "))
    name = CODEC_RE.sub(lambda m: m.group(1) + m.group(2), name)  # "H.264" is the tag h264, not "H" and "264"
    found: List[str] = []

    def bracket(match: re.Match) -> str:
        # A year loses its brackets (they come back later); a tag group goes, keeping its resolution; the rest stays.
        inner = match.group(1).strip()
        if YEAR_RE.match(inner):
            return f" ({inner}) "  # a year already in brackets is a year, even in a plain name
        parts = [p for p in re.split(r"[\s,+.]+", inner) if p]
        resolutions = [_resolution(p) for p in parts if RESOLUTION_RE.match(p)]
        if resolutions or HASH_RE.match(inner) or any(_is_tag(p) for p in parts):
            found.extend(resolutions)
            year = next((p for p in parts if YEAR_RE.match(p)), None)
            return f" ({year}) " if year else " "  # [2024, WEB-DL]: the year stays
        return match.group(0)

    name = BRACKET_RE.sub(bracket, name)
    acronyms: List[str] = []

    def keep(m: re.Match) -> str:
        acronyms.append(m.group(0))
        return f" \0{len(acronyms) - 1}\0 "

    name = ACRONYM_RE.sub(keep, name).replace(".", " ")
    words = [re.sub(r"\0(\d+)\0", lambda m: acronyms[int(m.group(1))], w) for w in name.split()]
    return words, (found[0] if found else None)


def _strong(word: str) -> bool:
    word = word.lower()
    return bool(RESOLUTION_RE.match(word)) or word in STRONG_TAGS or word.split("-")[0] in STRONG_TAGS


def _starts_tags(words: List[str], i: int) -> bool:
    """True when words[i] starts the release tags: a strong tag, or a weak one with tags (or nothing) after it."""
    word = words[i].lower()
    if _strong(word):
        return True
    if word in WEAK_TAGS or word.split("-")[0] in WEAK_TAGS:
        return i == len(words) - 1 or _starts_tags(words, i + 1)
    return False


def clean_name(name: str, resolution: bool = True) -> str:
    """The folder name without release tags; a name that is nothing but tags is left as it is.
    With resolution=False the resolution is not kept, and a bracketed one already in the name goes."""
    words, bracketed = _words(name)
    if not words or _strong(words[0]):
        return name
    cut = next((i for i in range(1, len(words)) if _starts_tags(words, i)), len(words))
    found = next((_resolution(w) for w in words[cut:] if RESOLUTION_RE.match(w)), bracketed)
    head = words[:cut]
    # A plain name (spaces, no tags) is already clean: "Neon Courier 2049" keeps its number as it is.
    plain = cut == len(words) and not re.search(r"[._]", ACRONYM_RE.sub("", name))
    # The year is the last one before the tags, but never the first word ("1915", "2011" are titles).
    # In a plain name only a year already in brackets counts.
    def is_year(word: str) -> bool:
        bracketed = word.startswith("(") and word.endswith(")")
        return bool(YEAR_RE.match(word.strip("()"))) and (bracketed or not plain)

    year_at = next((i for i in range(len(head) - 1, 0, -1) if is_year(head[i])), None)
    if year_at is not None:
        title = head[:year_at] + [f"({head[year_at].strip('()')})"] + head[year_at + 1:]
    else:
        title = head
    while title and title[-1] in ("-", "–"):  # "Show - 1080p" leaves a dash at the end
        title.pop()
    if not title:
        return name
    return " ".join(title + ([found] if found and resolution else []))


def _target(path: Path, resolution: bool = True) -> Tuple[str, str]:
    """(the entry's own name for cleaning, the clean name)."""
    own = path.stem if path.is_file() else path.name
    return own, clean_name(own, resolution)


def plan_entry(path: Path, resolution: bool = True) -> Optional[Decision]:
    """What to do with one entry of a library: rename a folder, move a loose video into its own folder, or nothing."""
    path = Path(path)
    if path.name.startswith(".") or (path.is_file() and not is_media_file(path)):
        return None
    _, clean = _target(path, resolution)
    decision = Decision(folder=path.name, path=str(path), status="ok", reason="the name is clean", decided_by="rules")
    if path.is_dir() and clean == path.name:
        return decision
    target = path.with_name(clean)
    if os.path.lexists(target) and not (path.is_dir() and _same(path, target)):
        decision.status, decision.reason = "needs_you", f"{clean} already exists"
        return decision
    if path.is_dir():
        decision.status, decision.proposed, decision.reason = "rename", clean, "release tags removed"
    else:
        decision.status, decision.proposed, decision.reason = "move", clean, "a loose video gets a folder of its own"
        decision.moves = [{"from": path.name, "to": f"{clean}/{path.name}"}]
    return decision


def _same(path: Path, target: Path) -> bool:
    try:
        return os.path.samefile(path, target)
    except OSError:
        return False


def move_into_folder(decision: Decision) -> None:
    """Make the new folder and move the video in; neither may exist already."""
    path = Path(decision.path)
    folder = path.with_name(decision.proposed)
    os.mkdir(folder)  # fails if it exists: nothing is written over
    try:
        os.rename(path, folder / path.name)
    except OSError:
        os.rmdir(folder)  # the folder is new and empty: leave nothing half done
        raise
