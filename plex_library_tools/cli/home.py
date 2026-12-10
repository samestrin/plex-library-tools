"""plex-library-tools: the home view of the current folder, and `setup` for agent sessions.

With no arguments it says what the tool is, what the current folder looks like (a TV or movie library,
downloads, one show or one movie) and which tool to run next. It reads at most 50 folders one level down,
never the network, so it is fast enough to run at the start of every agent session (see `setup`).
"""

from __future__ import annotations

import os
import re
import shlex
import sys
from pathlib import Path
from typing import List, Optional

from .. import __version__
from ..evidence.episodes import EPISODE_ONLY_RE, NXN_RE, SEASON_DIR_RE, SXE_RE, is_media_file
from ..evidence.folder import parse_folder_name
from ..years import YEAR_FOLDER_RE, year_of
from . import common, setup

PROG = "plex-library-tools"
DESCRIPTION = ("Command-line tools for large Plex libraries: fix folder names with TVDB, TMDB and AniList, sort seasons, "
               "movie years and extras, and set aside duplicates.")
TOOLS = (
    ("plex_correct_tv_dirs", "Rename TV show folders to Title (Year) with TVDB and TMDB"),
    ("plex_correct_anime_dirs", "Rename anime folders the same way with AniList too"),
    ("plex_correct_dirs", "Clean release names and give each loose video a folder"),
    ("plex_make_shows", "Gather loose episode releases into one folder per show"),
    ("plex_make_seasons", "Move one show's episodes into season folders"),
    ("plex_make_all_seasons", "Move every show's episodes into season folders"),
    ("plex_make_movie_years", "Move each movie folder into its year folder"),
    ("plex_make_movie_extras", "Move movie extras into Plex's extras folders"),
    ("plex_reduce_duplicates", "Keep the best copy of each episode or movie and trash the rest"),
)
SAMPLE = 50  # folders looked into, one level down
EXTRAS_NAMES = re.compile(r"^(?:extras?|bonus(?:es| ?features| ?material)?|special ?features|featurettes?|trailers|behind ?the ?scenes|"
                          r"deleted ?scenes|interviews|scenes|shorts|other|samples?|subs|subtitles)$", re.IGNORECASE)


