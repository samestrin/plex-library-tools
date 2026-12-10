"""plex_make_shows: gather loose episode releases into one folder per show."""

from __future__ import annotations

from pathlib import Path
from typing import List, Optional

from ..seasons import apply_moves
from ..shows import plan_library
from . import common, runner

PROG = "plex_make_shows"
DESCRIPTION = (
    "Gather loose episode releases (Show.S01, Show.S01E02.mkv, [Group] Show - 05) into one folder per show: "
    "the show folder that is already there (Ashfall (2014)), or a new one with the clean title. Run "
    "plex_make_all_seasons next. Nothing is written over or deleted. Without --execute, nothing is changed."
)


def build_parser():
    return common.base_parser(PROG, DESCRIPTION, "the folder that holds the releases and show folders (default: .)",
                              ("/mnt/downloads --verbose         every release that would move",))


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    root = Path(args.path).expanduser().resolve()
    if not root.is_dir():
        return common.not_a_folder(args, PROG, root)
    return runner.run_plans(args, PROG, root, lambda: plan_library(root), lambda d: apply_moves(d, root),
                            "Move releases for {n} show(s)?", "shows")
