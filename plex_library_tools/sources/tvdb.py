"""TheTVDB v4: login with an API key (and a subscriber PIN if needed), then Bearer token calls."""

from __future__ import annotations

import dataclasses
from typing import Any, Dict, List, Optional
from urllib.parse import parse_qs, urlsplit

from ..evidence.text import fold
from ..models import Candidate
from ..net.cache import MISS, Cache
from ..net.http import Http, HttpError
from .common import DETAILS_TTL, EMPTY_TTL, SEARCH_TTL, aliases, clean_name, parse_year

__all__ = ["TVDB", "parse_year"]

BASE = "https://api4.thetvdb.com/v4"
MAX_PAGES = 20


class TVDB:
    name = "tvdb"

    def __init__(self, http: Http, api_key: str, pin: Optional[str] = None, cache: Optional[Cache] = None):
        self.http = http
        self.api_key = api_key
        self.pin = pin
        self.cache = cache or Cache(None)
        self.token: Optional[str] = None
        http.add_secret(api_key)
        http.add_secret(pin)

    def _login(self) -> None:
        payload = {"apikey": self.api_key}
        if self.pin:
            payload["pin"] = self.pin
        reply = self.http.post_json(f"{BASE}/login", payload)
        self.token = ((reply or {}).get("data") or {}).get("token")
        if not self.token:
            raise HttpError("TVDB login returned no token")
        self.http.add_secret(self.token)

    def _get(self, path: str, params: Optional[Dict[str, Any]] = None) -> Any:
        for attempt in (1, 2):
            if not self.token:
                self._login()
            try:
                return self.http.get_json(f"{BASE}{path}", params=params, headers={"Authorization": f"Bearer {self.token}"})
            except HttpError as err:
                if err.status == 401 and attempt == 1:
                    self.token = None  # expired: log in again, once
                    continue
                raise
        raise AssertionError("unreachable")  # pragma: no cover

    def search(self, query: str) -> List[Candidate]:
        """Every series TVDB returns for the query, in TVDB's order."""
        rows = self.cache.cached(
            "tvdb:search", fold(query),
            lambda: (self._get("/search", {"query": query, "type": "series"}) or {}).get("data") or [],
            ttl=SEARCH_TTL, empty_ttl=EMPTY_TTL,
        )
        return [self._from_search(row) for row in rows if row.get("tvdb_id")]

    @staticmethod
    def _from_search(row: Dict[str, Any]) -> Candidate:
        raw_name = row.get("name") or ""
        # The English translation first: the database title becomes the folder title by default.
        name = clean_name((row.get("translations") or {}).get("eng") or "") or clean_name(raw_name)
        overviews = row.get("overviews") or {}
        return Candidate(
            source="tvdb",
            id=str(row["tvdb_id"]),
            name=name,
            year=parse_year(row.get("year")),
            aliases=aliases(name, [raw_name], row.get("aliases") or [], (row.get("translations") or {}).values()),
            original_language=row.get("primary_language"),
            overview=overviews.get("eng") or row.get("overview") or "",
        )

    def details(self, candidate: Candidate) -> Candidate:
        """Add aliases, other databases' IDs, season counts and episode titles.

        If the episode list could not be read to the end, the result is not cached and
        is marked not detailed, so partial counts are never trusted.
        """
        if candidate.source != "tvdb":
            raise ValueError(f"TVDB cannot add details to a {candidate.source} candidate")
        data = self.cache.get("tvdb:details", candidate.id)
        if data is MISS:
            data = self._fetch_details(candidate.id)
            if data["complete"]:
                self.cache.set("tvdb:details", candidate.id, data, ttl=DETAILS_TTL)
        series = data.get("series") or {}
        numbers: Dict[int, set] = {}
        titles = {}
        for episode in data.get("episodes") or []:
            season, number = episode.get("seasonNumber"), episode.get("number")
            if season is None or number is None:
                continue
            numbers.setdefault(season, set()).add(number)
            if episode.get("name"):
                titles[(season, number)] = episode["name"]
        counts = {season: len(found) for season, found in numbers.items()}
        ids = {}
        for remote in series.get("remoteIds") or []:
            source = (remote.get("sourceName") or "").lower()
            if source == "themoviedb.com":
                ids["tmdb"] = str(remote.get("id"))
            elif source == "imdb":
                ids["imdb"] = str(remote.get("id"))
        return dataclasses.replace(
            candidate,
            year=parse_year(series.get("year")) or candidate.year,
            aliases=aliases(candidate.name, candidate.aliases, [a.get("name") for a in series.get("aliases") or []]),
            original_language=series.get("originalLanguage") or candidate.original_language,
            season_counts=dict(sorted(counts.items())),
            episode_titles=titles,
            external_ids=ids,
            detailed=bool(data.get("complete")),
        )

    def _fetch_details(self, series_id: str) -> Dict[str, Any]:
        series = (self._get(f"/series/{series_id}/extended", {"short": "true"}) or {}).get("data") or {}
        episodes = []
        page, complete = 0, False
        for _ in range(MAX_PAGES):
            reply = self._get(f"/series/{series_id}/episodes/default", {"page": page}) or {}
            episodes.extend((reply.get("data") or {}).get("episodes") or [])
            following = (reply.get("links") or {}).get("next")
            if not following:
                complete = True
                break
            try:
                next_page = int(parse_qs(urlsplit(following).query).get("page", [page + 1])[0])
            except ValueError:
                next_page = page + 1
            if next_page <= page:  # a link that does not move forward ends the list
                complete = True
                break
            page = next_page
        return {"series": series, "episodes": episodes, "complete": complete}
