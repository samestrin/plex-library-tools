"""Data the tools pass between their parts."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, FrozenSet, List, Optional, Tuple


@dataclass(frozen=True)
class FolderName:
    """What a show folder's own name says."""

    title: str
    year: Optional[int]
    tags: Tuple[str, ...] = ()
    release_style: bool = False  # dots or underscores for spaces: the title lost its punctuation
    search_titles: Tuple[str, ...] = ()  # the title without bracketed alternate titles, then each alternate


@dataclass
class EpisodeEvidence:
    """What the media files inside a show folder say."""

    counts: Dict[int, int] = field(default_factory=dict)  # season -> episode count (0 = specials)
    release_years: Dict[int, int] = field(default_factory=dict)  # year -> files that carry it
    episode_titles: Dict[Tuple[int, int], Tuple[str, ...]] = field(default_factory=dict)  # (season, episode) -> every distinct title
    unseasoned: int = 0  # distinct episode numbers in files with no season ("Lirien - 01"), as anime is often named
    numbers: Dict[int, FrozenSet[int]] = field(default_factory=dict)  # season -> its episode numbers
    unseasoned_numbers: FrozenSet[int] = frozenset()  # the episode numbers of files with no season

    @property
    def max_season(self) -> Optional[int]:
        """The highest regular season on disk (specials do not count)."""
        regular = [s for s in self.counts if s > 0]
        return max(regular) if regular else None


@dataclass
class Candidate:
    """One show from a database that a folder might be. Searches give the basics; details() adds the rest."""

    source: str  # "tvdb", "tmdb" or "anilist"
    id: str
    name: str
    year: Optional[int]
    aliases: Tuple[str, ...] = ()
    original_language: Optional[str] = None  # as the database gives it ("eng" on TVDB, "en" on TMDB)
    overview: str = ""
    season_counts: Dict[int, int] = field(default_factory=dict)  # season -> episodes (0 = specials)
    episode_titles: Dict[Tuple[int, int], str] = field(default_factory=dict)
    external_ids: Dict[str, str] = field(default_factory=dict)  # e.g. {"tmdb": "9001", "imdb": "tt9900001"}
    detailed: bool = False
    episodes: Optional[int] = None  # AniList: the episodes of this one entry (one season)

    @property
    def key(self) -> str:
        return f"{self.source}:{self.id}"


@dataclass
class Decision:
    """What the tool decided for one folder, and why. The report is written from this."""

    folder: str
    path: str
    status: str  # "rename", "ok", "needs_you" or "error"
    reason: str
    proposed: Optional[str] = None
    chosen: Optional[str] = None  # e.g. "tvdb:90001+tmdb:9001"
    score: Optional[float] = None
    margin: Optional[float] = None
    decided_by: Optional[str] = None  # "folder" (it already had a year), "evidence", "llm", "override" or "rules" (no database)
    candidates: List[dict] = field(default_factory=list)  # shows still in the running, best first
    removed: List[dict] = field(default_factory=list)  # shows ruled out, each with its reason
    suggested: List[str] = field(default_factory=list)  # titles the LLM suggested and the tool searched
    moves: List[dict] = field(default_factory=list)  # files a tool moves: {"from": ..., "to": ...}, relative to the report's path
    skipped: List[dict] = field(default_factory=list)  # files a tool leaves where they are: {"file": ..., "reason": ...}
    # What --review can offer when the folder needs you: {"status": "move" or "rename", "moves": [...] made with any
    # answer, "questions": [{"question": ..., "options": [{"label": ..., "moves": [...], "proposed": ...}]}]}.
    choices: Optional[dict] = None


@dataclass
class MediaEvidence:
    """What ffprobe reads from a few of the folder's files."""

    audio_languages: Dict[str, int] = field(default_factory=dict)  # two-letter code of each file's first audio track -> files
