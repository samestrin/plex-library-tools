"""plex_correct_tv_dirs: name TV show folders `Title (Year)` from evidence, never from a guess."""

from __future__ import annotations

from typing import List, Optional

from ..net.cache import Cache
from ..net.config import get_setting
from ..net.http import Http
from ..scoring import ACCEPT
from ..sources.tmdb import TMDB
from ..sources.tvdb import TVDB
from . import common, runner

PROG = "plex_correct_tv_dirs"
DESCRIPTION = (
    "Rename TV show folders to `Title (Year)`. Each folder's name and files are compared with TVDB and "
    "TMDB, and a folder is renamed only when the evidence picks one show clearly. Without --execute, "
    "nothing is changed."
)


def make_sources(args, cache: Cache):
    """The databases there are keys for. Each source gets its own HTTP client, so its secrets stay its own."""
    found = []
    tvdb_key = get_setting("TVDB_API_KEY", args.tvdb_key)
    if tvdb_key:
        found.append(TVDB(Http(), tvdb_key, get_setting("TVDB_PIN", args.tvdb_pin), cache))
    tmdb_token = get_setting("TMDB_READ_ACCESS_TOKEN", args.tmdb_token)
    if tmdb_token:
        found.append(TMDB(Http(), tmdb_token, cache))
    return found


def main(argv: Optional[List[str]] = None) -> int:
    args = common.build_parser(PROG, DESCRIPTION).parse_args(argv)
    return runner.execute(args, PROG, make_sources, ACCEPT)
