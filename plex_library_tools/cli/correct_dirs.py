"""plex_correct_dirs: clean release names in a folder, and give each loose video a folder of its own."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import List, Optional

from ..dirs import move_into_folder, plan_entry
from ..models import Decision
from ..net.config import get_setting
from ..rename import rename_folder
from . import common, runner

PROG = "plex_correct_dirs"
DESCRIPTION = (
    "Clean the names in a folder: release tags go, the year goes in parentheses and the resolution in "
    "brackets (Movie.Name.2020.1080p.BluRay.x264-GRP -> Movie Name (2020) [1080p]). A loose video gets a "
    "folder of its own. --no-resolution (or PLT_DIRS_RESOLUTION=no) leaves the resolution out. Without --execute, "
    "nothing is changed."
)
YES, NO = ("yes", "true", "on", "1"), ("no", "false", "off", "0")


def build_parser():
    parser = common.base_parser(PROG, DESCRIPTION, "the folder whose files and folders are cleaned (default: .)",
                                ("/mnt/downloads --report r.json   every decision as JSON",
                                 "/mnt/downloads --no-resolution   Movie Name (2020), with no [1080p]"))
    names = parser.add_argument_group("Names")
    names.add_argument("--resolution", action=argparse.BooleanOptionalAction, default=None,
                       help="keep the resolution in brackets, such as [1080p] (default: PLT_DIRS_RESOLUTION, else yes)")
    return parser


def resolution_setting(cli: Optional[bool]) -> bool:
    """--resolution / --no-resolution, then PLT_DIRS_RESOLUTION (yes or no), else yes."""
    if cli is not None:
        return cli
    raw = (get_setting("PLT_DIRS_RESOLUTION") or "yes").strip().lower()
    if raw not in YES + NO:
        raise ValueError(f"PLT_DIRS_RESOLUTION: {raw!r} is not yes or no")
    return raw in YES


def apply(decision: Decision) -> None:
    if decision.status == "move":
        move_into_folder(decision)
    else:
        rename_folder(Path(decision.path), decision.proposed)


def plan_folder(root: Path, resolution: bool = True) -> List[Decision]:
    """One decision per entry of the folder; two entries never get the same new name."""
    decisions = []
    planned = {}  # new name -> the entry that takes it
    for entry in sorted(root.iterdir(), key=lambda p: p.name.lower()):
        try:
            decision = plan_entry(entry, resolution)
        except OSError as err:  # one unreadable entry must not stop the run
            decision = Decision(folder=entry.name, path=str(entry), status="error", reason=str(err))
        if decision is None:
            continue
        if decision.status in ("rename", "move"):
            first = planned.setdefault(decision.proposed.lower(), entry.name)
            if first != entry.name:
                decision.status, decision.moves = "needs_you", []
                decision.reason = f"{decision.proposed} is also the new name of {first}"
        decisions.append(decision)
    return decisions


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    root = Path(args.path).expanduser().resolve()
    if not root.is_dir():
        return common.not_a_folder(args, PROG, root)
    try:
        resolution = resolution_setting(args.resolution)
    except ValueError as err:
        return common.fail(args, PROG, common.EXIT_USAGE, str(err), "Set PLT_DIRS_RESOLUTION to yes or no")
    return runner.run_plans(args, PROG, root, lambda: plan_folder(root, resolution), apply, "Change {n} item(s)?", "items")
