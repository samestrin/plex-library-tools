"""plex_reduce_duplicates' rules: find copies of one episode or movie, keep the best, trash the rest.

The best copy plays to the end, then wins on your language order, resolution, censorship
and source (in the order you choose; censorship and source only when you set an order for
them), then on HDR, codec and size. Copies that tie on every rule are the same to you: the
first (the shortest path) stays. When the files cannot tell (no ffprobe, an unreadable copy,
or an unknown language that must decide), the folder needs you and nothing moves; --review
can then ask which copy stays. Losing copies move to a trash folder; nothing is deleted.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, FrozenSet, Iterable, List, Mapping, Optional, Tuple

from .dirs import clean_name
from .evidence.episodes import EPISODE_ONLY_RE, NXN_RE, SXE_RE, YEAR_RE, is_media_file
from .evidence.media import MediaFile, language_code
from .evidence.text import squash
from .models import Decision
from .net.config import get_setting
from .seasons import SAMPLE_RE, SUBTITLE_EXTENSIONS
from .years import is_year_folder

KINDS = ("dub", "original+subs", "original+burned", "original")
DEFAULT_PREFER = {
    "tv": ("dub", "original+subs", "original"),
    "anime": ("original+subs", "original+burned", "dub"),
    "movies": ("dub", "original+subs", "original"),
}
PREFER_SETTING = {"tv": "PLT_REDUCE_TV", "anime": "PLT_REDUCE_ANIME", "movies": "PLT_REDUCE_MOVIES"}
STEPS = ("language", "resolution", "censor", "source")  # the ranking steps you can order, default order
CENSOR_TAGS = ("uncensored", "untagged", "censored")
SOURCES = ("bluray", "web-dl", "webrip", "hdtv")
LIBRARIES = ("tv", "anime", "movies")
LANGUAGE_RE = re.compile(r"[a-z]{2,3}")
HARDSUB_RE = re.compile(r"(?<![A-Za-z0-9])(?:hard-?sub(?:bed|s)?|hc(?:-?subs?)?)(?![A-Za-z0-9])", re.IGNORECASE)
EXTRAS = {"extras", "featurettes", "trailers", "behind the scenes", "deleted scenes", "interviews", "scenes", "shorts",
          "other", "sample", "samples"}
PART_RE = re.compile(r"(?<![A-Za-z0-9])(?:cd|disc|disk|part|pt)[ ._-]?(\d{1,2})(?![0-9])", re.IGNORECASE)
EDITION_RE = re.compile(
    r"\{edition-([^}]+)\}|(?<![A-Za-z0-9])(extended|theatrical|director'?s[ ._-]?cut|unrated|uncut|final[ ._-]?cut|remastered|imax)(?![A-Za-z0-9])",
    re.IGNORECASE,
)
SHORT = 0.9  # default: a copy under 90% of the longest copy's length does not play to the end
BETTER_CODECS = {"hevc", "av1"}
WORKERS = 8
MAX_WORKERS = 64
_B, _E = r"(?<![A-Za-z0-9])", r"(?![A-Za-z0-9])"  # whole words, where "_" and "." also separate words
UNCENSORED_RE = re.compile(_B + r"(?:uncensored|decensored|unc)" + _E, re.IGNORECASE)
CENSORED_RE = re.compile(_B + r"censored" + _E, re.IGNORECASE)
SOURCE_RES = (  # checked in this order; the first that matches names the source
    ("bluray", re.compile(_B + r"(?:blu-?ray|bd(?:rip|remux|mv)?|br-?rip)" + _E, re.IGNORECASE)),
    ("webrip", re.compile(_B + r"web-?rip" + _E, re.IGNORECASE)),
    ("web-dl", re.compile(_B + r"(?:web-?dl|web)" + _E, re.IGNORECASE)),
    ("hdtv", re.compile(_B + r"(?:hdtv|pdtv|tv-?rip)" + _E, re.IGNORECASE)),
)


# Where the release tags start: the first episode, season, year or resolution tag. The title before it is never
# read for tags, so a show named "Web" or "Unc" is not a source or a censorship tag.
SEASON_TAG_RE = re.compile(r"(?<![A-Za-z0-9])S\d{1,2}(?![0-9])", re.IGNORECASE)
RESOLUTION_RE = re.compile(r"(?<![A-Za-z0-9])\d{3,4}[pi](?![A-Za-z0-9])", re.IGNORECASE)
TAG_STARTS = (SXE_RE, NXN_RE, SEASON_TAG_RE, EPISODE_ONLY_RE, YEAR_RE, RESOLUTION_RE)


def _tag_text(name: str) -> str:
    """The part of each path part that holds release tags: from the first episode, season, year or resolution
    tag on. A part with none of them gives only its bracketed tags, after a leading [Group]."""
    found = []
    for part in re.split(r"[\\/]", name):
        starts = [m.start() for regex in TAG_STARTS for m in [regex.search(part)] if m]
        if starts:
            found.append(part[min(starts):])
        else:
            found.extend(re.findall(r"\[[^\]]*\]", re.sub(r"^\s*\[[^\]]*\]", "", part)))
    return " ".join(found)


def censor_of(name: str) -> str:
    """uncensored, censored or untagged, from the tags of a release name ("Show.S01E01.UNCENSORED")."""
    tags = _tag_text(name)
    if UNCENSORED_RE.search(tags):
        return "uncensored"
    return "censored" if CENSORED_RE.search(tags) else "untagged"


def source_of(name: str) -> Optional[str]:
    """bluray, web-dl, webrip or hdtv, from the tags of a release name; None when they give no source."""
    tags = _tag_text(name)
    return next((source for source, regex in SOURCE_RES if regex.search(tags)), None)


def parse_rank_by(text: str) -> Tuple[str, ...]:
    """"resolution,censor" -> every step, the named ones first ("resolution", "censor", "language", "source")."""
    steps = [s.strip().lower() for s in text.split(",")]
    bad = [s for s in steps if s not in STEPS]
    if not text.strip() or bad or len(set(steps)) != len(steps):
        raise ValueError(f"{text!r} is not a list of {', '.join(STEPS)} (each at most once)")
    return tuple(steps) + tuple(s for s in STEPS if s not in steps)


def parse_order(text: str, allowed: Tuple[str, ...]) -> Optional[Tuple[str, ...]]:
    """"off" -> None (the step is skipped); "a,b" -> ("a", "b"); an unknown, empty or repeated name is an error."""
    if text.strip().lower() == "off":
        return None
    names = tuple(n.strip().lower() for n in text.split(","))
    bad = [n for n in names if n not in allowed]
    if not text.strip() or bad or len(set(names)) != len(names):
        raise ValueError(f"{text!r} is not off or a list of {', '.join(allowed)} (each at most once)")
    return names


def parse_min_length(text: str) -> float:
    try:
        share = float(text)
    except ValueError:
        share = -1.0
    if not 0.0 <= share <= 1.0:
        raise ValueError(f"{text!r} is not a share from 0 to 1, such as 0.9 (0 turns the rule off)")
    return share


@dataclass(frozen=True)
class Settings:
    language: str = "en"
    prefer: Tuple[str, ...] = DEFAULT_PREFER["tv"]
    rank_by: Tuple[str, ...] = STEPS  # a text such as "resolution" or "resolution,censor" is read as a list
    censor: Optional[Tuple[str, ...]] = None  # None: censorship does not count
    sources: Optional[Tuple[str, ...]] = None  # None: the source does not count
    min_length: float = SHORT  # 0: a short copy is not ruled out

    def __post_init__(self):
        if isinstance(self.rank_by, str):
            object.__setattr__(self, "rank_by", parse_rank_by(self.rank_by))


def parse_prefer(text: str) -> Tuple[str, ...]:
    """"dub,original+subs,original" -> a tuple; an unknown, empty or repeated kind is an error."""
    kinds = tuple(k.strip().lower() for k in text.split(","))
    bad = [k for k in kinds if k not in KINDS]
    if not text.strip() or bad or len(set(kinds)) != len(kinds):
        raise ValueError(f"{text!r} is not a list of {', '.join(KINDS)} (each at most once)")
    return kinds


def _setting(library: str, name: str, flag: str, cli: Optional[str], env, files) -> Tuple[Optional[str], str]:
    """(value, where it came from): the flag (even an empty one, which is then an error), then
    PLT_REDUCE_<LIBRARY>_<NAME>, then PLT_REDUCE_<NAME>."""
    if cli is not None:
        return cli, f"{flag} / PLT_REDUCE_{name}"
    for key in (f"PLT_REDUCE_{library.upper()}_{name}", f"PLT_REDUCE_{name}"):
        value = get_setting(key, None, env, files)
        if value:
            return value, key
    return None, f"{flag} / PLT_REDUCE_{name}"


def load_settings(library: str, language: Optional[str] = None, prefer: Optional[str] = None, rank_by: Optional[str] = None,
                  env: Optional[Mapping[str, str]] = None, files: Optional[Iterable[Path]] = None, censor: Optional[str] = None,
                  sources: Optional[str] = None, min_length: Optional[str] = None) -> Settings:
    """The flag wins, then the environment, then the .env files, then the defaults; for the ranking settings a
    per-library key (PLT_REDUCE_TV_CENSOR) wins over the global one (PLT_REDUCE_CENSOR). A bad value is an error
    that names where it came from."""
    raw = get_setting("PLT_LANGUAGE", language, env, files) or "en"
    code = language_code(raw) or ""
    if not LANGUAGE_RE.fullmatch(code):
        raise ValueError(f"--language / PLT_LANGUAGE: {raw!r} is not a language code such as en")
    name = PREFER_SETTING[library]
    raw = get_setting(name, prefer, env, files)
    try:
        order = parse_prefer(raw) if raw else DEFAULT_PREFER[library]
    except ValueError as err:
        raise ValueError(f"--prefer / {name}: {err}") from None
    values = {}
    for field_, name, flag, cli, parse in (
        ("rank_by", "RANK_BY", "--rank-by", rank_by, parse_rank_by),
        ("censor", "CENSOR", "--censor", censor, lambda t: parse_order(t, CENSOR_TAGS)),
        ("sources", "SOURCES", "--sources", sources, lambda t: parse_order(t, SOURCES)),
        ("min_length", "MIN_LENGTH", "--min-length", min_length, parse_min_length),
    ):
        raw, source = _setting(library, name, flag, cli, env, files)
        if raw is not None:
            try:
                values[field_] = parse(raw)
            except ValueError as err:
                raise ValueError(f"{source}: {err}") from None
            if field_ == "rank_by":
                rank_source, named = source, {s.strip().lower() for s in raw.split(",")}
    for step, field_, name in (("censor", "censor", "--censor / PLT_REDUCE_CENSOR"), ("source", "sources", "--sources / PLT_REDUCE_SOURCES")):
        if "rank_by" in values and step in named and values.get(field_) is None:
            raise ValueError(f"{rank_source}: {step!r} is in the order, but {name} is off; give it an order too")
    return Settings(language=code, prefer=order, **values)


def load_workers(cli: Optional[str] = None, env: Optional[Mapping[str, str]] = None, files: Optional[Iterable[Path]] = None) -> int:
    """How many files ffprobe reads at once: --workers, then PLT_WORKERS, else 8."""
    raw = get_setting("PLT_WORKERS", cli, env, files)
    if raw is None:
        return WORKERS
    try:
        workers = int(raw)
    except ValueError:
        workers = 0
    if not 1 <= workers <= MAX_WORKERS:
        raise ValueError(f"--workers / PLT_WORKERS: {raw!r} is not a number from 1 to {MAX_WORKERS}")
    return workers


@dataclass
class Copy:
    path: Path
    rel: str  # relative to the library
    local: str = ""  # relative to the show or movie folder: where tags are read, never from the folder's own name
    info: Optional[MediaFile] = None
    sidecars: List[Path] = field(default_factory=list)
    kind: Optional[str] = None  # None: the audio language is not known
    short: bool = False  # shorter than the share of the longest copy that counts as playing to the end


class Unknown(Exception):
    def __init__(self, copy: Copy):
        self.copy = copy


def _walk(folder: Path, trash: Path) -> Tuple[List[Path], List[Path]]:
    """(videos, subtitles) in the folder; hidden, extras, sample and trash folders and sample files are left out."""
    videos, subtitles = [], []
    trash = Path(trash).resolve()

    def fail(err: OSError) -> None:
        raise err  # an unreadable folder must not look like one without duplicates

    for dirpath, dirnames, filenames in os.walk(folder, onerror=fail):
        dirnames[:] = sorted(d for d in dirnames if not d.startswith(".") and d.lower() not in EXTRAS
                             and Path(dirpath, d).resolve() != trash)
        for name in sorted(filenames):
            path = Path(dirpath, name)
            if name.startswith("."):
                continue
            if is_media_file(path) and not SAMPLE_RE.search(path.stem):
                videos.append(path)
            elif path.suffix.lower() in SUBTITLE_EXTENSIONS:
                subtitles.append(path)
    return videos, subtitles


def _copies(videos: List[Path], subtitles: List[Path], root: Path, folder: Path) -> Dict[Path, Copy]:
    """Each video with its subtitles: named after it in its folder, or in a folder named after it (Subs/<video>/)."""
    copies = {v: Copy(path=v, rel=v.relative_to(root).as_posix(), local=v.relative_to(folder).as_posix()) for v in videos}
    by_folder: Dict[Path, List[Path]] = {}
    by_stem: Dict[str, List[Path]] = {}
    for v in videos:
        by_folder.setdefault(v.parent, []).append(v)
        by_stem.setdefault(v.stem, []).append(v)
    for sub in subtitles:
        owners = [v for v in by_folder.get(sub.parent, []) if sub.name.startswith(v.stem + ".")]
        if not owners and len(by_stem.get(sub.parent.name, [])) == 1:
            owners = by_stem[sub.parent.name]
        if owners:
            copies[max(owners, key=lambda v: len(v.stem))].sidecars.append(sub)  # the longest name that fits
    return copies


ABSOLUTE = -1  # the "season" of an anime episode with an absolute number ("Show - 05")


def _episode(name: str) -> Optional[Tuple[int, FrozenSet[int], int]]:
    """(season, episodes, part) of a file name; part 0 when it has none."""
    match = PART_RE.search(name)
    part = int(match.group(1)) if match else 0
    match = SXE_RE.search(name)
    if match:
        return int(match.group(1)), frozenset(int(n) for n in re.findall(r"\d+", match.group(2))), part
    match = NXN_RE.search(name)
    if match:
        return int(match.group(1)), frozenset({int(match.group(2))}), part
    match = EPISODE_ONLY_RE.search(name)
    if match:
        return ABSOLUTE, frozenset({int(match.group(1) or match.group(2))}), part
    return None


def _label(season: int, episodes: FrozenSet[int], part: int = 0) -> str:
    first, last = min(episodes), max(episodes)
    text = (f"S{season:02d}" if season != ABSOLUTE else "") + f"E{first:02d}" + (f"-E{last:02d}" if last != first else "")
    return text + (f" part {part}" if part else "")


Groups = List[Tuple[str, List[Copy]]]
Found = Tuple[Groups, List[str], Optional[str]]  # (groups of copies, problems, a note that replaces "no duplicates")


def show_groups(show: Path, root: Path, trash: Path) -> Found:
    """(groups of copies of the same season, episode and part in one show folder, problems, None)."""
    videos, subtitles = _walk(show, trash)
    copies = _copies(videos, subtitles, root, show)
    keys: Dict[Tuple[int, FrozenSet[int], int], List[Copy]] = {}
    for video in videos:
        key = _episode(video.name)
        if key is not None:
            keys.setdefault(key, []).append(copies[video])
    holders: Dict[Tuple[int, int, int], set] = {}  # (season, episode, part) -> the keys that hold that episode
    for key in keys:
        for number in key[1]:
            holders.setdefault((key[0], number, key[2]), set()).add(key)
    groups: List[Tuple[str, List[Copy]]] = []
    problems: List[str] = []
    for key, group in sorted(keys.items(), key=lambda kv: (kv[0][0], min(kv[0][1]), kv[0][2], len(kv[0][1]))):
        season, episodes, part = key
        if any(len(holders[(season, n, part)]) > 1 for n in episodes):  # a multi-episode file overlaps others
            if len(episodes) > 1:
                problems.append(f"{_label(season, episodes, part)}: a multi-episode file overlaps single episodes")
            continue
        if len(group) > 1:
            groups.append((_label(season, episodes, part), group))
    return groups, problems, None


def plan_show(show: Path, root: Path, trash: Path, settings: Settings, probe: Optional[Callable[[Path], Optional[MediaFile]]]) -> Decision:
    """Copies of the same season, episode and part in one show folder; the best stays."""
    return _decide(show, root, trash, settings, probe, *show_groups(show, root, trash))


def _movie_key(stem: str) -> str:
    """The movie a file name gives, without release tags, resolution or edition: "Movie (2020)"."""
    name = EDITION_RE.sub(" ", stem)
    return squash(re.sub(r"\s*\[\d{3,4}p\]$", "", clean_name(name)))


PARTS = "the videos are parts of one movie"


def movie_groups(folder: Path, root: Path, trash: Path) -> Found:
    """(groups of copies of one movie and edition in the folder itself, no problems, a note). The parts of a
    movie (cd1, cd2) are not copies: then there are no groups and the note is PARTS."""
    found, subtitles = _walk(folder, trash)
    videos = [v for v in found if v.parent == Path(folder)]  # a subfolder may hold another movie
    copies = _copies(videos, subtitles, root, folder)
    parts = {int(m.group(1)) for v in videos for m in [PART_RE.search(v.stem)] if m}
    if len(parts) > 1:
        return [], [], PARTS
    movies: Dict[Tuple[str, str], List[Copy]] = {}
    for video in videos:
        match = EDITION_RE.search(video.stem)
        edition = re.sub(r"[^a-z0-9]", "", (match.group(1) or match.group(2)).lower()) if match else ""
        movies.setdefault((_movie_key(video.stem), edition), []).append(copies[video])
    return [(edition, group) for (_, edition), group in sorted(movies.items()) if len(group) > 1], [], None


def plan_movie(folder: Path, root: Path, trash: Path, settings: Settings, probe: Optional[Callable[[Path], Optional[MediaFile]]]) -> Decision:
    """Copies of one movie and edition in the folder itself; the parts of a movie (cd1, cd2) are not copies."""
    return _decide(folder, root, trash, settings, probe, *movie_groups(folder, root, trash))


def plan_library(folders: List[Path], library: str, root: Path, trash: Path, settings: Settings, probe) -> List[Decision]:
    """Every folder's decision. The copies of every folder are found first, so a Prober can read them all with
    its workers at once (probe.prefetch) before any folder is decided; one unreadable folder is an error."""
    find = movie_groups if library == "movies" else show_groups
    found = []
    for folder in folders:
        try:
            found.append((folder, find(folder, root, trash)))
        except OSError as err:  # one unreadable folder must not stop the run
            found.append((folder, err))
    if probe is not None and hasattr(probe, "prefetch"):
        probe.prefetch(c.path for _, item in found if not isinstance(item, OSError) for _, group in item[0] for c in group)
    decisions = []
    for folder, item in found:
        if isinstance(item, OSError):
            decisions.append(Decision(folder=folder.name, path=str(folder), status="error", reason=str(item)))
        else:
            decisions.append(_decide(folder, root, trash, settings, probe, *item))
    return decisions


def movie_folders(root: Path) -> List[Path]:
    """The movie folders of a library, inside year folders too. The root is one movie only when it has
    videos and no other folders; loose videos next to movie folders are not compared."""
    root = Path(root)

    def subfolders(folder: Path) -> List[Path]:
        return sorted((c for c in folder.iterdir() if c.is_dir() and not c.name.startswith(".")), key=lambda p: p.name.lower())

    children = subfolders(root)
    has_video = any(c.is_file() and is_media_file(c) for c in root.iterdir())
    if has_video and all(c.name.lower() in EXTRAS for c in children):
        return [root]
    found = []
    for child in children:
        found.extend(subfolders(child) if is_year_folder(child) else [child])
    return found


def _decide(folder: Path, root: Path, trash: Path, settings: Settings, probe, groups: List[Tuple[str, List[Copy]]],
            problems: List[str], note: Optional[str] = None) -> Decision:
    decision = Decision(folder=folder.name, path=str(folder), status="ok", reason=note or "no duplicates", decided_by="rules")
    try:
        prefix = Path(trash).relative_to(root).as_posix()
    except ValueError:
        prefix = str(trash)  # a trash folder outside the library: the moves name it in full
    moves: List[Dict[str, str]] = []
    kept: List[Dict[str, str]] = []
    losers = 0

    def tell(label: str, text: str) -> str:
        return f"{label}: {text}" if label else text

    questions: List[dict] = []
    open_ended = bool(problems)  # a problem with nothing to choose from (a multi-episode file) cannot be reviewed

    def to_trash(copy: Copy) -> Optional[List[Dict[str, str]]]:
        """The moves that put a copy and its subtitles in the trash; None when a target exists."""
        found = []
        for path in [copy.path, *copy.sidecars]:
            rel = path.relative_to(root).as_posix()
            target = f"{prefix}/{rel}"
            if os.path.lexists(Path(root, target)):
                return None
            found.append({"from": rel, "to": target})
        return found

    for label, group in groups:
        try:
            best, others, tied = _best(group, settings, probe)
        except _Problem as err:
            problems.append(tell(label, str(err)))
            options = []
            for keep in sorted(group, key=lambda c: c.rel):
                trashed = [to_trash(o) for o in group if o is not keep]
                if any(t is None for t in trashed):
                    options = []
                    break
                options.append({"label": f"keep {keep.local} ({_size(keep.path)})", "moves": [m for t in trashed for m in t]})
            if options:
                questions.append({"question": tell(label, str(err)), "options": options})
            else:
                open_ended = True
            continue
        kept.append({"file": best.rel, "reason": f"kept {label + ' ' if label else ''}{_describe(best, settings)}; "
                                                f"trash {', '.join(_describe(o, settings) for o in others)}"
                                                + ("; the copies are equal, the first stays" if tied else "")})
        for loser in others:
            losers += 1
            trashed = to_trash(loser)
            if trashed is None:
                problems.append(tell(label, f"{prefix}/{loser.rel} already exists"))
                open_ended = True
                continue
            moves.extend(trashed)
    if problems:
        decision.status = "needs_you"
        decision.reason = problems[0] + (f" (and {len(problems) - 1} more)" if len(problems) > 1 else "")
        if questions and not open_ended:
            decision.choices = {"status": "move", "moves": moves, "questions": questions}
        return decision
    if moves:
        decision.status, decision.moves, decision.skipped = "move", moves, kept
        decision.reason = f"{losers} duplicate{'s' if losers != 1 else ''} -> {prefix}"
    return decision


class _Problem(Exception):
    pass


def _size(path: Path) -> str:
    try:
        size = path.stat().st_size
    except OSError:
        return "size unknown"
    for unit in ("bytes", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{size} {unit}" if unit == "bytes" else f"{size:.1f} {unit}"
        size /= 1024
    return f"{size} bytes"


def _describe(copy: Copy, settings: Settings) -> str:
    """"1080p original+subs", with the censor tag and source when they count, and "(short)" for a short copy."""
    words = [f"{copy.info.height}p", copy.kind or "unknown language"]
    if settings.censor is not None:
        words.append(censor_of(copy.local))
    if settings.sources is not None:
        words.append(source_of(copy.local) or "unknown source")
    return " ".join(words) + (" (short)" if copy.short else "")


def first(copies: Iterable[Copy]) -> Copy:
    """Of copies that are the same to you, the one that stays: the shortest path ("Show.S01E01.mkv", not ".1.mkv")."""
    return min(copies, key=lambda c: (len(c.rel), c.rel))


def _best(group: List[Copy], settings: Settings, probe) -> Tuple[Copy, List[Copy], bool]:
    """The copy that beats every other one (of copies that tie on every rule, the first), the others, and
    whether it tied."""
    if probe is None:
        raise _Problem("ffprobe is not installed")
    for copy in group:
        copy.info = probe(copy.path)
        if copy.info is None:
            raise _Problem(f"{copy.rel} could not be read with ffprobe")
    _kinds(group, settings)
    longest = max(c.info.duration for c in group)
    rank = {kind: i for i, kind in enumerate(settings.prefer)}

    def language(c: Copy):
        if c.kind is None:
            raise Unknown(c)
        return -rank.get(c.kind, len(settings.prefer))

    for copy in group:
        copy.short = copy.info.duration < settings.min_length * longest

    def ranked(order: Tuple[str, ...], value: Callable[[Copy], Optional[str]]):
        place = {name: i for i, name in enumerate(order)}
        return lambda c: -place.get(value(c), len(order))  # a name left out of the order ranks after the listed ones

    steps = {"language": language, "resolution": lambda c: c.info.height}
    if settings.censor is not None:
        steps["censor"] = ranked(settings.censor, lambda c: censor_of(c.local))
    if settings.sources is not None:
        steps["source"] = ranked(settings.sources, lambda c: source_of(c.local))
    criteria = [lambda c: not c.short]
    criteria += [steps[step] for step in settings.rank_by if step in steps]
    criteria += [lambda c: c.info.hdr, lambda c: c.info.codec.lower() in BETTER_CODECS, lambda c: c.info.size]

    def compare(a: Copy, b: Copy) -> int:
        for criterion in criteria:
            va, vb = criterion(a), criterion(b)
            if va != vb:
                return 1 if va > vb else -1
        return 0

    try:
        best = group[0]
        for copy in group[1:]:
            if compare(copy, best) > 0:
                best = copy
        tied = [c for c in group if c is best or compare(c, best) == 0]
        best = first(tied)
        others = [c for c in group if c is not best]
    except Unknown as err:
        raise _Problem(f"the audio language of {err.copy.rel} is not known") from None
    return best, others, len(tied) > 1


def rank_copies(paths: List[Path], settings: Settings, probe) -> Optional[Path]:
    """The best of copies of one episode by the duplicates rules, or None when the rules cannot tell."""
    copies = [Copy(path=p, rel=p.as_posix(), local=p.name) for p in paths]
    try:
        return _best(copies, settings, probe)[0].path
    except _Problem:
        return None


def _kinds(group: List[Copy], settings: Settings) -> None:
    """Each copy's best kind by your order; None when its audio language is not known."""
    user = settings.language
    foreign = {lang for c in group for lang in c.info.audio if lang and lang != user}
    rank = {kind: i for i, kind in enumerate(settings.prefer)}
    for copy in group:
        known = [lang for lang in copy.info.audio if lang]
        if not foreign:
            copy.kind = "original"  # no copy has another language (an untagged one included): resolution decides
            continue
        if not known:
            copy.kind = None
            continue
        options = []
        if user in known:
            options.append("dub")
        if any(lang != user for lang in known):
            options.append("original")
            if user in copy.info.subtitles or any(_sidecar_language(s, copy.path) == user for s in copy.sidecars):
                options.append("original+subs")
            if HARDSUB_RE.search(copy.path.stem):
                options.append("original+burned")
        copy.kind = min(options, key=lambda k: rank.get(k, len(settings.prefer)))


def _sidecar_language(sub: Path, video: Path) -> Optional[str]:
    """The language a subtitle's name gives after its video's name ("Show.S01E01.en.srt" -> "en")."""
    for word in sub.name[len(video.stem) + 1:].rsplit(".", 1)[0].split("."):
        code = language_code(word)
        if code and LANGUAGE_RE.fullmatch(code) and len(word) <= 3:
            return code
    return None
