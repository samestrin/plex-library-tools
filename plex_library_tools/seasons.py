"""plex_make_seasons' rules: put each episode, and its subtitles, in its season folder.

Videos anywhere in a show folder move to `Season N/` (an existing `Season 01` or
`Specials` folder is used). Samples stay, subtitles go with their episode, and a
folder that holds only archives is flagged. Nothing is written over or deleted;
only a folder that the moves left empty is removed.
"""

from __future__ import annotations

import errno
import os
import re
from pathlib import Path, PurePosixPath
from typing import Dict, List, Optional, Tuple

from .evidence.episodes import NXN_RE, SEASON_DIR_RE, SXE_RE, is_media_file
from .models import Decision

SUBTITLE_EXTENSIONS = {".srt", ".ass", ".ssa", ".vtt", ".sub", ".idx", ".sup"}
ARCHIVE_RE = re.compile(r"\.(?:rar|r\d{2}|zip|7z)$", re.IGNORECASE)
SAMPLE_RE = re.compile(r"(?:^|[-._ \[(])sample(?:$|[-._ \])])", re.IGNORECASE)


def season_of(name: str) -> Optional[int]:
    """The season a file name gives ("S01E02", "1x02"), or None."""
    match = SXE_RE.search(name) or NXN_RE.search(name)
    return int(match.group(1)) if match else None


def _season_dir(name: str) -> Optional[int]:
    if name.lower() == "specials":
        return 0
    match = SEASON_DIR_RE.match(name)
    return int(match.group(1) or match.group(2)) if match else None


def _is_sample(rel: PurePosixPath) -> bool:
    return any(part.lower() in ("sample", "samples") for part in rel.parts[:-1]) or bool(SAMPLE_RE.search(rel.stem))


def _files(show: Path) -> List[PurePosixPath]:
    """Every file in the show folder, relative to it; hidden files and folders are skipped."""
    found = []

    def fail(err: OSError) -> None:
        raise err  # an unreadable folder must not look like an empty one

    for dirpath, dirnames, filenames in os.walk(show, onerror=fail):
        dirnames[:] = sorted(d for d in dirnames if not d.startswith("."))
        for name in sorted(filenames):
            if not name.startswith("."):
                found.append(PurePosixPath(Path(dirpath, name).relative_to(show).as_posix()))
    return found


def plan_show(show: Path, base: Optional[Path] = None) -> Decision:
    """What to move in one show folder, or why nothing moves. Moves are relative to `base` (the show by default)."""
    show = Path(show)
    prefix = PurePosixPath(show.relative_to(base).as_posix()) if base is not None and Path(base) != show else PurePosixPath()
    decision = Decision(folder=show.name, path=str(show), status="ok", reason="every episode is in its season folder", decided_by="rules")
    files = _files(show)
    seasons: Dict[int, str] = {}  # season -> the folder that holds it now
    for child in sorted(show.iterdir()):
        if child.is_dir() and not child.name.startswith("."):
            number = _season_dir(child.name)
            if number is not None:
                seasons.setdefault(number, child.name)

    def target_dir(season: int) -> str:
        return seasons.get(season) or ("Specials" if season == 0 and "Specials" in seasons.values() else f"Season {season}")

    def placed(rel: PurePosixPath) -> bool:
        """In a season folder of the show, and the right one when the name gives a season."""
        if len(rel.parts) != 2:
            return False
        folder, named = _season_dir(rel.parts[0]), season_of(rel.name)
        return folder is not None and (named is None or named == folder)

    videos = [f for f in files if is_media_file(Path(f.name)) and not _is_sample(f)]
    archives = [f for f in files if ARCHIVE_RE.search(f.name)]
    if not videos:
        if archives:
            decision.status, decision.reason = "archives", "archives, no video: extract them first"
        else:
            decision.reason = "no video"
        return decision

    moves: List[Tuple[PurePosixPath, PurePosixPath]] = []
    video_target: Dict[str, PurePosixPath] = {}  # a video's name without extension -> its new folder
    for video in videos:
        season = season_of(video.name)
        if placed(video):
            video_target[video.stem] = video.parent
            continue
        if season is None:
            decision.skipped.append({"file": str(video), "reason": "no season number"})
            continue
        folder = PurePosixPath(target_dir(season))
        video_target[video.stem] = folder
        moves.append((video, folder / video.name))

    subtitles = 0
    for sub in (f for f in files if f.suffix.lower() in SUBTITLE_EXTENSIONS and not _is_sample(f)):
        if placed(sub):
            continue
        target = _subtitle_target(sub, video_target, target_dir)
        if target is None:
            decision.skipped.append({"file": str(sub), "reason": "no episode to go with"})
            continue
        moves.append((sub, target))
        subtitles += 1

    problem = _clash(show, moves)
    if problem:
        decision.status, decision.reason = "needs_you", problem
        return decision
    if not moves:
        unsorted = sum(1 for s in decision.skipped if s["reason"] == "no season number")
        if unsorted:
            decision.status = "needs_you"
            decision.reason = f"{unsorted} video{'s have' if unsorted != 1 else ' has'} no season number; they stay where they are"
        return decision
    decision.status = "move"
    decision.moves = [{"from": str(prefix / src), "to": str(prefix / dst)} for src, dst in moves]
    numbers = sorted({n for _, dst in moves for n in [_season_dir(dst.parts[0])] if n is not None})
    span = str(numbers[0]) if len(numbers) == 1 else f"{numbers[0]}-{numbers[-1]}"
    count = len(moves)
    decision.reason = f"{count} file{'s' if count != 1 else ''} into Season {span}"
    if subtitles:
        decision.reason += f" ({subtitles} subtitle{'s' if subtitles != 1 else ''})"
    if archives:
        decision.reason += f"; archives left in place: {', '.join(str(a) for a in archives[:3])}"
    return decision


