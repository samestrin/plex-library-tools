"""Settings and keys: the command line wins, then the environment, then .env files."""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Dict, Iterable, Mapping, Optional


def default_env_files() -> list:
    home = Path.home()
    return [
        Path.cwd() / ".env",
        home / ".config" / "plex-library-tools" / ".env",
        home / ".media-library-tools" / ".env",  # the old tools' file, so existing keys keep working
    ]


def read_env_file(path: Path) -> Dict[str, str]:
    """KEY=VALUE lines; comments, `export` and quotes are allowed. A missing file is empty."""
    values: Dict[str, str] = {}
    try:
        text = Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return values
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[len("export "):]
        key, value = line.split("=", 1)
        value = value.strip()
        if value[:1] in ("'", '"') and value[0] in value[1:]:
            value = value[1:value.index(value[0], 1)]  # quoted: anything after the closing quote is ignored
        else:
            value = re.split(r"\s+#", value, maxsplit=1)[0].strip()  # " # comment" ends an unquoted value
        values[key.strip()] = value
    return values


def get_setting(
    name: str,
    cli: Optional[str] = None,
    env: Optional[Mapping[str, str]] = None,
    files: Optional[Iterable[Path]] = None,
) -> Optional[str]:
    """The first non-empty value from the command line, the environment, then each file in order."""
    if cli:
        return cli
    value = (os.environ if env is None else env).get(name)
    if value:
        return value
    for path in default_env_files() if files is None else files:
        value = read_env_file(path).get(name)
        if value:
            return value
    return None