def build_parser():
    examples = (
        f"  {PROG}                                   # the home view of this folder\n"
        f"  {PROG} setup                             # add the home view to Claude Code sessions here\n"
        f"  {PROG} setup --target claude,codex,opencode --dry-run"
    )
    parser = common.ToolParser(prog=PROG, description=DESCRIPTION, epilog="Exit codes: 0 done, 1 error, 2 usage error.\n\nexamples:\n" + examples,
                               formatter_class=common.argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", nargs="?", choices=("setup",), help="setup: register the home view as a session hook for agents")
    parser.add_argument("--target", metavar="LIST", help=f"setup: the agents, from {', '.join(setup.TARGETS)} (default: claude)")
    parser.add_argument("--path", dest="project", metavar="DIR", help="setup: the project folder (default: .)")
    parser.add_argument("--dry-run", action="store_true", help="setup: show what would be written, write nothing")
    parser.add_argument("--axi", action="store_true", help="AXI output even at a terminal")
    parser.add_argument("--json", action="store_true", help="the AXI result as JSON")
    parser.add_argument("-v", "-V", "--version", action="version", version=__version__, help="print the version and exit")
    return parser


def _is_episode(name: str) -> bool:
    return bool(SXE_RE.search(name) or NXN_RE.search(name) or EPISODE_ONLY_RE.search(name))


def _entries(folder: Path) -> List[os.DirEntry]:
    with os.scandir(folder) as it:
        return sorted((e for e in it if not e.name.startswith(".")), key=lambda e: e.name.lower())


def _peek(folder: str) -> Optional[str]:
    """"show", "movie" or None for one folder, from its own entries."""
    try:
        entries = _entries(Path(folder))
    except OSError:
        return None
    if any(e.is_dir() and (SEASON_DIR_RE.match(e.name) or e.name.lower() == "specials") for e in entries):
        return "show"
    videos = [e.name for e in entries if e.is_file() and is_media_file(Path(e.name))]
    if any(_is_episode(v) for v in videos):
        return "show"
    return "movie" if videos else None


def look(folder: Path) -> dict:
    """What the folder looks like, its counts, and how much of it was read."""
    entries = _entries(folder)
    dirs = [e for e in entries if e.is_dir()]
    videos = [e.name for e in entries if e.is_file() and is_media_file(Path(e.name))]
    counts = {"folders": len(dirs), "videos": len(videos)}
    found = {"kind": "empty folder", "counts": counts}
    if not entries:
        return found
    seasons = any(SEASON_DIR_RE.match(d.name) or d.name.lower() == "specials" for d in dirs)
    if common.is_show_folder(folder) and (seasons or any(_is_episode(v) for v in videos)):
        found["kind"] = "one show"
        return found
    if 0 < len(videos) <= 3 and all(EXTRAS_NAMES.match(d.name) for d in dirs) and not any(_is_episode(v) for v in videos):
        found["kind"] = "one movie"  # the movie, maybe its parts or another edition, and extras folders
        return found
    releases = [n for n in [*videos, *(d.name for d in dirs)] if parse_folder_name(n).release_style or _is_episode(n)]
    if (releases and len(releases) * 3 >= len(dirs) + len(videos)) or len(videos) > 3:
        found["kind"] = "downloads"  # release names, or loose videos that need a folder each
        counts["releases"] = len(releases)
        return found
    sample = dirs[:SAMPLE]
    kinds = [_peek(d.path) for d in sample]
    for d in sample:
        if YEAR_FOLDER_RE.fullmatch(d.name):
            kinds[sample.index(d)] = "movie"  # a year folder holds movies
    shows, movies = kinds.count("show"), kinds.count("movie")
    counts.update({"shows": shows, "movies": movies, "with_year": sum(1 for d in dirs if year_of(d.name))})
    if len(dirs) > SAMPLE:
        found["sampled"] = f"{SAMPLE} of {len(dirs)} folders"
    if shows or movies:
        found["kind"] = "tv library" if shows >= movies else "movie library"
    else:
        found["kind"] = "not a media folder"
    return found


def next_steps(kind: str, folder: Path) -> List[str]:
    here = shlex.quote(str(folder))
    anime = "anime" in folder.name.lower()
    show_tool = "plex_correct_anime_dirs" if anime else "plex_correct_tv_dirs"
    steps = {
        "tv library": [f"Run `{show_tool} {here}` to see which show folders need a year or a better name",
                       f"Run `plex_make_all_seasons {here}` to sort episodes into season folders",
                       f"Run `plex_reduce_duplicates {here}{' --library anime' if anime else ''}` to find duplicate episodes"],
        "movie library": [f"Run `plex_make_movie_years {here}` to sort movie folders into year folders",
                          f"Run `plex_make_movie_extras {here}` to move extras where Plex finds them",
                          f"Run `plex_reduce_duplicates {here} --library movies` to find duplicate copies"],
        "downloads": [f"Run `plex_correct_dirs {here}` to clean release names and give loose videos a folder",
                      f"Run `plex_make_shows {here}` to gather episode releases into show folders"],
        "one show": [f"Run `plex_make_seasons {here}` to sort its episodes into season folders",
                     f"Run `{show_tool} {here}` to check the folder's name and year"],
        "one movie": [f"Run `plex_make_movie_extras {here}` to move its extras where Plex finds them",
                      f"Run `plex_reduce_duplicates {here} --library movies` to find duplicate copies"],
    }
    return steps.get(kind, [f"Run `{PROG}` in a Plex library folder (TV, anime or movies), or run a tool on one: `<tool> <folder>`",
                            "Run `<tool> --help` for a tool's flags and examples"])


def skill_text() -> str:
    """The Agent Skill: committed at skills/plex-library-tools/SKILL.md and written by setup (a test keeps them equal)."""
    rows = "\n".join(f"| `{name} PATH` | {does}. |" for name, does in TOOLS)
    return f"""---
name: plex-library-tools
description: Fix Plex library folders from the shell - rename TV and anime show folders to Title (Year) with TVDB/TMDB/AniList evidence, clean release names, sort episodes into season folders, put movies in year folders, move movie extras into Plex's extras folders, and set aside duplicate copies. Use when a Plex library has wrong or messy folder names, loose episodes, duplicates or misplaced extras.
---

# plex-library-tools

Nine command-line tools for Plex library folders. Each one is a dry run until you add `--execute -y`, never writes over or deletes a file, and prints a compact TOON result when its output goes to a pipe (or with `--axi`; `--json` for JSON).

Run `plex-library-tools` in a library folder first: it says what the folder looks like and which tool to run.

Not installed? Run a tool without installing anything:

```sh
uvx --from git+https://github.com/samestrin/plex-library-tools.git <tool> <folder>
```

| Tool | What it does |
|---|---|
{rows}

How to use them:

1. Run the tool on the folder; read `counts` and the `folders` rows.
2. Rows with `needs_you` are folders the tool left alone, with the reason. For the show tools, `--set-override "<folder>" "<name>"` names one by hand.
3. Run the `help` command the result suggests (the same command with `--execute -y`) to make the changes.

Exit codes: 0 done, 1 error, 2 usage error (retrying it unchanged will not help), 3 done but some folders need you. Errors are TOON results on stdout with a `hint`. A cut result says so (`shown: 50 of N`, `... (truncated, N chars total)`); `--full` shows everything.
"""


def home_view(args) -> int:
    folder = Path.cwd()
    try:
        found = look(folder)
    except OSError as err:
        return common.fail(args, PROG, common.EXIT_ERROR, f"cannot read {folder}: {err.strerror or err}")
    data = {"bin": common.executable(), "description": DESCRIPTION, "version": __version__, "folder": str(folder),
            "looks_like": found["kind"], "counts": found["counts"]}
    if "sampled" in found:
        data["sampled"] = found["sampled"]
    data["tools"] = [{"tool": name, "does": does} for name, does in TOOLS]
    data["help"] = next_steps(found["kind"], folder)
    human = [f"{PROG} {__version__}: {DESCRIPTION}", f"folder: {folder}", f"looks like: {found['kind']}",
             "counts: " + ", ".join(f"{v} {k}" for k, v in found["counts"].items())]
    human += [f"sampled: {found['sampled']}"] if "sampled" in found else []
    human += ["tools:"] + [f"  {name:<24} {does}" for name, does in TOOLS] + ["next:"] + [f"  {s}" for s in data["help"]]
    common.emit(args, data, human)
    return common.EXIT_OK


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command != "setup":
        used = [f for f, given in (("--target", args.target is not None), ("--path", args.project is not None), ("--dry-run", args.dry_run)) if given]
        if used:
            parser.error(f"{used[0]} only goes with setup: `{PROG} setup {used[0]} ...`")
        return home_view(args)
    try:
        targets = setup.parse_targets("claude" if args.target is None else args.target)
    except ValueError as err:
        parser.error(str(err))
    try:
        result = setup.run_setup(args.project or ".", targets, args.dry_run, skill_text())
    except setup.SetupError as err:
        return common.fail(args, PROG, err.code, str(err))
    except OSError as err:
        return common.fail(args, PROG, common.EXIT_ERROR, f"cannot write: {err.strerror or err}")
    common.emit(args, result, setup.human_lines(result))
    return common.EXIT_OK


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
