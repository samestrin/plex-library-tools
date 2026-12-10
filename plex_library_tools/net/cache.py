"""A small SQLite cache for database replies, with a time to live per entry."""

from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path
from typing import Any, Callable, Optional

DEFAULT_PATH = Path.home() / ".cache" / "plex-library-tools" / "cache.db"


class _Miss:
    def __repr__(self) -> str:
        return "MISS"


MISS = _Miss()  # returned by get() when nothing (or nothing fresh) is stored


class Cache:
    """Path None turns the cache off (every get is a miss, set does nothing)."""

    def __init__(self, path: Optional[Path] = DEFAULT_PATH, clock: Callable[[], float] = time.time):
        self.clock = clock
        self.db = None
        if path is not None:
            Path(path).parent.mkdir(parents=True, exist_ok=True)
            self.db = sqlite3.connect(str(path))
            self.db.execute(
                "CREATE TABLE IF NOT EXISTS cache (namespace TEXT, key TEXT, value TEXT, expires REAL,"
                " PRIMARY KEY (namespace, key))"
            )
            self.db.execute("DELETE FROM cache WHERE expires < ?", (self.clock(),))
            self.db.commit()

    def close(self) -> None:
        if self.db is not None:
            self.db.close()
            self.db = None

    def __enter__(self) -> "Cache":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def get(self, namespace: str, key: str) -> Any:
        if self.db is None:
            return MISS
        row = self.db.execute("SELECT value, expires FROM cache WHERE namespace = ? AND key = ?", (namespace, key)).fetchone()
        if row is None or row[1] < self.clock():
            return MISS
        return json.loads(row[0])

    def set(self, namespace: str, key: str, value: Any, ttl: float) -> None:
        if self.db is None:
            return
        self.db.execute(
            "INSERT OR REPLACE INTO cache (namespace, key, value, expires) VALUES (?, ?, ?, ?)",
            (namespace, key, json.dumps(value), self.clock() + ttl),
        )
        self.db.commit()

    def cached(self, namespace: str, key: str, fetch: Callable[[], Any], ttl: float, empty_ttl: float) -> Any:
        """Return the stored value, or fetch and store it; empty results are kept for empty_ttl."""
        value = self.get(namespace, key)
        if value is MISS:
            value = fetch()
            self.set(namespace, key, value, empty_ttl if not value else ttl)
        return value

    def clear(self) -> None:
        if self.db is not None:
            self.db.execute("DELETE FROM cache")
            self.db.commit()
