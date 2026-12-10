"""Fake show databases with real-world shows that share a name."""

from __future__ import annotations

import dataclasses
from typing import Dict, List

from plex_library_tools.evidence.text import squash
from plex_library_tools.models import Candidate


def counts(seasons: Dict[int, int]) -> Dict[int, int]:
    return dict(seasons)


TVDB_SHOWS = [
    Candidate("tvdb", "90001", "Starhold Keldar", 2004, ("SHV",), "eng",
              season_counts=counts({0: 30, 1: 13, 2: 20, 3: 20, 4: 20}), external_ids={"tmdb": "9001"}, detailed=True,
              episode_titles={(1, 1): "41", (1, 2): "Drift"}),
    Candidate("tvdb", "90002", "Starhold Keldar", 1978, (), "eng",
              season_counts=counts({1: 21}), external_ids={"tmdb": "9002"}, detailed=True,
              episode_titles={(1, 1): "Tale of a Far Shore"}),
    Candidate("tvdb", "90041", "Tōkaren", 2024, ("Tokaren",), "eng",
              season_counts=counts({1: 10}), external_ids={"tmdb": "9041"}, detailed=True),
    Candidate("tvdb", "90042", "Tōkaren", 1980, ("Tokaren",), "eng",
              season_counts=counts({1: 5}), detailed=True),
    Candidate("tvdb", "90011", "Captain Meridian", 1963, (), "eng", season_counts=counts({s: 10 for s in range(1, 27)}), detailed=True),
    Candidate("tvdb", "90012", "Captain Meridian", 2005, (), "eng", season_counts=counts({s: 13 for s in range(1, 14)}), detailed=True),
    Candidate("tvdb", "90021", "1931", 2022, (), "eng", season_counts=counts({1: 8, 2: 8}), detailed=True),
    Candidate("tvdb", "90051", "Copper Creek", 2008, (), "eng", season_counts=counts({1: 7, 2: 13, 3: 13, 4: 13, 5: 16}), detailed=True),
    Candidate("tvdb", "999001", "Starhold Keldar Fan Film", None, (), "eng", detailed=True),
]
TMDB_SHOWS = [
    Candidate("tmdb", "9001", "Starhold Keldar", 2004, (), "en",
              season_counts=counts({0: 30, 1: 13, 2: 20, 3: 20, 4: 20}), external_ids={"tvdb": "90001"}, detailed=True),
    Candidate("tmdb", "9002", "Starhold Keldar", 1978, (), "en",
              season_counts=counts({1: 21}), external_ids={"tvdb": "90002"}, detailed=True),
    Candidate("tmdb", "9041", "Tōkaren", 2024, ("Tokaren",), "en", season_counts=counts({1: 10}), external_ids={"tvdb": "90041"}, detailed=True),
    Candidate("tmdb", "8888", "Starhold Keldar: Iron & Cinder", 2012, (), "en", season_counts=counts({1: 10}), detailed=True),
]


class FakeSource:
    """search() returns the basics of every show whose name contains the query; details() the rest."""

    def __init__(self, name: str, shows: List[Candidate]):
        self.name = name
        self.shows = {c.id: c for c in shows}
        self.searches: List[str] = []
        self.detail_calls: List[str] = []

    def search(self, query: str) -> List[Candidate]:
        self.searches.append(query)
        q = squash(query)
        return [
            dataclasses.replace(c, season_counts={}, episode_titles={}, external_ids={}, detailed=False)
            for c in self.shows.values()
            if q and (q in squash(c.name) or any(q == squash(a) for a in c.aliases))
        ]

    def details(self, candidate: Candidate) -> Candidate:
        self.detail_calls.append(candidate.id)
        return self.shows[candidate.id]


def sources():
    return [FakeSource("tvdb", TVDB_SHOWS), FakeSource("tmdb", TMDB_SHOWS)]
