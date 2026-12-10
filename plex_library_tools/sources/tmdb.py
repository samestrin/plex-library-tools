"""TMDB v3 with the v4 read access token in the Authorization header, never a key in the URL."""

from __future__ import annotations

import dataclasses
from typing import Any, Dict, List, Optional

from ..evidence.text import fold
from ..models import Candidate
from ..net.cache import Cache
from ..net.http import Http
from .common import DETAILS_TTL, EMPTY_TTL, SEARCH_TTL, aliases, parse_year

BASE = "https://api.themoviedb.org/3"
MAX_PAGES = 5  # 100 shows: more than any real title search needs


class TMDB:
    name = "tmdb"

    def __init__(self, http: Http, token: str, cache: Optional[Cache] = None):
        self.http = http
        self.token = token
        self.cache = cache or Cache(None)
        http.add_secret(token)

    def _get(self, path: str, params: Optional[Dict[str, Any]] = None) -> Any:
        return self.http.get_json(f"{BASE}{path}", params=params, headers={"Authorization": f"Bearer {self.token}"})

    def search(self, query: str) -> List[Candidate]:
        """Every TV show TMDB returns (up to MAX_PAGES pages of 20), in TMDB's order."""
        rows = self.cache.cached("tmdb:search", fold(query), lambda: self._search_pages(query), ttl=SEARCH_TTL, empty_ttl=EMPTY_TTL)
        return [self._from_search(row) for row in rows if row.get("id") is not None]

    def _search_pages(self, query: str) -> List[Dict[str, Any]]:
        rows: List[Dict[str, Any]] = []
        for page in range(1, MAX_PAGES + 1):
            reply = self._get("/search/tv", {"query": query, "include_adult": "false", "page": page}) or {}
            rows.extend(reply.get("results") or [])
            if page >= (reply.get("total_pages") or 1):
                break
        return rows

    @staticmethod
    def _from_search(row: Dict[str, Any]) -> Candidate:
        name = (row.get("name") or "").strip()
        return Candidate(
            source="tmdb",
            id=str(row["id"]),
            name=name,
            year=parse_year(row.get("first_air_date")),
            aliases=aliases(name, [row.get("original_name") or ""]),
            original_language=row.get("original_language"),
            overview=row.get("overview") or "",
        )

    def details(self, candidate: Candidate) -> Candidate:
        """Add alternative titles, other databases' IDs and episode counts per season."""
        if candidate.source != "tmdb":
            raise ValueError(f"TMDB cannot add details to a {candidate.source} candidate")
        data = self.cache.cached(
            "tmdb:details", candidate.id,
            lambda: self._get(f"/tv/{candidate.id}", {"append_to_response": "alternative_titles,external_ids"}) or {},
            ttl=DETAILS_TTL, empty_ttl=EMPTY_TTL,
        )
        counts = {
            s["season_number"]: s.get("episode_count") or 0
            for s in data.get("seasons") or []
            if s.get("season_number") is not None
        }
        external = data.get("external_ids") or {}
        ids = {}
        if external.get("tvdb_id"):
            ids["tvdb"] = str(external["tvdb_id"])
        if external.get("imdb_id"):
            ids["imdb"] = str(external["imdb_id"])
        alternatives = [t.get("title") for t in (data.get("alternative_titles") or {}).get("results") or []]
        return dataclasses.replace(
            candidate,
            year=parse_year(data.get("first_air_date")) or candidate.year,
            aliases=aliases(candidate.name, candidate.aliases, [data.get("original_name") or ""], alternatives),
            original_language=data.get("original_language") or candidate.original_language,
            season_counts=dict(sorted(counts.items())),
            external_ids=ids,
            detailed=True,
        )
