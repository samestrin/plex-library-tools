"""Evidence from a show folder's own name: title, year and release tags."""

from __future__ import annotations

import datetime
import re

from ..models import FolderName

# Release tags, matched as whole words only, so "Snatchway" or "Ezrin" stay whole.
# "Part" and "Complete" are left out on purpose: real titles use them.
TAG_RE = re.compile(
    r"(?<![\w-])(?:"
    r"S\d{1,2}(?:E\d{1,3})*|Season\s*\d{1,2}|"
    r"\d{3,4}[pi]|4K|UHD|"
    r"WEB-?DL|WEB-?Rip|BluRay|Blu-Ray|BDRip|BRRip|BD|DVDRip|HDTV|REMUX|"
    r"[xh]\.?26[45]|HEVC|AVC|AAC(?:\d\.\d)?|FLAC|DTS|AC3|E-?AC-?3|DDP?\d\.\d|10bit|8bit|HDR10?|"
    r"(?-i:PROPER|REPACK)"
    r")(?!\w)",
    re.IGNORECASE,
)
# An anime-style episode number after the title: "Lirien - 01", "Show - 12v2".
EPISODE_RE = re.compile(r"\s-\s\d{1,4}(?:v\d)?(?=\s|\(|\[|$)")
LEADING_GROUP_RE = re.compile(r"^\s*[\[【]([^\]】]*)[\]】]")
BRACKET_YEAR_RE = re.compile(r"[(\[](\d{4})[)\]]$")
BARE_YEAR_RE = re.compile(r"\s(\d{4})$")
TRAILING_TAG_RE = re.compile(r"\[([^\[\]]*)\]$")  # "(2017) [QxSubs]", "[United Kingdom]"
PAREN_RE = re.compile(r"\s*\(([^()]*)\)")
COUNTRY_RE = re.compile(r"^[A-Z]{2,3}$")  # "(US)", "(UK)": part of the title, not another title
# A season tag glued to the title with a dash ("Fable.strange.Mirror-S01"): the dash becomes a space.
# "S01-S02" is a season range: a dash after a season tag stays.
GLUED_SEASON_RE = re.compile(r"(?<=[A-Za-z0-9])(?<!S\d)(?<!S\d\d)-(?=S\d{1,2}(?:E\d{1,3})*(?![A-Za-z0-9]))", re.IGNORECASE)
# Release groups that put their name first without brackets ("ToonsHub_Show_S01E07"). A name is needed:
# no rule tells a group from a title word. Only release-style names (no spaces) are checked.
BARE_GROUPS = ("ToonsHub", "SubsPlease", "Erai-raws", "HorribleSubs", "Ironclad", "Yameii", "EMBER", "VARYG", "Judas")
BARE_GROUP_RE = re.compile(r"^(?:" + "|".join(re.escape(g) for g in BARE_GROUPS) + r")[._]+(?=\S)", re.IGNORECASE)
TRIM = " -_.\t"
TRIM_TITLE = " -_\t"  # keeps the dot of a trailing acronym ("S.T.R.I.K.E.")


def unglue(name: str) -> str:
    """Release-name fixes both parsers share: a bare group name at the start goes, a glued season tag is split."""
    name = name.strip()
    spaced = " " in name
    if not spaced:
        name = BARE_GROUP_RE.sub("", name)
    return GLUED_SEASON_RE.sub(" " if spaced else ".", name)  # the name's own separator keeps its style


def valid_year(year: int) -> bool:
    return 1900 <= year <= datetime.date.today().year + 1


def parse_folder_name(name: str) -> FolderName:
    """Split a folder name into title, year and tags.

    A year counts only in brackets at the end ("(2004)", "[1978]") or as a
    bare number in a release-style name ("Tokaren.2024.S01"). A bare number in
    a normal name is part of the title ("Neon Courier 2049", "1931").
    """
    text = unglue(name.strip())
    tags = []

    # Leading group tags; a name that is only a bracket keeps its content.
    while True:
        match = LEADING_GROUP_RE.match(text)
        if not match:
            break
        rest = text[match.end():].strip(TRIM)
        if not rest:
            text = match.group(1).strip()
            break
        if BRACKET_YEAR_RE.fullmatch(rest):  # "[Tsumiki no Ko] (2023)": the bracket is the title
            text = f"{match.group(1).strip()} {rest}"
            break
        tags.append(match.group(1).strip())
        text = rest

    # Dots or underscores for spaces; a lone dotted acronym ("S.T.R.I.K.E.") is not one.
    release_style = " " not in text and ("_" in text or any(len(part) > 1 for part in text.split(".")[1:]))
    if release_style:
        text = re.sub(r"[._]+", " ", text)

    # A release tag at the very start ("BD.Show.S01") is a tag, not the title.
    while True:
        match = TAG_RE.match(text)
        if not match or not text[match.end():].strip(TRIM):
            break
        tags.append(match.group(0))
        text = text[match.end():].lstrip(TRIM)

    # Cut at the first release tag or episode number.
    cut = len(text)
    for regex in (TAG_RE, EPISODE_RE):
        match = regex.search(text)
        if match:
            cut = min(cut, match.start())
    head, tail = text[:cut], text[cut:]
    tags.extend(m.group(0) for m in TAG_RE.finditer(tail))
    head = head.rstrip(TRIM_TITLE + "([")

    # Tags after the title or year in square brackets ("6 Streets (2017) [QxSubs]").
    while True:
        match = TRAILING_TAG_RE.search(head)
        if not match or re.fullmatch(r"\d{4}", match.group(1).strip()) or not head[: match.start()].strip(TRIM_TITLE):
            break
        tags.append(match.group(1).strip())
        head = head[: match.start()].rstrip(TRIM_TITLE)

    year = None
    match = BRACKET_YEAR_RE.search(head)
    if match and valid_year(int(match.group(1))):
        year = int(match.group(1))
        head = head[: match.start()]
    elif release_style:
        match = BARE_YEAR_RE.search(head)
        if match and valid_year(int(match.group(1))) and head[: match.start()].strip(TRIM):
            year = int(match.group(1))
            head = head[: match.start()]

    title = " ".join(head.strip(TRIM_TITLE).split())
    return FolderName(title=title, year=year, tags=tuple(tags), release_style=release_style, search_titles=search_titles(title))


def search_titles(title: str) -> tuple:
    """The title without alternate titles in brackets, then each alternate title.

    "New Rustlers (Laço Novo)" -> ("New Rustlers", "Laço Novo"); a country code
    such as "(US)" stays part of the title.
    """
    alternates = []

    def drop(match):
        inner = match.group(1).strip()
        if not inner or COUNTRY_RE.match(inner) or re.fullmatch(r"\d{4}", inner):
            return match.group(0)
        alternates.append(inner)
        return ""

    main = " ".join(PAREN_RE.sub(drop, title).split())
    titles = []
    for t in (main, *alternates):
        if t and t not in titles:
            titles.append(t)
    return tuple(titles) or ((title,) if title else ())
