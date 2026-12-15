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
    "plex-correct-tv-dirs": "plex_library_tools.cli.tv",
    "plex-correct-anime-dirs": "plex_library_tools.cli.anime",
    "plex-correct-dirs": "plex_library_tools.cli.correct_dirs",
    "plex-make-seasons": "plex_library_tools.cli.make_seasons:main_one",
    "plex-make-all-seasons": "plex_library_tools.cli.make_seasons:main_all",
    "plex-make-shows": "plex_library_tools.cli.make_shows",
    "plex-make-movie-years": "plex_library_tools.cli.make_movie_years",
    "plex-make-movie-extras": "plex_library_tools.cli.make_movie_extras",
    "plex-reduce-duplicates": "plex_library_tools.cli.reduce_duplicates",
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
    return _run("plex-correct-tv-dirs")


def correct_anime_dirs() -> int:
    return _run("plex-correct-anime-dirs")


def correct_dirs() -> int:
    return _run("plex-correct-dirs")


def make_seasons() -> int:
    return _run("plex-make-seasons")


def make_all_seasons() -> int:
    return _run("plex-make-all-seasons")


def make_shows() -> int:
    return _run("plex-make-shows")


def make_movie_years() -> int:
    return _run("plex-make-movie-years")


def make_movie_extras() -> int:
    return _run("plex-make-movie-extras")


def reduce_duplicates() -> int:
    return _run("plex-reduce-duplicates")
