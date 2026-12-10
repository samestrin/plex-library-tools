"""Entry points for the installed commands that answer -v, -V and --version before any tool module loads.

pyproject.toml points each command at a function here; it imports the tool only for every other argument list.
The .pyz files do the same in their own __main__ (scripts/build_zipapp.py).
"""

from __future__ import annotations

import importlib
import sys

from . import __version__

VERSION_FLAGS = (["-v"], ["-V"], ["--version"])


def _run(target: str) -> int:
    if sys.argv[1:] in VERSION_FLAGS:
        print(__version__)
        return 0
    module, _, function = target.partition(":")
    return getattr(importlib.import_module(module), function or "main")()


def home() -> int:
    return _run("plex_library_tools.cli.home")


def correct_tv_dirs() -> int:
    return _run("plex_library_tools.cli.tv")


def correct_anime_dirs() -> int:
    return _run("plex_library_tools.cli.anime")


def correct_dirs() -> int:
    return _run("plex_library_tools.cli.correct_dirs")


def make_seasons() -> int:
    return _run("plex_library_tools.cli.make_seasons:main_one")


def make_all_seasons() -> int:
    return _run("plex_library_tools.cli.make_seasons:main_all")


def make_shows() -> int:
    return _run("plex_library_tools.cli.make_shows")


def make_movie_years() -> int:
    return _run("plex_library_tools.cli.make_movie_years")


def make_movie_extras() -> int:
    return _run("plex_library_tools.cli.make_movie_extras")


def reduce_duplicates() -> int:
    return _run("plex_library_tools.cli.reduce_duplicates")
