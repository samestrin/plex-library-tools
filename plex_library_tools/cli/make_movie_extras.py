"""plex_make_movie_extras: move each movie's extras into the folders Plex reads for them."""

from __future__ import annotations

import shutil
import sys
from pathlib import Path
from typing import List, Optional

from ..evidence.media import probe_file
from ..extras import apply_extras, movie_targets, plan_movie
from ..models import Decision
from . import common, runner

PROG = "plex_make_movie_extras"
DESCRIPTION = (
    "Move each movie's extras into the folders Plex reads for them (Trailers, Featurettes, Deleted Scenes, Behind The "
    "Scenes, Interviews, Scenes, Shorts, Other): videos in Extras, Bonus or Special Features folders, and loose videos "
    "whose names say trailer, interview and the like. Each keeps its name and takes its subtitles along. The movie, its "
    "parts and editions never move, and nothing is written over. Without --execute, nothing is changed."
)


def build_parser():
    return common.base_parser(PROG, DESCRIPTION, "a movie library, or one movie folder (default: .)",
                              ("/mnt/media/Movies --verbose       every file that would move",))


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    root = Path(args.path).expanduser().resolve()
    if not root.is_dir():
        return common.not_a_folder(args, PROG, root)
    measure = None
    if shutil.which("ffprobe"):
        def measure(path: Path) -> Optional[float]:
            info = probe_file(path)
            return info.duration if info else None
    else:
        print(f"{PROG}: ffprobe is not installed: file sizes stand in for video lengths", file=sys.stderr)
    try:
        targets = movie_targets(root)
    except OSError as err:
        return common.fail(args, PROG, common.EXIT_ERROR, f"cannot read {root}: {err}")
    base = root.parent if targets == [root] else root

    def plan() -> List[Decision]:
        decisions = []
        for folder in targets:
            try:
                decisions.append(plan_movie(folder, base, measure))
            except OSError as err:  # one unreadable folder must not stop the run
                decisions.append(Decision(folder=folder.name, path=str(folder), status="error", reason=str(err)))
        return decisions

    return runner.run_plans(args, PROG, root, plan, lambda d: apply_extras(d, base), "Move the extras of {n} movie(s)?", "movies")
