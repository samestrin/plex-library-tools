"""plex_correct_dirs: clean release names in a folder, and give each loose video a folder of its own."""

from __future__ import annotations

from pathlib import Path
from typing import List, Optional

from ..dirs import move_into_folder, plan_entry
from ..models import Decision
from ..rename import rename_folder
from . import common, runner

PROG = "plex_correct_dirs"
DESCRIPTION = (
    "Clean the names in a folder: release tags go, the year goes in parentheses and the resolution in "
    "brackets (Movie.Name.2020.1080p.BluRay.x264-GRP -> Movie Name (2020) [1080p]). A loose video gets a "
    "folder of its own. Without --execute, nothing is changed."
)


def build_parser():
    return common.base_parser(PROG, DESCRIPTION, "the folder whose files and folders are cleaned (default: .)",
                              ("/mnt/downloads --report r.json   every decision as JSON",))


def apply(decision: Decision) -> None:
    if decision.status == "move":
        move_into_folder(decision)
    else:
        rename_folder(Path(decision.path), decision.proposed)


def plan_folder(root: Path) -> List[Decision]:
    """One decision per entry of the folder; two entries never get the same new name."""
    decisions = []
    planned = {}  # new name -> the entry that takes it
    for entry in sorted(root.iterdir(), key=lambda p: p.name.lower()):
        try:
            decision = plan_entry(entry)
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
    return runner.run_plans(args, PROG, root, lambda: plan_folder(root), apply, "Change {n} item(s)?", "items")
