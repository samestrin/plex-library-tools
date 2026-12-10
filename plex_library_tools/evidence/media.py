"""Evidence from inside the files, read with ffprobe: audio languages, and for duplicates the video facts.

ffprobe is optional. Without it, or for a file it can't read, there is simply no
media evidence; nothing is guessed in its place.
"""

from __future__ import annotations

import json
import dataclasses
import math
import os
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from dataclasses import dataclass
from typing import Callable, Dict, Iterable, Optional, Tuple

from ..models import MediaEvidence
from ..net.cache import MISS, Cache
from .episodes import is_media_file

TIMEOUT = 30  # seconds per file; network shares can be slow
# ISO 639-2 (what ffprobe and TVDB give) to ISO 639-1 (what TMDB gives), for comparing them.
LANGUAGES = {
    "eng": "en", "jpn": "ja", "fre": "fr", "fra": "fr", "ger": "de", "deu": "de", "spa": "es", "ita": "it",
    "por": "pt", "rus": "ru", "chi": "zh", "zho": "zh", "kor": "ko", "dut": "nl", "nld": "nl", "swe": "sv",
    "nor": "no", "nob": "nb", "dan": "da", "fin": "fi", "pol": "pl", "tur": "tr", "ara": "ar", "heb": "he",
    "hin": "hi", "tha": "th", "vie": "vi", "ind": "id", "may": "ms", "msa": "ms", "cze": "cs", "ces": "cs",
    "gre": "el", "ell": "el", "hun": "hu", "rum": "ro", "ron": "ro", "ukr": "uk", "ice": "is", "isl": "is",
    "per": "fa", "fas": "fa", "tgl": "tl", "fil": "tl", "cat": "ca", "bul": "bg", "srp": "sr", "hrv": "hr",
}
UNKNOWN = {"und", "mis", "mul", "zxx", ""}


def language_code(raw: Optional[str]) -> Optional[str]:
    """A two-letter code where one is known ("jpn" -> "ja"); None for "und" or nothing."""
    if not raw:
        return None
    code = raw.strip().lower()
    if code in UNKNOWN:
        return None
    return LANGUAGES.get(code, code)


def ffprobe_runner(path: Path) -> Optional[str]:
    try:
        done = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "stream=codec_type:stream_tags=language", "-of", "json", str(path)],
            capture_output=True, text=True, timeout=TIMEOUT,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return done.stdout if done.returncode == 0 else None


def probe_folder(folder: Path, runner: Optional[Callable[[Path], Optional[str]]] = None, sample: int = 3) -> Optional[MediaEvidence]:
    """Read up to `sample` media files; None when ffprobe is not installed."""
    if runner is None:
        if shutil.which("ffprobe") is None:
            return None
        runner = ffprobe_runner
    files = []
    for dirpath, dirnames, filenames in os.walk(folder):
        dirnames[:] = sorted(d for d in dirnames if not d.startswith("."))
        files.extend(Path(dirpath) / f for f in sorted(filenames) if not f.startswith(".") and is_media_file(Path(f)))
        if len(files) >= sample:
            break
    evidence = MediaEvidence()
    for path in files[:sample]:
        output = runner(path)
        try:
            streams = json.loads(output or "").get("streams") or []
        except ValueError:
            continue
        audio = [s for s in streams if s.get("codec_type") == "audio"]
        code = language_code((audio[0].get("tags") or {}).get("language")) if audio else None
        if code:
            evidence.audio_languages[code] = evidence.audio_languages.get(code, 0) + 1
    return evidence


HDR_TRANSFERS = {"smpte2084", "arib-std-b67"}  # PQ (HDR10, Dolby Vision) and HLG


@dataclass(frozen=True)
class MediaFile:
    """What plex_reduce_duplicates compares between copies of one episode or movie."""

    height: int
    duration: float  # seconds
    codec: str
    hdr: bool
    audio: Tuple[Optional[str], ...]  # language code of each audio track ("ja"); None when the file does not say
    subtitles: Tuple[str, ...]  # language code of each subtitle track that names one
    size: int  # bytes


