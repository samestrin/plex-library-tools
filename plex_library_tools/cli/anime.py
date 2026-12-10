"""plex_correct_anime_dirs: name anime folders `Title (Year)` from evidence, with AniList as a source."""

from __future__ import annotations

import argparse
import json
import sqlite3
from pathlib import Path
from typing import List, Optional, Tuple

from ..net.cache import Cache
from ..net.http import Http
from ..overrides import TARGET_RE, Overrides, OverridesError
from ..scoring import ANIME_ACCEPT, safe_title, target_name
from ..sources.anilist import AniList
from . import common, runner, tv

PROG = "plex_correct_anime_dirs"
DESCRIPTION = (
    "Rename anime folders to `Title (Year)`. Each folder's name and files are compared with AniList (no key "
    "needed), and with TMDB and TVDB when their keys are set; a folder is renamed only when the evidence picks "
    "one show clearly. Without --execute, nothing is changed."
)
OLD_NAMESPACE = "plex_anime_overrides"  # where the old media-library-tools script kept its overrides


def old_cache_path() -> Path:
    return Path.home() / ".cache" / "media-library-tools" / "cache.db"


def build_parser() -> argparse.ArgumentParser:
    parser = common.build_parser(PROG, DESCRIPTION)
    parser.add_argument(
        "--import-overrides", nargs="?", const="", metavar="PATH",
        help="copy the overrides of the old media-library-tools script (default ~/.cache/media-library-tools/cache.db); "
             "the old file is only read, and overrides you already set are kept",
    )
    return parser


def make_sources(args, cache: Cache):
    """AniList always; TMDB and TVDB too when there is a key, for their season lists."""
    order = {"tmdb": 0, "tvdb": 1}  # TMDB's name and year are the ones Plex shows
    return [AniList(Http(), cache), *sorted(tv.make_sources(args, cache), key=lambda s: order[s.name])]


def read_old_overrides(path: Path) -> Tuple[List[Tuple[str, str]], List[Tuple[str, str]]]:
    """The old overrides as (folder, target), and the rows that could not be read, with the reason."""
    db = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
    try:
        rows = db.execute("SELECT key, value FROM cache WHERE namespace = ? ORDER BY key", (OLD_NAMESPACE,)).fetchall()
    finally:
        db.close()
    good, bad = [], []
    for key, value in rows:
        try:
            target = json.loads(value).get("value")
        except (ValueError, AttributeError):
            target = None
        if isinstance(target, str) and target:
            good.append((key, safe_target(target)))
        else:
            bad.append((key, "the stored value can't be read"))
    return good, bad


def safe_target(target: str) -> str:
    """The old script kept names such as "Re:Lumen"; they are made safe the way database titles are."""
    match = TARGET_RE.match(target)
    return target_name(match.group(1), int(match.group(2))) if match else safe_title(target)


def import_overrides(raw_path: str, args=None) -> int:
    path = Path(raw_path).expanduser() if raw_path else old_cache_path()
    if not path.is_file():
        return common.fail(args, PROG, common.EXIT_ERROR, f"{path} does not exist", f"Run `{PROG} --import-overrides <path-to-cache.db>`")
    try:
        entries, unreadable = read_old_overrides(path)
        added, skipped = Overrides(None, PROG).add_new(entries)
    except sqlite3.Error as err:
        return common.fail(args, PROG, common.EXIT_ERROR, f"cannot read {path}: {err}")
    except OverridesError as err:
        return common.fail(args, PROG, common.EXIT_ERROR, str(err))
    left = unreadable + skipped
    already = len(entries) - added - len(skipped)
    common.emit(args, {"imported": {"added": added, "skipped": len(left), "already": already, "file": str(path)},
                       "skipped": [{"folder": f, "reason": why} for f, why in left]},
                [f"skipped {folder}: {why}" for folder, why in left]
                + [f"{added} added, {len(left)} skipped, {already} already there (from {path})"])
    return common.EXIT_OK


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    if args.import_overrides is not None:
        return import_overrides(args.import_overrides, args)
    return runner.execute(args, PROG, make_sources, ANIME_ACCEPT)
