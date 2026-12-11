"""plex_reduce_duplicates: keep the best copy of each episode or movie, and move the others to a trash folder."""

from __future__ import annotations

import shutil
import sys
from pathlib import Path
from typing import List, Optional

from ..evidence.media import Prober, probe_file
from ..evidence.text import fold
from ..models import Decision
from ..net.cache import Cache
from ..reduce import CENSOR_TAGS, KINDS, MAX_WORKERS, SOURCES, STEPS, WORKERS, load_settings, load_workers, movie_folders, plan_library
from ..seasons import apply_moves
from . import common, runner

PROG = "plex_reduce_duplicates"
DESCRIPTION = (
    "Find copies of the same episode (or movie) and keep the best one: it plays to the end, then wins on your "
    "language order and the resolution (and, when you set an order for them, censorship and source), then HDR, "
    "codec and size. The other copies move to a trash folder; nothing is deleted. Needs ffprobe. Without --execute, "
    "nothing is changed."
)


def build_parser():
    parser = common.base_parser(PROG, DESCRIPTION, "a library folder, or one show or movie folder (default: .)", (
        "/mnt/media/Anime --library anime --verbose   which copy stays and why",
        "/mnt/media/TV --censor uncensored,untagged,censored --rank-by censor  uncensored copies win first",
    ))
    common.add_review(parser)
    group = parser.add_argument_group("Duplicates")
    group.add_argument("--library", choices=("tv", "anime", "movies"), default="tv",
                       help="the kind of library; it picks the language order (default: tv)")
    group.add_argument("--prefer", metavar="ORDER",
                       help=f"the language order for this run, best first, from {', '.join(KINDS)} "
                            "(default: PLT_REDUCE_TV, PLT_REDUCE_ANIME or PLT_REDUCE_MOVIES)")
    group.add_argument("--rank-by", metavar="ORDER",
                       help=f"the order of the ranking steps, from {', '.join(STEPS)}; steps you leave out follow in "
                            "that order (default: PLT_REDUCE_RANK_BY, else language)")
    group.add_argument("--censor", metavar="ORDER",
                       help=f"rank by the censorship tag in the name, best first, from {', '.join(CENSOR_TAGS)}, or off "
                            "(default: PLT_REDUCE_CENSOR, else off)")
    group.add_argument("--sources", metavar="ORDER",
                       help=f"rank by the source in the name, best first, from {', '.join(SOURCES)}, or off; a source "
                            "you leave out ranks after the listed ones (default: PLT_REDUCE_SOURCES, else off)")
    group.add_argument("--min-length", metavar="SHARE",
                       help="a copy shorter than this share of the longest copy loses first; 0 turns it off "
                            "(default: PLT_REDUCE_MIN_LENGTH, else 0.9)")
    group.add_argument("--language", metavar="CODE", help="your language, such as en (default: PLT_LANGUAGE, else en)")
    group.add_argument("--trash", metavar="DIR", help="where the other copies go, with their folders (default: PATH/.plex_trash)")
    group.add_argument("--only", metavar="TEXT", help="only folders whose name holds TEXT (case and accents do not count)")
    group.add_argument("--workers", metavar="N",
                       help=f"files ffprobe reads at once, 1 to {MAX_WORKERS} (default: PLT_WORKERS, else {WORKERS})")
    group.add_argument("--no-cache", action="store_true", help="do not read or write the probe cache")
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    root = Path(args.path).expanduser().resolve()
    if not root.is_dir():
        return common.not_a_folder(args, PROG, root)
    if args.only is not None and not args.only.strip():
        return common.fail(args, PROG, common.EXIT_USAGE, "--only needs a text to look for", f'Run `{PROG} <folder> --only "<text>"`')
    try:
        settings = load_settings(args.library, args.language, args.prefer, args.rank_by, censor=args.censor,
                                 sources=args.sources, min_length=args.min_length)
        workers = load_workers(args.workers)
    except ValueError as err:
        return common.fail(args, PROG, common.EXIT_USAGE, str(err), f"Run `{PROG} --help` for the values each setting takes")
    trash = Path(args.trash).expanduser().resolve() if args.trash else root / ".plex_trash"
    has_ffprobe = shutil.which("ffprobe") is not None
    if not has_ffprobe:
        print(f"{PROG}: ffprobe is not installed: duplicates are found but not compared, and nothing moves", file=sys.stderr)
    only = fold(args.only.strip()) if args.only is not None else None

    def plan() -> List[Decision]:
        found = movie_folders(root) if args.library == "movies" else common.show_folders(root)
        folders = [f for f in found if f != trash and trash not in f.parents]  # the trash is never a show or a movie
        if only is not None:
            folders = [f for f in folders if only in fold(f.name)]
        with Cache(None if args.no_cache else common.cache_dir() / "cache.db") as cache:
            probe = Prober(probe_file, cache, workers) if has_ffprobe else None
            return plan_library(folders, args.library, root, trash, settings, probe)

    return runner.run_plans(args, PROG, root, plan, lambda d: apply_moves(d, root), "Move duplicates in {n} folder(s) to the trash?", "folders")
