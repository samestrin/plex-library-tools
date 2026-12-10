"""The run shared by the tools: override commands, or a dry run or renames over a library."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Callable, Dict, List, Optional

from ..evidence.media import probe_folder
from ..models import Decision
from ..net.cache import Cache
from ..overrides import Overrides, OverridesError
from ..rename import LockedError, RenameError, RunLock, rename_folder
from ..scoring import Options, resolve
from . import common


def execute(args, prog: str, sources_factory: Callable, accept: float) -> int:
    """Everything after parsing, shared by the tools: override commands, or a run over the library."""
    common.setup_logging(args)
    done = common.override_command(args, prog)
    if done is not None:
        return done
    root = Path(args.path).expanduser().resolve()  # "." has no name; the real path does
    if not root.is_dir():
        return common.not_a_folder(args, prog, root)
    refused = needs_yes(args, prog)
    if refused is not None:
        return refused

    cache = Cache(None if args.no_cache else common.cache_dir() / "cache.db")
    if args.clear_cache:
        cache.clear()
    sources = sources_factory(args, cache)
    if not sources and getattr(args, "home_view", False) and not args.execute:
        cache.close()
        return common.no_key_view(args, prog, root)
    if not sources:
        return common.fail(args, prog, common.EXIT_ERROR, "no database key: set TVDB_API_KEY or TMDB_READ_ACCESS_TOKEN (or use --tvdb-key / --tmdb-token)",
                           "Set TMDB_READ_ACCESS_TOKEN or TVDB_API_KEY in ~/.config/plex-library-tools/.env")

    options = Options(original_title=args.original_title, recheck_years=args.recheck_years, accept=accept)
    llm = common.make_llm(args, cache)
    store = Overrides(None, prog)
    try:
        overrides = store.table()  # read once; a broken file stops the run before anything is decided
        with RunLock(common.cache_dir() / "run.lock"):
            decisions = run(root, sources, options, args, llm, overrides)
    except (LockedError, OverridesError) as err:
        return common.fail(args, prog, common.EXIT_ERROR, str(err))
    finally:
        cache.close()
    return finish(args, prog, root, decisions, "folders", " (dry run: nothing was changed; add --execute to rename)")


def needs_yes(args, prog: str) -> Optional[int]:
    """--execute without -y: refused when nobody can be asked (no terminal, or AXI output, which never asks)."""
    if not args.execute or args.yes:
        return None
    if getattr(args, "axi_mode", False):
        return common.fail(args, prog, common.EXIT_USAGE, "--execute needs -y: AXI output never asks a question",
                           f"Run `{common.command(args, prog, '-y')}`")
    if not sys.stdin.isatty():
        return common.fail(args, prog, common.EXIT_USAGE, "--execute needs -y when there is no terminal to ask")
    return None


def finish(args, prog: str, root: Path, decisions: List[Decision], noun: str, dry_note: str) -> int:
    """The report, then the summary line (or the AXI result); the exit code. The home view (a dry run with no
    folder named) is orientation: folders that need you are counted, and it exits 0, not 3."""
    code = common.exit_code(decisions)
    if code == common.EXIT_NEEDS_YOU and getattr(args, "home_view", False) and not args.execute:
        code = common.EXIT_OK
    report_error = None
    if args.report:
        try:
            common.write_report(args.report, prog, root, not args.execute, decisions)
        except OSError as err:
            report_error = f"cannot write the report {args.report}: {err.strerror or err}"
            code = common.EXIT_ERROR
    if getattr(args, "axi_mode", False):
        common.axi_result(args, prog, root, decisions, noun, report_error)
    else:
        print(common.summary(decisions, noun) + ("" if args.execute else dry_note))
        if report_error:
            print(f"{prog}: {report_error}", file=sys.stderr)
    return code


def run(root: Path, sources, options: Options, args, llm=None, overrides: Optional[Dict[str, str]] = None) -> List[Decision]:
    decisions = []
    for folder in common.show_folders(root):
        try:
            target = (overrides or {}).get(Overrides.key(folder.name))
            decision = common.override_decision(folder, target)
            if decision is None:  # no override, or a title alone: the evidence gives the year
                decision = resolve(folder, sources, options, llm=llm, probe=probe_folder, title=target)
        except Exception as err:  # one bad folder must not stop the run
            decision = Decision(folder=folder.name, path=str(folder), status="error", reason=str(err))
        decisions.append(decision)
        if not args.execute and not getattr(args, "axi_mode", False):
            common.print_decision(decision, args.verbose, common.use_color(args))

    if args.execute:
        apply_changes(decisions, args, lambda d: rename_folder(Path(d.path), d.proposed), "Rename {n} folder(s)?")
    return decisions


DONE = {"rename": "renamed", "move": "moved"}


def apply_changes(decisions: List[Decision], args, apply: Callable[[Decision], object], question: str) -> None:
    """With --execute: ask once (unless -y), make each change, and print every decision with its outcome."""
    changes = [d for d in decisions if d.status in DONE]
    if changes and not args.yes:
        for d in changes:
            print(f"  {d.folder} -> {d.proposed}" if d.proposed is not None else f"  {d.folder}: {d.reason}")
        try:
            answer = input(question.format(n=len(changes)) + " [y/N] ")
        except (EOFError, KeyboardInterrupt):
            print()
            answer = ""  # Ctrl-D or Ctrl-C means no
        if answer.strip().lower() not in ("y", "yes"):
            for d in changes:
                d.reason = "not confirmed"
                d.status = "needs_you"
    for d in decisions:
        if d.status in DONE:
            try:
                apply(d)
                d.status = DONE[d.status]
            except (RenameError, OSError) as err:
                d.status, d.reason = "error", f"cannot {d.status} to {d.proposed or 'the season folders'}: {err}"
        if not getattr(args, "axi_mode", False):
            common.print_decision(d, args.verbose, common.use_color(args))


def run_plans(args, prog: str, root: Path, plan: Callable[[], List[Decision]], apply: Callable[[Decision], object],
              question: str, noun: str) -> int:
    """The run of a tool with no database: plan under the run lock, show or make the changes, summary and report."""
    common.setup_logging(args)
    refused = needs_yes(args, prog)
    if refused is not None:
        return refused
    try:
        with RunLock(common.cache_dir() / "run.lock"):
            decisions = plan()
            if not args.execute:
                if not getattr(args, "axi_mode", False):
                    for d in decisions:
                        common.print_decision(d, args.verbose, common.use_color(args))
            else:
                apply_changes(decisions, args, apply, question)
    except LockedError as err:
        return common.fail(args, prog, common.EXIT_ERROR, str(err), "Wait for the other run to finish, then run again")
    except OSError as err:
        return common.fail(args, prog, common.EXIT_ERROR, f"cannot read {root}: {err.strerror or err}")
    return finish(args, prog, root, decisions, noun, " (dry run: nothing was changed; add --execute to make the changes)")