def ffprobe_file_runner(path: Path) -> Optional[str]:
    try:
        done = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries",
             "stream=codec_type,codec_name,height,color_transfer:stream_disposition=attached_pic:stream_tags=language:format=duration",
             "-of", "json", str(path)],
            capture_output=True, text=True, timeout=TIMEOUT,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return done.stdout if done.returncode == 0 else None


def probe_file(path: Path, runner: Optional[Callable[[Path], Optional[str]]] = None) -> Optional[MediaFile]:
    """One file's video, audio and subtitle facts; None without ffprobe, or when there is no video or no duration."""
    if runner is None:
        if shutil.which("ffprobe") is None:
            return None
        runner = ffprobe_file_runner
    try:
        data = json.loads(runner(Path(path)) or "")
        streams = data.get("streams") or []
        duration = float((data.get("format") or {}).get("duration"))
        size = os.stat(path).st_size
    except (ValueError, TypeError, AttributeError, OSError):
        return None
    if not math.isfinite(duration) or duration <= 0:  # no real length: it can't be compared
        return None
    videos = [s for s in streams if s.get("codec_type") == "video" and not (s.get("disposition") or {}).get("attached_pic")]
    if not videos or not videos[0].get("height"):
        return None
    video = videos[0]

    def lang(stream) -> Optional[str]:
        return language_code((stream.get("tags") or {}).get("language"))

    return MediaFile(
        height=int(video["height"]),
        duration=duration,
        codec=str(video.get("codec_name") or ""),
        hdr=video.get("color_transfer") in HDR_TRANSFERS,
        audio=tuple(lang(s) for s in streams if s.get("codec_type") == "audio"),
        subtitles=tuple(code for s in streams if s.get("codec_type") == "subtitle" for code in [lang(s)] if code),
        size=size,
    )


PROBE_TTL = 90 * 86400  # a file that keeps its size and modification time is probed again after 90 days


class Prober:
    """probe_file with a cache and parallel workers. Each file is probed once per run; a cached result is used
    while the file keeps its size and modification time. Only ffprobe runs on the worker threads: the cache
    (SQLite) is read and written on the calling thread. A failed probe is not cached, so it is tried again."""

    def __init__(self, probe: Callable[[Path], Optional[MediaFile]] = probe_file, cache: Optional[Cache] = None, workers: int = 1):
        if workers < 1:
            raise ValueError("workers must be at least 1")
        self.probe, self.cache, self.workers = probe, cache or Cache(None), workers
        self.seen: Dict[Path, Optional[MediaFile]] = {}

    def __call__(self, path: Path) -> Optional[MediaFile]:
        if path not in self.seen:
            self.prefetch([path])
        return self.seen[path]

    def prefetch(self, paths: Iterable[Path]) -> None:
        """Probe every path not seen yet, up to `workers` at a time."""
        todo, keys = [], {}
        for path in dict.fromkeys(paths):
            if path in self.seen:
                continue
            keys[path] = key = self._key(path)
            stored = self.cache.get("probe", key) if key else MISS
            info = None if stored is MISS else _media_from(stored)
            if info is None:
                todo.append(path)  # not cached, or a row this version can't read
            else:
                self.seen[path] = info
        if not todo:
            return
        if self.workers == 1 or len(todo) == 1:
            results = [self._safe(p) for p in todo]
        else:
            with ThreadPoolExecutor(max_workers=min(self.workers, len(todo))) as pool:
                results = list(pool.map(self._safe, todo))
        for path, info in zip(todo, results):
            self.seen[path] = info
            if info is not None and keys[path] and self._key(path) == keys[path]:  # not changed while it was read
                self.cache.set("probe", keys[path], dataclasses.asdict(info), PROBE_TTL)

    def _safe(self, path: Path) -> Optional[MediaFile]:
        try:
            return self.probe(path)
        except (OSError, ValueError):
            return None

    @staticmethod
    def _key(path: Path) -> Optional[str]:
        try:
            stat = os.stat(path)
        except OSError:
            return None
        return f"{Path(path).resolve()}|{stat.st_size}|{stat.st_mtime_ns}"


def _media_from(stored: dict) -> Optional[MediaFile]:
    try:
        return MediaFile(**{**stored, "audio": tuple(stored["audio"]), "subtitles": tuple(stored["subtitles"])})
    except (TypeError, KeyError):
        return None
