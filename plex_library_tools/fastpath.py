"""Entry points for the installed commands that answer -v, -V and --version before any tool module loads.

pyproject.toml points each command at a function here; it imports the tool only for every other argument list.
The .pyz files do the same in their own __main__ (scripts/build_zipapp.py).
"""

from __future__ import annotations

import importlib
import sys

from . import __version__

VERSION_FLAGS = (["-v"], ["-V"], ["--version"])
TARGETS = {  # command -> the tool's module[:function]; a test keeps it equal to scripts/build_zipapp.py TOOLS
    "plex-library-tools": "plex_library_tools.cli.home",
    "plex_correct_tv_dirs": "plex_library_tools.cli.tv",
    "plex_correct_anime_dirs": "plex_library_tools.cli.anime",
    "plex_correct_dirs": "plex_library_tools.cli.correct_dirs",
    "plex_make_seasons": "plex_library_tools.cli.make_seasons:main_one",
    "plex_make_all_seasons": "plex_library_tools.cli.make_seasons:main_all",
    "plex_make_shows": "plex_library_tools.cli.make_shows",
    "plex_make_movie_years": "plex_library_tools.cli.make_movie_years",
    "plex_make_movie_extras": "plex_library_tools.cli.make_movie_extras",
    "plex_reduce_duplicates": "plex_library_tools.cli.reduce_duplicates",
}


def _run(command: str) -> int:
    if sys.argv[1:] in VERSION_FLAGS:
        print(__version__)
        return 0
    module, _, function = TARGETS[command].partition(":")
    return getattr(importlib.import_module(module), function or "main")()


def home() -> int:
    return _run("plex-library-tools")


def correct_tv_dirs() -> int:
    return _run("plex_correct_tv_dirs")


def correct_anime_dirs() -> int:
    return _run("plex_correct_anime_dirs")


def correct_dirs() -> int:
    return _run("plex_correct_dirs")


def make_seasons() -> int:
    return _run("plex_make_seasons")


def make_all_seasons() -> int:
    return _run("plex_make_all_seasons")


def make_shows() -> int:
    return _run("plex_make_shows")


def make_movie_years() -> int:
    return _run("plex_make_movie_years")


def make_movie_extras() -> int:
    return _run("plex_make_movie_extras")


def reduce_duplicates() -> int:
    return _run("plex_reduce_duplicates")
