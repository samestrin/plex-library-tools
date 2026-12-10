"""Build each tool as one runnable file: copy it to /usr/local/bin, chmod +x, run.

The file is a Python zip app holding the same package that pip installs; nothing
is generated or injected.
"""

from __future__ import annotations

import argparse
import shutil
import tempfile
import zipapp
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOOLS = {
    "plex-library-tools": "plex_library_tools.cli.home",
    "plex_correct_tv_dirs": "plex_library_tools.cli.tv",
    "plex_correct_anime_dirs": "plex_library_tools.cli.anime",
    "plex_correct_dirs": "plex_library_tools.cli.correct_dirs",
    "plex_make_seasons": "plex_library_tools.cli.make_seasons:main_one",
    "plex_make_all_seasons": "plex_library_tools.cli.make_seasons:main_all",
    "plex_make_shows": "plex_library_tools.cli.make_shows",
    "plex_make_movie_years": "plex_library_tools.cli.make_movie_years",
    "plex_make_movie_extras": "plex_library_tools.cli.make_movie_extras",
    "plex_reduce_duplicates": "plex_library_tools.cli.reduce_duplicates",
}


# The version flags answer before the tool's modules load (AXI: agents check --version often). The package's
# __init__ is a leaf module that only sets __version__.
MAIN = """import sys

if sys.argv[1:] in (["-v"], ["-V"], ["--version"]):
    from plex_library_tools import __version__
    print(__version__)
    sys.exit(0)
from {module} import {function} as main

sys.exit(main())
"""


def build(out: Path) -> list:
    out.mkdir(parents=True, exist_ok=True)
    built = []
    for name, entry in TOOLS.items():
        module, _, function = entry.partition(":")
        with tempfile.TemporaryDirectory() as tmp:
            stage = Path(tmp) / "app"
            shutil.copytree(ROOT / "plex_library_tools", stage / "plex_library_tools",
                            ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
            (stage / "__main__.py").write_text(MAIN.format(module=module, function=function or "main"), encoding="utf-8")
            target = out / f"{name}.pyz"
            zipapp.create_archive(stage, target, interpreter="/usr/bin/env python3", compressed=True)
            built.append(target)
    return built


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", default=str(ROOT / "dist"), help="output folder (default: dist/)")
    for path in build(Path(parser.parse_args().out)):
        print(path)


if __name__ == "__main__":
    main()
