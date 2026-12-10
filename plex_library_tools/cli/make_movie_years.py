"""plex_make_movie_years: move each movie folder into a folder named after its year."""

from __future__ import annotations

from pathlib import Path
from typing import List, Optional

from ..seasons import apply_moves
from ..years import plan_library
from . import common, runner

PROG = "plex_make_movie_years"
DESCRIPTION = (
    "Move each movie folder into a folder named after its year: Saltmere (2021) -> 2021/Saltmere (2021). The year is the "
    "last (YYYY) in the name. Run plex_correct_dirs first. Nothing is written over. Without --execute, nothing is changed."
)


def build_parser():
    return common.base_parser(PROG, DESCRIPTION, "the movie library; each subfolder is a movie (default: .)",
                              ("/mnt/media/Movies --verbose       the reason for each move",))


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    root = Path(args.path).expanduser().resolve()
    if not root.is_dir():
        return common.not_a_folder(args, PROG, root)
    return runner.run_plans(args, PROG, root, lambda: plan_library(root), lambda d: apply_moves(d, root),
                            "Move {n} movie folder(s)?", "movies")
