"""What every tool's command line shares: the same flags, output, report and exit codes.

Every tool starts from base_parser(), and the show tools add theirs in
build_parser(), so a shared flag can't drift between tools (a test compares them).
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import logging
import os
import re
import shlex
import shutil
import sys
from pathlib import Path
from typing import Iterable, List, Optional

from .. import __version__
from ..evidence.episodes import SEASON_DIR_RE, is_media_file
from ..llm import LLM
from ..models import Decision
from ..overrides import Overrides, OverridesError, check_target, has_year
from ..net.config import get_setting
from ..net.http import Http
from . import toon

EXIT_OK, EXIT_ERROR, EXIT_USAGE, EXIT_NEEDS_YOU = 0, 1, 2, 3


def cache_dir() -> Path:
    return Path.home() / ".cache" / "plex-library-tools"


OUTPUT_FLAGS = ("--axi", "--json", "--min", "--full", "--fields")
FIELDS = ("path", "decided_by", "score", "margin", "chosen", "moves", "skipped")  # extra row fields for --fields
HUMAN_ONLY = (("no_color", "--no-color"), ("verbose", "--verbose"))  # flags that only change the human output
OUTPUT_MODES = ("auto", "human", "axi")
CODE_NAMES = {EXIT_ERROR: "error", EXIT_USAGE: "usage"}
ROW_LIMIT = 50  # rows in AXI output before --full
REASON_LIMIT = 200  # characters of a reason in an AXI row
ORDER = ("rename", "renamed", "move", "moved", "needs_you", "archives", "error", "ok")  # AXI rows: changes first
SHOW_TOOLS = ("plex_correct_tv_dirs", "plex_correct_anime_dirs")


def output_setting() -> str:
    """PLT_OUTPUT: auto (AXI when stdout is not a terminal), human or axi."""
    raw = get_setting("PLT_OUTPUT") or "auto"
    if raw.strip().lower() not in OUTPUT_MODES:
        raise ValueError(f"PLT_OUTPUT: {raw!r} is not one of {', '.join(OUTPUT_MODES)}")
    return raw.strip().lower()


def wants_axi(argv: List[str], args=None) -> bool:
    """AXI output: an output flag was given, or PLT_OUTPUT says axi, or it says auto and stdout is not a terminal."""
    if any(a in OUTPUT_FLAGS or a.startswith("--fields=") for a in argv) or (
            args is not None and any(getattr(args, flag, None) for flag in ("axi", "json", "min", "full", "fields"))):
        return True
    try:
        mode = output_setting()
    except ValueError:
        mode = "auto"
    if mode != "auto":
        return mode == "axi"
    try:
        return not sys.stdout.isatty()
    except (OSError, ValueError):  # a closed stdout is not a terminal
        return True


class ToolParser(argparse.ArgumentParser):
    """argparse with AXI in mind: it sets args.axi_mode, refuses flags that do not apply to AXI output, and in
    AXI mode reports a usage error as a structured result on stdout that lists the valid flags."""

    _argv: List[str] = []

    def __init__(self, *args, **kwargs):
        kwargs.setdefault("allow_abbrev", False)  # "--exec" is an unknown flag, not --execute: AXI fails loud
        super().__init__(*args, **kwargs)

    def parse_args(self, args=None, namespace=None):
        self._argv = [str(a) for a in (sys.argv[1:] if args is None else args)]
        ns = super().parse_args(self._argv, namespace)
        ns.argv_ = self._argv
        ns.home_view = getattr(ns, "path", "") is None  # no folder named: the run on "." also says what the tool is
        ns.description = self.description
        if ns.home_view:
            ns.path = "."
        if getattr(ns, "fields", None) is not None:
            fields = [f.strip() for f in ns.fields.split(",") if f.strip()]
            bad = [f for f in fields if f not in FIELDS]
            if bad or not fields:
                self.error(f"--fields: {', '.join(bad) or 'nothing'} is not one of {', '.join(FIELDS)}")
            ns.fields = fields
        try:
            output_setting()
        except ValueError as err:
            self.error(str(err))
        ns.axi_mode = wants_axi(self._argv, ns)
        if getattr(ns, "json", False) and getattr(ns, "min", False):
            self.error("--json and --min can't be used together")
        if ns.axi_mode:
            used = [flag for dest, flag in HUMAN_ONLY if getattr(ns, dest, False)]
            if used:
                self.error(f"{used[0]} does not apply to AXI output; --json gives every detail")
        return ns

    def valid_flags(self) -> List[str]:
        return [s for action in self._actions for s in action.option_strings if s.startswith("--")]

    def error(self, message):
        if wants_axi(self._argv):
            error = {"code": "usage", "message": message, "hint": f"Run `{self.prog} --help`; valid flags: {', '.join(self.valid_flags())}"}
            print(json.dumps({"error": error}) if "--json" in self._argv else toon.encode({"error": error}))
            sys.exit(EXIT_USAGE)
        super().error(message)


def fail(args, prog: str, code: int, message: str, hint: Optional[str] = None) -> int:
    """An error: "prog: message" on stderr for people; in AXI mode a structured error on stdout. Returns the code."""
    if getattr(args, "axi_mode", False):
        error = {"code": CODE_NAMES.get(code, "error"), "message": message}
        if hint:
            error["hint"] = hint
        print(json.dumps({"error": error}, ensure_ascii=False) if getattr(args, "json", False) else toon.encode({"error": error}))
    else:
        print(f"{prog}: {message}", file=sys.stderr)
    return code


def not_a_folder(args, prog: str, root: Path) -> int:
    return fail(args, prog, EXIT_USAGE, f"{root} is not a folder", f"Run `{prog} <folder>` with a folder that exists")


def emit(args, data: dict, human: Iterable[str] = ()) -> None:
    """One result: the human lines, or in AXI mode the data as TOON (or JSON with --json)."""
    if getattr(args, "axi_mode", False):
        print(json.dumps(data, ensure_ascii=False) if getattr(args, "json", False) else toon.encode(data))
    else:
        for line in human:
            print(line)


def command(args, prog: str, *extra: str) -> str:
    """The command that was run, with extra flags, for a next step. The output flags (and the value of
    --fields) are left out, so the next step reads the same in TOON and in JSON."""
    kept, skip = [], False
    for a in getattr(args, "argv_", []):
        if skip:
            skip = False
        elif a == "--fields":
            skip = True
        elif a not in OUTPUT_FLAGS and not a.startswith("--fields="):
            kept.append(a)
    return shlex.join([prog, *kept, *extra])


def base_parser(prog: str, description: str, path_help: str, examples: Iterable[str] = ()) -> argparse.ArgumentParser:
    """The flags every tool has, with the same names, defaults and help; `examples` are full command lines
    (without the tool's name) shown at the end of --help."""
    rows = [(".", "a dry run of this folder")] + [tuple(re.split(r"\s{2,}", e.strip(), maxsplit=1)) + ("",) for e in examples] + [
        ("PATH --execute -y", "make the changes without asking")]
    width = max(len(row[0]) for row in rows) + 2
    lines = [f"  {prog} {row[0]:<{width}}# {row[1]}" if row[1] else f"  {prog} {row[0]}" for row in rows]
    parser = ToolParser(
        prog=prog,
        description=description,
        epilog="Exit codes: 0 done, 1 error, 2 usage error, 3 done but some folders need you.\n\nexamples:\n" + "\n".join(lines),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("path", nargs="?", default=None, help=path_help)
    parser.add_argument("--execute", action="store_true", help="make the changes; without it nothing is changed (dry run)")
    parser.add_argument("-y", "--yes", action="store_true", help="with --execute: make the changes without asking")
    parser.add_argument("--report", metavar="PATH", help="write every decision and its reasons as JSON")
    parser.add_argument("--no-color", action="store_true", help="plain output (color is only used on a terminal anyway, and never with NO_COLOR set)")
    parser.add_argument("--verbose", action="store_true", help="explain each decision")
    parser.add_argument("--debug", action="store_true", help="also log every request (keys are never shown)")
    parser.add_argument("-v", "-V", "--version", action="version", version=__version__, help="print the version and exit")
    agents = parser.add_argument_group(
        "output for agents (AXI)",
        "A compact TOON result: counts, one row per folder, next steps, and errors on stdout. It is the default when "
        "stdout is not a terminal; PLT_OUTPUT=human or axi sets it. It never asks a question, so --execute needs -y.",
    )
    agents.add_argument("--axi", action="store_true", help="AXI output even at a terminal")
    agents.add_argument("--json", action="store_true", help="the AXI result as JSON")
    agents.add_argument("--min", action="store_true", help="only the path of each folder that changes (or would change)")
    agents.add_argument("--full", action="store_true", help=f"every row and every reason in full, not the first {ROW_LIMIT} rows and {REASON_LIMIT} characters")
    agents.add_argument("--fields", metavar="LIST", help=f"more row fields, from {', '.join(FIELDS)}")
    return parser


def add_review(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--review", action="store_true",
                        help="with --execute at a terminal: for each folder that needs you, choose what to do (or skip it)")


def build_parser(prog: str, description: str) -> argparse.ArgumentParser:
    """The show tools' parser: the base flags, then titles, the cache, overrides, keys and the LLM."""
    parser = base_parser(prog, description, "a library folder (each subfolder is a show) or one show folder (default: .)", (
        "/mnt/media/TV --verbose           why each folder gets its name",
        '--set-override "FOLDER" "Name (2004)"   name one folder by hand',
    ))
    parser.add_argument("--original-title", action="store_true", help="keep the folder's own title instead of the database's title")
    parser.add_argument("--recheck-years", action="store_true", help="also check folders that already have a year (fixed only on a clear result)")
    parser.add_argument("--no-llm", action="store_true", help="never ask the LLM, even if one is set up")
    parser.add_argument("--no-cache", action="store_true", help="do not read or write the local cache")
    parser.add_argument("--clear-cache", action="store_true", help="empty the local cache before the run")
    add_review(parser)
    overrides = parser.add_argument_group(
        "overrides",
        "A folder name you set by hand always wins over the databases. These commands run alone and need no path or key.",
    ).add_mutually_exclusive_group()
    overrides.add_argument("--set-override", nargs=2, metavar=("FOLDER", "NAME"), help='always rename FOLDER to NAME, e.g. "Kougeki no Kyoshin" "Siege of Colossi (2013)"; '
                           'a NAME without a year takes the year from the databases')
    overrides.add_argument("--get-override", metavar="FOLDER", help="show the override for FOLDER")
    overrides.add_argument("--delete-override", metavar="FOLDER", help="remove the override for FOLDER")
    overrides.add_argument("--list-overrides", action="store_true", help="list every override of this tool")
    keys = parser.add_argument_group("keys", "Read from these flags, then the environment, then .env files; values are never printed.")
    keys.add_argument("--tvdb-key", metavar="KEY", help="TheTVDB API key (env TVDB_API_KEY)")
    keys.add_argument("--tvdb-pin", metavar="PIN", help="TheTVDB subscriber PIN, if your key needs one (env TVDB_PIN)")
    keys.add_argument("--tmdb-token", metavar="TOKEN", help="TMDB API read access token (env TMDB_READ_ACCESS_TOKEN)")
    llm = parser.add_argument_group(
        "LLM",
        "Optional. Any OpenAI-compatible server. It may pick between shows that still fit, or suggest other titles to "
        "search when no show has the folder's title; it never names a folder.",
    )
    llm.add_argument("--llm-url", metavar="URL", help="server address, e.g. http://localhost:11434 (env PLT_LLM_URL)")
    llm.add_argument("--llm-model", metavar="NAME", help="model name (env PLT_LLM_MODEL)")
    llm.add_argument("--llm-key", metavar="KEY", help="API key, if the server needs one (env PLT_LLM_API_KEY)")
    return parser


def override_command(args, prog: str) -> Optional[int]:
    """Run --set-override, --get-override, --delete-override or --list-overrides; None when none was given."""
    if args.set_override is None and args.get_override is None and args.delete_override is None and not args.list_overrides:
        return None
    folder = next((f for f in (args.set_override and args.set_override[0], args.get_override, args.delete_override) if f is not None), None)
    if folder is not None and not Overrides.key(folder):
        return fail(args, prog, EXIT_USAGE, "the folder name is empty")

    store = Overrides(None, prog)
    try:
        if args.set_override:
            folder, target = args.set_override
            problem = check_target(target)
            if problem:
                return fail(args, prog, EXIT_USAGE, problem)
            unchanged = store.get(folder) == target
            if not unchanged:
                store.set(folder, target)
            data = {"folder": folder, "name": target, "action": "unchanged" if unchanged else "set"}
            if not has_year(target):
                data["year"] = "from the databases"
            emit(args, {"override": data}, [f"override {data['action']}: {folder} -> {target}" + ("" if has_year(target) else " (year from the databases)")])
        elif args.get_override:
            name = args.get_override
            target = store.get(name)
            if target is None:  # nothing set is an answer, not an error
                emit(args, {"override": {"folder": name, "name": None}, "help": [f'Run `{prog} --set-override "{name}" "<name>"` to set one']},
                     [f"no override for {name}"])
            else:
                emit(args, {"override": {"folder": name, "name": target}}, [f"{name} -> {target}"])
        elif args.delete_override:
            name = args.delete_override
            if store.delete(name):
                emit(args, {"override": {"folder": name, "action": "removed"}}, [f"override removed: {name}"])
            else:  # already gone: the result the command asked for
                emit(args, {"override": {"folder": name, "action": "none", "note": "no override to remove (no-op)"}},
                     [f"no override for {name} (nothing to remove)"])
        else:
            entries = store.items()
            emit(args, {"count": len(entries), "file": str(store.path), "overrides": [{"folder": f, "name": t} for f, t in entries]},
                 [f"{f} -> {t}" for f, t in entries] + [f"{len(entries)} override(s) in {store.path}"])
    except OverridesError as err:
        return fail(args, prog, EXIT_ERROR, str(err))
    return EXIT_OK


def override_decision(folder: Path, target: Optional[str]) -> Optional[Decision]:
    """The decision an override makes for a folder; None when it has none, or only a title (the evidence gives the year)."""
    if target is None:
        return None
    problem = check_target(target)  # the file can be edited by hand
    if problem:
        return Decision(folder=folder.name, path=str(folder), status="needs_you", reason=f"the override is not used: {problem}", decided_by="override")
    if not has_year(target):
        return None
    decision = Decision(folder=folder.name, path=str(folder), status="rename", reason="override", proposed=target, decided_by="override")
    if target == folder.name:  # a name set by hand is used exactly, accents and case too
        decision.status, decision.proposed = "ok", None
    return decision


def make_llm(args, cache=None):
    """The LLM when a URL and a model are set and --no-llm is not given; its suggested titles go in `cache`."""
    if args.no_llm:
        return None
    url = get_setting("PLT_LLM_URL", args.llm_url)
    model = get_setting("PLT_LLM_MODEL", args.llm_model)
    if not (url and model):
        return None
    return LLM(Http(), url=url, model=model, key=get_setting("PLT_LLM_API_KEY", args.llm_key), cache=cache)


def setup_logging(args) -> None:
    level = logging.DEBUG if args.debug else logging.INFO if args.verbose else logging.WARNING
    logging.basicConfig(level=level, format="%(levelname)s %(message)s", stream=sys.stderr)


def is_show_folder(path: Path) -> bool:
    """A show folder holds season folders or media files, and at most one other folder.

    A folder with two or more other folders is a library even if a stray video or a
    "Specials" folder sits in it, so a library is never renamed as if it were a show.
    """
    media, seasons, others = False, False, 0
    for child in path.iterdir():
        if child.name.startswith("."):
            continue
        if child.is_dir():
            if SEASON_DIR_RE.match(child.name) or child.name.lower() == "specials":
                seasons = True
            else:
                others += 1
        elif is_media_file(child):
            media = True
    return (seasons or media) and others < 2


def show_folders(path: Path) -> List[Path]:
    if is_show_folder(path):
        return [path]
    return sorted((c for c in path.iterdir() if c.is_dir() and not c.name.startswith(".")), key=lambda p: p.name.lower())


LABELS = {"rename": "WOULD RENAME", "renamed": "RENAMED", "move": "WOULD MOVE", "moved": "MOVED", "ok": "OK",
          "needs_you": "NEEDS YOU", "archives": "ARCHIVES ONLY", "error": "ERROR"}
# Only the label is colored, and only these; names, reasons and OK stay plain.
COLORS = {"rename": "32", "renamed": "32", "move": "32", "moved": "32", "needs_you": "1;33", "archives": "1;35", "error": "1;31"}
CHANGES = ("rename", "renamed", "move", "moved")  # the statuses that show "old -> new"


def use_color(args) -> bool:
    return not args.no_color and not os.environ.get("NO_COLOR") and sys.stdout.isatty()


def print_decision(decision: Decision, verbose: bool, color: bool = False) -> None:
    label = f"[{LABELS[decision.status]}]"
    if color and decision.status in COLORS:
        label = f"\x1b[{COLORS[decision.status]}m{label}\x1b[0m"
    if decision.status in CHANGES and decision.proposed is None:  # many moves in one folder: the reason sums them up
        line = f"{label} {decision.folder}: {decision.reason}"
    elif decision.status in CHANGES:
        target = decision.moves[0]["to"] if len(decision.moves) == 1 else decision.proposed
        line = f"{label} {decision.folder} -> {target}"
        if decision.decided_by == "you":
            line += "  (your choice)"
        elif decision.score is not None:
            line += f"  (score {decision.score:g})"
    else:
        line = f"{label} {decision.folder}: {decision.reason}"
    print(line)
    if verbose:
        if decision.status in CHANGES and decision.proposed is not None:
            print(f"    {decision.reason}")
        if len(decision.moves) > 1 or (decision.moves and decision.proposed is None):
            for move in decision.moves:
                print(f"    {move['from']} -> {move['to']}")
        for item in decision.skipped:
            print(f"    left {item['file']}: {item['reason']}")
        for row in decision.candidates[:5]:
            print(f"    candidate {row['name']} ({row['year']}) score {row['score']}: {', '.join(row['trace'])}")
        for row in decision.removed:
            print(f"    ruled out {row['name']} ({row['year']}): {row['reason']}")


def write_report(path: str, tool: str, root: Path, dry_run: bool, decisions: Iterable[Decision]) -> None:
    data = {
        "tool": tool,
        "version": __version__,
        "path": str(root),
        "dry_run": dry_run,
        "folders": [dataclasses.asdict(d) for d in decisions],
    }
    Path(path).write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def summary(decisions: List[Decision], noun: str = "folders") -> str:
    counts = {}
    for d in decisions:
        counts[d.status] = counts.get(d.status, 0) + 1
    parts = [f"{counts[s]} {LABELS[s].lower()}" for s in LABELS if counts.get(s)]
    return f"{len(decisions)} {noun}: " + (", ".join(parts) if parts else "nothing to do")


def _row(decision: Decision, full: bool, fields: Iterable[str]) -> dict:
    reason = decision.reason
    if not full and len(reason) > REASON_LIMIT:
        reason = f"{reason[:REASON_LIMIT]}... (truncated, {len(reason)} chars total)"
    row = {"folder": decision.folder, "status": decision.status, "to": decision.proposed, "reason": reason}
    for field in fields:
        value = getattr(decision, field)
        row[field] = len(value) if isinstance(value, list) else value  # moves and skipped: how many
    return row


def axi_result(args, prog: str, root: Path, decisions: List[Decision], noun: str, report_error: Optional[str] = None) -> None:
    """The AXI result of a run: counts, rows (changes first, then what needs you; at most ROW_LIMIT unless
    --full), and next steps. --min prints only the path of each folder that changes."""
    if args.min:
        for d in decisions:
            if d.status in CHANGES:
                print(d.path)
        if report_error:
            print(toon.encode({"error": {"code": "error", "message": report_error}}))
        return
    counts = {"total": len(decisions)}
    for status in ORDER:
        n = sum(1 for d in decisions if d.status == status)
        if n:
            counts[status] = n
    rows = sorted(decisions, key=lambda d: ORDER.index(d.status) if d.status in ORDER else len(ORDER))
    shown = rows if args.full else rows[:ROW_LIMIT]
    data = {}
    if getattr(args, "home_view", False):  # no folder named: say what the tool is before the result
        data["bin"] = executable()
        data["description"] = (getattr(args, "description", None) or "").split(". ")[0].rstrip(".") + "."
    data.update({"tool": prog, "version": __version__, "path": str(root), "dry_run": not args.execute, "counts": counts,
                 "folders": [_row(d, args.full, args.fields or ()) for d in shown]})
    cut = not args.full and any(len(d.reason) > REASON_LIMIT for d in shown)
    if len(shown) < len(rows):
        data["shown"] = f"{len(shown)} of {len(rows)}"
    if report_error:
        data["report_error"] = report_error
    steps = []
    changes = sum(1 for d in decisions if d.status in ("rename", "move"))
    if changes and not args.execute:
        steps.append(f"Run `{command(args, prog, '--execute', '-y')}` to make {changes} change{'s' if changes != 1 else ''}")
    waiting = counts.get("needs_you", 0) + counts.get("archives", 0)
    if waiting and prog in SHOW_TOOLS:
        steps.append(f'Run `{prog} --set-override "<folder>" "<name>"` to name a folder that needs you')
    elif waiting:
        steps.append(f"Fix the {waiting} {noun if waiting != 1 else noun.rstrip('s')} that need{'s' if waiting == 1 else ''} you by hand, then run `{command(args, prog)}` again")
    if len(shown) < len(rows):
        steps.append(f"Run `{command(args, prog, '--full')}` to see all {len(rows)} {noun}")
    elif cut:
        steps.append(f"Run `{command(args, prog, '--full')}` to see every reason in full")
    if not decisions:
        steps.append(f"No {noun} found in {root}; run `{prog} <folder>` on the library folder")
    if not steps and getattr(args, "home_view", False):  # the home view always says what to try next
        steps += [f"Run `{prog} <folder>` on another library folder", f"Run `{prog} --help` for its flags and examples"]
    if steps:
        data["help"] = steps
    print(json.dumps(data, ensure_ascii=False) if args.json else toon.encode(data))


def executable() -> str:
    """The path of the running tool, with the home folder as ~. A bare name (a tool started through PATH with
    argv[0] set to its name) is looked up on PATH, not taken as a file in the current folder."""
    name = sys.argv[0] if sys.argv and sys.argv[0] else ""
    if name and os.sep not in name:
        name = shutil.which(name) or name
    path = str(Path(name).resolve()) if name and os.sep in name else str(Path(sys.executable).resolve())
    home = str(Path.home())
    return "~" + path[len(home):] if path == home or path.startswith(home + os.sep) else path


def no_key_view(args, prog: str, root: Path) -> int:
    """The home view of a show tool with no database key: the folders it would check, and how to add a key.
    It is orientation, not work, so it exits 0; a run on a named folder with no key is an error."""
    from ..evidence.folder import parse_folder_name

    if args.fields:
        return fail(args, prog, EXIT_USAGE, "--fields needs a database key: without one there are no decisions to show",
                    "Set TMDB_READ_ACCESS_TOKEN or TVDB_API_KEY, then run again")
    folders = show_folders(root)
    rows = [{"folder": f.name, "with_year": parse_folder_name(f.name).year is not None} for f in folders]
    shown = rows if args.full else rows[:ROW_LIMIT]
    data = {"bin": executable(), "description": (args.description or "").split(". ")[0].rstrip(".") + ".", "tool": prog,
            "version": __version__, "path": str(root), "dry_run": True, "database": "none",
            "counts": {"total": len(rows), "with_year": sum(r["with_year"] for r in rows)}, "folders": shown}
    if len(shown) < len(rows):
        data["shown"] = f"{len(shown)} of {len(rows)}"
    data["help"] = ["Set TMDB_READ_ACCESS_TOKEN or TVDB_API_KEY in ~/.config/plex-library-tools/.env (or the environment)",
                    f"Then run `{prog}` again to see which folders need a year or a better name"]
    emit(args, data, [f"{prog}: no database key; {len(rows)} folders here, {data['counts']['with_year']} with a year",
                      *(f"  {s}" for s in data["help"])])
    return EXIT_OK


def exit_code(decisions: List[Decision]) -> int:
    statuses = {d.status for d in decisions}
    if "error" in statuses:
        return EXIT_ERROR
    if "needs_you" in statuses or "archives" in statuses:
        return EXIT_NEEDS_YOU
    return EXIT_OK
