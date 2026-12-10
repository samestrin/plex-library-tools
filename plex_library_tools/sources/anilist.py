"""AniList: anime titles in English, romaji and the native script. No key is needed.

One AniList entry is one season, so it gives no season list; its episode count
is for that entry only. Requests are paced, because AniList allows about 30 a
minute when it is busy; answers from the cache never wait.
"""

from __future__ import annotations

import time
from typing import Any, Callable, Dict, List, Optional

from ..evidence.text import fold
from ..models import Candidate
from ..net.cache import Cache
from ..net.http import Http, HttpError
from .common import EMPTY_TTL, SEARCH_TTL, aliases, parse_year

URL = "https://graphql.anilist.co/"
DELAY = 2.1  # seconds between requests: under 30 a minute
SKIP_FORMATS = {"MOVIE", "MUSIC"}  # these tools name show folders
COUNTRY_LANGUAGE = {"JP": "ja", "CN": "zh", "KR": "ko", "TW": "zh"}
QUERY = """
query ($search: String) {
  Page(perPage: 10) {
    media(search: $search, type: ANIME, isAdult: false, sort: SEARCH_MATCH) {
      id
      title { romaji english native }
      synonyms
      startDate { year }
      format
      episodes
      countryOfOrigin
    }
  }
}
"""


class AniList:
    name = "anilist"

    def __init__(self, http: Http, cache: Optional[Cache] = None, clock: Callable[[], float] = time.monotonic,
                 sleep: Callable[[float], None] = time.sleep):
        self.http = http
        self.cache = cache or Cache(None)
        self.clock = clock
        self.sleep = sleep
        self._last: Optional[float] = None

    def _query(self, query: str) -> List[Dict[str, Any]]:
        if self._last is not None:
            wait = DELAY - (self.clock() - self._last)
            if wait > 0:
                self.sleep(wait)
        try:
            reply = self.http.post_json(URL, {"query": QUERY, "variables": {"search": query}})
        finally:
            self._last = self.clock()
        reply = reply if isinstance(reply, dict) else {}
        if reply.get("errors"):
            messages = "; ".join(str(e.get("message")) for e in reply["errors"] if isinstance(e, dict))
            raise HttpError(f"AniList returned an error: {messages or 'unknown'}")
        rows = ((reply.get("data") or {}).get("Page") or {}).get("media") or []
        return [row for row in rows if isinstance(row, dict)]

    def search(self, query: str) -> List[Candidate]:
        """Every anime AniList returns for the query (movies and music videos left out), in AniList's order."""
        rows = self.cache.cached("anilist:search", fold(query), lambda: self._query(query), ttl=SEARCH_TTL, empty_ttl=EMPTY_TTL)
        found = []
        for row in rows:
            if row.get("id") is None or row.get("format") in SKIP_FORMATS:
                continue
            title = row.get("title") or {}
            english, romaji, native = (title.get(k) or "" for k in ("english", "romaji", "native"))
            name = (english or romaji or native).strip()
            if not name:
                continue
            found.append(Candidate(
                source="anilist",
                id=str(row["id"]),
                name=name,
                year=parse_year((row.get("startDate") or {}).get("year")),
                aliases=aliases(name, [english, romaji, native], row.get("synonyms") or []),
                original_language=COUNTRY_LANGUAGE.get(row.get("countryOfOrigin") or ""),
                episodes=row.get("episodes") if isinstance(row.get("episodes"), int) else None,
                detailed=True,  # a search gives all AniList has
            ))
        return found

    def details(self, candidate: Candidate) -> Candidate:
        if candidate.source != "anilist":
            raise ValueError(f"AniList cannot add details to a {candidate.source} candidate")
        return candidate