def _subtitle_target(sub: PurePosixPath, video_target: Dict[str, PurePosixPath], target_dir) -> Optional[PurePosixPath]:
    # 1. Named after its video: "Show.S01E01.en.srt" goes with "Show.S01E01".
    for stem in sorted(video_target, key=len, reverse=True):
        if sub.name.startswith(stem + ".") or sub.stem == stem:
            return video_target[stem] / sub.name
    # 2. In a folder named after its video: "Subs/Show.S01E01/2_English.srt" -> "Show.S01E01.2_English.srt".
    parent = sub.parent.name
    if parent in video_target:
        return video_target[parent] / f"{parent}.{sub.name}"
    # 3. Its own season number.
    season = season_of(sub.name)
    return PurePosixPath(target_dir(season)) / sub.name if season is not None else None


def _clash(show: Path, moves: List[Tuple[PurePosixPath, PurePosixPath]]) -> Optional[str]:
    seen: Dict[str, PurePosixPath] = {}  # target, without case -> the file that goes there
    for src, dst in moves:
        key = dst.as_posix().lower()
        if key in seen:
            return f"two files would both be {dst}: {seen[key]} and {src}"
        if os.path.lexists(show / dst):
            return f"{dst} already exists; {src} would replace it"
        seen[key] = src
    return None


def move_no_replace(src: Path, dst: Path) -> None:
    """Move a file without ever replacing one: a hard link fails if the target exists, then the old name goes."""
    try:
        os.link(src, dst)
    except OSError as err:
        if err.errno == errno.EEXIST:
            raise
        if os.path.lexists(dst):  # no hard links here (some network shares): check, then rename
            raise FileExistsError(errno.EEXIST, "already exists", str(dst)) from None
        os.rename(src, dst)
        return
    os.unlink(src)


def apply_moves(decision: Decision, base: Optional[Path] = None) -> None:
    """Make the moves; a target that exists by now stops the run, and the error says how many files moved."""
    root = Path(base) if base is not None else Path(decision.path)
    for done, move in enumerate(decision.moves):
        src, dst = root / move["from"], root / move["to"]
        try:
            dst.parent.mkdir(parents=True, exist_ok=True)  # the trash keeps the library's folders
            move_no_replace(src, dst)
        except OSError as err:
            raise OSError(err.errno, f"{done} of {len(decision.moves)} files were moved; {move['to']}: {err.strerror or err}") from err


def remove_emptied(decision: Decision, root: Path) -> None:
    """Remove the folders the moves left empty, up to (not including) the decision's own folder."""
    top = Path(decision.path)
    emptied = {(Path(root) / m["from"]).parent for m in decision.moves}
    for folder in sorted(emptied, key=lambda p: len(p.parts), reverse=True):
        while folder != top and top in folder.parents:
            try:
                folder.rmdir()  # only an empty folder can be removed
            except OSError:
                break
            folder = folder.parent


def apply_seasons(decision: Decision, base: Optional[Path] = None) -> None:
    """Make the moves, then remove the release folders they left empty."""
    root = Path(base) if base is not None else Path(decision.path)
    apply_moves(decision, root)
    remove_emptied(decision, root)
