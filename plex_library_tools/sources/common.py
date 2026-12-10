"""Helpers shared by the database clients."""

from __future__ import annotations

import re
from typing import Any, Iterable, Optional, Tuple

from ..evidence.folder import valid_year

SEARCH_TTL = 7 * 24 * 3600
EMPTY_TTL = 24 * 3600  # an empty search is asked again sooner
DETAILS_TTL = 30 * 24 * 3600
NAME_YEAR_RE = re.compile(r"\s*\((\d{4})\)$")
YEAR_OR_DATE_RE = re.compile(r"([0-9]{4})(?:-[0-9]{2}(?:-[0-9]{2})?)?$")


def parse_year(raw: Any) -> Optional[int]:
    """A year from 2004, "2004" or "2004-10-14"; anything else is None."""
    if isinstance(raw, bool):
        return None
    if isinstance(raw, int):
        return raw if valid_year(raw) else None
    if isinstance(raw, str):
        match = YEAR_OR_DATE_RE.match(raw.strip())
        if match and valid_year(int(match.group(1))):
            return int(match.group(1))
    return None


def clean_name(name: str) -> str:
    """A database name without the year some databases add to tell remakes apart."""
    return NAME_YEAR_RE.sub("", name or "").strip()


def aliases(name: str, *groups: Iterable[str]) -> Tuple[str, ...]:
    """Every other name, once each, in order, without the main name."""
    seen = [name]
    for group in groups:
        for alias in group:
            alias = (alias or "").strip()
            if alias and alias not in seen:
                seen.append(alias)
    return tuple(seen[1:])
