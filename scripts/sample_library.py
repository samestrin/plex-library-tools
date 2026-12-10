"""A sample library for trying the tools: build it from samples/library.txt, run a tool, check its report.

  uv run python scripts/sample_library.py build /tmp/plt-sample
  plex_correct_tv_dirs /tmp/plt-sample/TV --report tv.json
  uv run python scripts/sample_library.py check tv.json

The files are empty; the tools read only names. A dry run never changes them.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import List

ROOT = Path(__file__).resolve().parent.parent
MANIFEST = ROOT / "samples" / "library.txt"
RANGE_RE = re.compile(r"\{(\d+)\.\.(\d+)\}")
LIBRARIES = {"plex_correct_tv_dirs": "TV", "plex_correct_anime_dirs": "Anime"}


@dataclass
class Folder:
    library: str
    name: str
    expect: str = ""
    why: str = ""
    files: List[str] = field(default_factory=list)


def expand(line: str) -> List[str]:
    """`S01E{01..03}` -> S01E01, S01E02, S01E03 (the width of the first number is kept)."""
    match = RANGE_RE.search(line)
    if not match:
        return [line]
    first, last = match.group(1), match.group(2)
    width = len(first) if first.startswith("0") else 0
    lines = []
    for n in range(int(first), int(last) + 1):
        lines.extend(expand(line[:match.start()] + str(n).zfill(width) + line[match.end():]))
    return lines


def parse(text: str) -> List[Folder]:
    folders: List[Folder] = []
    library = None
    for raw in text.splitlines():
        line = raw.strip()
        if not line or (line.startswith("#") and not line.startswith("## ")):
            continue
        if line.startswith("[") and line.endswith("]") and line[1:-1] in LIBRARIES.values():
            library = line[1:-1]
        elif line.startswith("## "):
            if library is None:
                raise ValueError(f"{line!r} comes before [TV] or [Anime]")
            folders.append(Folder(library, line[3:].strip()))
        elif not folders:
            raise ValueError(f"{line!r} comes before the first show folder")
        elif line.startswith("expect:"):
            folders[-1].expect = line[len("expect:"):].strip()
        elif line.startswith("why:"):
            folders[-1].why = line[len("why:"):].strip()
        else:
            folders[-1].files.extend(expand(line))
    return folders


def _inside(base: Path, rel: str) -> Path:
    """The path of `rel` under `base`; a path that would leave `base` is refused."""
    parts = PurePosixPath(rel).parts
    if not parts or PurePosixPath(rel).is_absolute() or ".." in parts:
        raise ValueError(f"{rel!r} must stay inside its folder")
    return base.joinpath(*parts)


def build(manifest: Path, out: Path) -> int:
    """Make every folder and file under `out` (which must be empty or new); returns the number of files."""
    if out.exists() and any(out.iterdir()):
        raise ValueError(f"{out} is not empty; give a new folder")
    paths = []
    for folder in parse(Path(manifest).read_text(encoding="utf-8")):
        base = _inside(out / folder.library, folder.name)
        paths.extend(_inside(base, rel) for rel in folder.files)  # every path is checked before any is made
    for path in paths:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()
    return len(paths)


def _same(a: str, b: str) -> bool:
    """Equal names; case and the apostrophe's shape don't count (Journey's vs Journey’s)."""
    norm = lambda s: s.replace("’", "'").casefold()  # noqa: E731
    return norm(a) == norm(b)


def check(manifest: Path, report: Path) -> int:
    """Compare a tool's --report with the expected names; 1 when any folder differs."""
    data = json.loads(Path(report).read_text(encoding="utf-8"))
    library = LIBRARIES.get(data.get("tool", ""))
    expected = [f for f in parse(Path(manifest).read_text(encoding="utf-8")) if library in (None, f.library)]
    got = {}
    for d in data.get("folders", []):
        status = d.get("status")
        if status in ("rename", "renamed"):
            got[d["folder"]] = d.get("proposed") or ""
        elif status == "ok":
            got[d["folder"]] = d["folder"]
        elif status == "needs_you":
            got[d["folder"]] = "needs you"
        else:
            got[d["folder"]] = f"{status}: {d.get('reason', '')}"
    matched = 0
    for folder in expected:
        if folder.name not in got:
            print(f"{folder.name}: not in the report")
        elif _same(got[folder.name], folder.expect):
            matched += 1
        else:
            print(f"{folder.name}: expected {folder.expect}, got {got[folder.name]}")
    print(f"{matched} of {len(expected)} match")
    return 0 if matched == len(expected) else 1


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    b = sub.add_parser("build", help="make the sample library in a new folder")
    b.add_argument("out", type=Path)
    c = sub.add_parser("check", help="compare a tool's --report with the expected names")
    c.add_argument("report", type=Path)
    for p in (b, c):
        p.add_argument("--manifest", type=Path, default=MANIFEST)
    args = parser.parse_args(argv)
    try:
        if args.command == "build":
            count = build(args.manifest, args.out)
            print(f"{count} files in {args.out}")
            return 0
        return check(args.manifest, args.report)
    except (OSError, ValueError) as err:
        print(f"sample_library: {err}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
