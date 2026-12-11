"""plex_make_seasons and plex_make_all_seasons: put each episode, and its subtitles, in its season folder."""

from __future__ import annotations

import shutil
import sys
from pathlib import Path
from typing import Callable, List, Optional

from ..evidence.media import Prober, probe_file
from ..models import Decision
from ..net.cache import Cache
from ..reduce import load_settings, load_workers, rank_copies
from ..seasons import TRASH, apply_seasons, plan_show
from . import common, runner

PROG_ONE = "plex_make_seasons"
PROG_ALL = "plex_make_all_seasons"
DESCRIPTION = (
    "Move each episode into its season folder (Season 1, or the Season 01 or Specials folder the show already has), "
    "with its subtitles. Samples stay where they are, a folder with archives and no video is flagged, and nothing "
    "is written over or deleted; a release folder the moves leave empty is removed. When two files would get the same "
    f"name, a byte-for-byte copy goes to {TRASH}; --preserve-best keeps the best of other copies. Without --execute, "
    "nothing is changed."
)
PATH_HELP = {
    PROG_ONE: "one show folder (default: .)",
    PROG_ALL: "a library folder; each subfolder is a show (default: .)",
}


def build_parser(prog: str):
    parser = common.base_parser(prog, DESCRIPTION, PATH_HELP[prog], (
        "/mnt/media/TV/Show --verbose   every file that would move",
        "PATH --execute --preserve-best   keep the best copy when copies clash",
    ))
    common.add_review(parser)
    group = parser.add_argument_group("Clashes", "When two files would get the same name in a season folder.")
    group.add_argument("--preserve-best", action="store_true",
                       help=f"keep the best copy by the plex_reduce_duplicates rules and move the others to {TRASH} "
                            "(needs ffprobe; without it, or when the rules cannot tell, the show needs you)")
    group.add_argument("--library", choices=("tv", "anime"), default="tv",
                       help="with --preserve-best: whose duplicates settings rank the copies (default: tv)")
    return parser


Best = Callable[[List[Path]], Optional[Path]]


def _plan(shows: List[Path], base: Path, best: Optional[Best] = None) -> List[Decision]:
    decisions = []
    for show in shows:
        try:
            decisions.append(plan_show(show, base, best))
        except OSError as err:  # one unreadable show must not stop the run
            decisions.append(Decision(folder=show.name, path=str(show), status="error", reason=str(err)))
    return decisions


def _main(prog: str, argv: Optional[List[str]], library: bool) -> int:
    args = build_parser(prog).parse_args(argv)
    root = Path(args.path).expanduser().resolve()
    if not root.is_dir():
        return common.not_a_folder(args, prog, root)

    settings = workers = None
    if args.preserve_best:
        try:
            settings, workers = load_settings(args.library), load_workers()
        except ValueError as err:
            return common.fail(args, prog, common.EXIT_USAGE, str(err), "Run `plex_reduce_duplicates --help` for the values each setting takes")
        if shutil.which("ffprobe") is None:
            print(f"{prog}: ffprobe is not installed: --preserve-best cannot rank copies, and those shows need you", file=sys.stderr)
            settings = None

    def plan() -> List[Decision]:
        shows = sorted((c for c in root.iterdir() if c.is_dir() and not c.name.startswith(".")), key=lambda p: p.name.lower()) if library else [root]
        if settings is None:
            return _plan(shows, root)
        with Cache(common.cache_dir() / "cache.db") as cache:
            probe = Prober(probe_file, cache, workers)
            return _plan(shows, root, lambda paths: rank_copies(paths, settings, probe))

    return runner.run_plans(args, prog, root, plan, lambda d: apply_seasons(d, root), "Move files in {n} folder(s)?", "folders")


def main_one(argv: Optional[List[str]] = None) -> int:
    return _main(PROG_ONE, argv, library=False)


def main_all(argv: Optional[List[str]] = None) -> int:
    return _main(PROG_ALL, argv, library=True)
