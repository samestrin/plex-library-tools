"""plex_make_seasons and plex_make_all_seasons: put each episode, and its subtitles, in its season folder."""

from __future__ import annotations

from pathlib import Path
from typing import List, Optional

from ..models import Decision
from ..seasons import apply_seasons, plan_show
from . import common, runner

PROG_ONE = "plex_make_seasons"
PROG_ALL = "plex_make_all_seasons"
DESCRIPTION = (
    "Move each episode into its season folder (Season 1, or the Season 01 or Specials folder the show already has), "
    "with its subtitles. Samples stay where they are, a folder with archives and no video is flagged, and nothing "
    "is written over or deleted; a release folder the moves leave empty is removed. Without --execute, nothing is changed."
)
PATH_HELP = {
    PROG_ONE: "one show folder (default: .)",
    PROG_ALL: "a library folder; each subfolder is a show (default: .)",
}


def build_parser(prog: str):
    return common.base_parser(prog, DESCRIPTION, PATH_HELP[prog], ("/mnt/media/TV/Show --verbose   every file that would move",))


def _plan(shows: List[Path], base: Path) -> List[Decision]:
    decisions = []
    for show in shows:
        try:
            decisions.append(plan_show(show, base))
        except OSError as err:  # one unreadable show must not stop the run
            decisions.append(Decision(folder=show.name, path=str(show), status="error", reason=str(err)))
    return decisions


def _main(prog: str, argv: Optional[List[str]], library: bool) -> int:
    args = build_parser(prog).parse_args(argv)
    root = Path(args.path).expanduser().resolve()
    if not root.is_dir():
        return common.not_a_folder(args, prog, root)

    def plan() -> List[Decision]:
        shows = sorted((c for c in root.iterdir() if c.is_dir() and not c.name.startswith(".")), key=lambda p: p.name.lower()) if library else [root]
        return _plan(shows, root)

    return runner.run_plans(args, prog, root, plan, lambda d: apply_seasons(d, root), "Move files in {n} folder(s)?", "folders")


def main_one(argv: Optional[List[str]] = None) -> int:
    return _main(PROG_ONE, argv, library=False)


def main_all(argv: Optional[List[str]] = None) -> int:
    return _main(PROG_ALL, argv, library=True)
