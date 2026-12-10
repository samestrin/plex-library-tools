"""Benchmark: the size of each tool's AXI result in TOON (--axi) against the same result in JSON (--json).

It builds a made-up library of empty files in a temporary folder and runs each tool there with a clean
environment: no PLT_* or database settings, no network, and a PATH with nothing on it, so no ffprobe. Each
tool runs once untimed (to warm the caches), then once with --json and once with --axi (with --full where the
tool has it, so both hold every row). The JSON must parse and, when the toon-format package is installed, the
TOON must decode to the same data. Bytes are counted with the temporary folder's path replaced by a fixed one,
so the byte counts are the same on every machine; tokens are bytes / 4 (no tokenizer). Times vary by machine.

Usage:  uv run python benchmarks/axi_size.py [-o benchmarks/RESULTS.md] [--size N]
"""

from __future__ import annotations

import argparse
import datetime
import json
import platform
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from plex_library_tools import __version__  # noqa: E402

FIXED_ROOT = "/bench"  # the temporary folder's path, as counted
EXCLUDED = {  # tools that are not measured, and why (a test checks every other tool is)
    "plex_correct_tv_dirs": "its time and output are the TVDB and TMDB lookups (network)",
    "plex_correct_anime_dirs": "its time and output are the AniList, TMDB and TVDB lookups (network)",
}
COMMANDS = (  # (name, module, folder, flags, folders in the library for this command)
    ("plex_correct_dirs", "plex_library_tools.cli.correct_dirs", "downloads", ("--full",), "{n}"),
    ("plex_make_shows", "plex_library_tools.cli.make_shows", "episodes", ("--full",), "{shows} shows"),
    ("plex_make_seasons", "plex_library_tools.cli.make_seasons:main_one", "show", ("--full",), "1 show, {n} files"),
    ("plex_make_all_seasons", "plex_library_tools.cli.make_seasons:main_all", "tv", ("--full",), "{shows} shows"),
    ("plex_make_movie_years", "plex_library_tools.cli.make_movie_years", "movies", ("--full",), "{n}"),
    ("plex_make_movie_extras", "plex_library_tools.cli.make_movie_extras", "extras", ("--full",), "{n}"),
    ("plex_reduce_duplicates", "plex_library_tools.cli.reduce_duplicates", "tv", ("--full",), "{shows} shows"),
    ("plex-library-tools", "plex_library_tools.cli.home", "tv", (), "{shows} shows (no --full here)"),
)

try:
    import toon_format  # the TOON project's own decoder; a dev dependency on Python 3.10+
except ImportError:  # pragma: no cover
    toon_format = None


def build(base: Path, n: int) -> dict:
    """The made-up library: n items per command, all with made-up names. Returns {key: folder}."""
    shows = max(1, n // 5)

    def touch(rel: str, size: int = 0) -> None:
        path = base / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"x" * size)

    for i in range(n):
        touch(f"downloads/Qwzx.Release.{i:03d}.2019.1080p.WEB-DL.x264-GRP/q.mkv")
        touch(f"episodes/Qwzx.Show.{i % shows:02d}.S01E{i // shows + 1:02d}.1080p.WEB.mkv")
        touch(f"show/Qwzx.Show.S{i % 4 + 1:02d}E{i // 4 + 1:02d}.mkv")
        touch(f"tv/Qwzx Show {i % shows:02d} ({2000 + i % shows})/Qwzx.Show.S0{i % 3 + 1}E{i // shows + 1:02d}.mkv")
        touch(f"movies/Qwzx Movie {i:03d} ({1950 + i % 70})/movie.mkv")
        touch(f"extras/Qwzx Movie {i:03d} ({1950 + i % 70})/Qwzx Movie {i:03d}.mkv", 10_000)
        touch(f"extras/Qwzx Movie {i:03d} ({1950 + i % 70})/Extras/Official Trailer.mkv", 100)
    return {key: base / key for key in ("downloads", "episodes", "show", "tv", "movies", "extras")}


def run(module: str, folder: Path, flags: list, home: Path, empty_bin: Path) -> tuple:
    """(stdout, seconds, exit code) of one run in a clean environment."""
    name, _, function = module.partition(":")
    code = f"import sys; from {name} import {function or 'main'} as main; sys.exit(main(sys.argv[1:]))"
    argv = list(flags) if name.endswith(".home") else [str(folder), *flags]
    env = {"HOME": str(home), "PATH": str(empty_bin), "PYTHONPATH": str(ROOT), "LANG": "C.UTF-8"}
    start = time.perf_counter()
    done = subprocess.run([sys.executable, "-c", code, *argv], capture_output=True, cwd=folder, env=env)
    return done.stdout, time.perf_counter() - start, done.returncode


def measure(n: int) -> list:
    if n < 1:
        raise ValueError("--size must be at least 1")
    rows = []
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp).resolve()
        base, home, empty_bin = tmp / "lib", tmp / "home", tmp / "bin"
        home.mkdir()
        empty_bin.mkdir()
        folders = build(base, n)
        for name, module, key, flags, _ in COMMANDS:
            run(module, folders[key], ["--json", *flags], home, empty_bin)  # warm-up, untimed
            json_out, json_s, json_code = run(module, folders[key], ["--json", *flags], home, empty_bin)
            toon_out, toon_s, toon_code = run(module, folders[key], ["--axi", *flags], home, empty_bin)
            if json_code not in (0, 3) or toon_code not in (0, 3):
                raise RuntimeError(f"{name} failed: exit {json_code} / {toon_code}: {json_out[:200]!r}")
            data = json.loads(json_out)
            if "error" in data:
                raise RuntimeError(f"{name} answered with an error: {data['error']}")
            if toon_format is not None and toon_format.decode(toon_out.decode("utf-8")) != data:
                raise RuntimeError(f"{name}: the TOON result does not decode to the JSON result")
            fixed = [o.replace(str(tmp).encode(), FIXED_ROOT.encode()) for o in (json_out, toon_out)]
            rows.append({"command": name, "json": len(fixed[0]), "toon": len(fixed[1]), "seconds": round(max(json_s, toon_s), 3)})
    return rows


def report(rows: list, n: int) -> str:
    total_json, total_toon = sum(r["json"] for r in rows), sum(r["toon"] for r in rows)

    def saved(j: int, t: int) -> str:
        return f"{100 * (j - t) / j:.1f}%"

    savings = [100 * (r["json"] - r["toon"]) / r["json"] for r in rows]
    lines = [
        "# Benchmark: TOON (`--axi`) against JSON (`--json`)",
        "",
        "Generated by `uv run python benchmarks/axi_size.py -o benchmarks/RESULTS.md`. A made-up library of empty files is built in a "
        "temporary folder, and each command runs there in a clean environment (no settings, no network, no ffprobe): once untimed, then "
        "once with `--json` and once with `--axi`, both with `--full` where the command has it, so both hold every row. The JSON is parsed "
        "and the TOON is decoded with the TOON project's decoder (`toon-format`) and checked to hold the same data. Bytes are counted with "
        f"the temporary folder's path replaced by `{FIXED_ROOT}`, so they are the same on every machine; tokens are bytes / 4 (no "
        "tokenizer), summed per row. Saved is (JSON - TOON) / JSON. Time is the slower of the two timed runs, Python start-up included, "
        "and varies by machine.",
        "",
        f"Measured with plex-library-tools {__version__} on {datetime.date.today().isoformat()}, Python {platform.python_version()}, "
        f"{platform.system()} {platform.machine()}. n = {n}.",
        "",
        "Not measured: " + "; ".join(f"`{name}`, {why}" for name, why in EXCLUDED.items()) + ".",
        "",
        "| Command | Library | JSON bytes | JSON tokens | TOON bytes | TOON tokens | Saved | Time (s) |",
        "|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    sizes = {c[0]: c[4].format(n=n, shows=max(1, n // 5)) for c in COMMANDS}
    for r in rows:
        lines.append(f"| `{r['command']}` | {sizes[r['command']]} | {r['json']} | {r['json'] // 4} | {r['toon']} | {r['toon'] // 4} | "
                     f"{saved(r['json'], r['toon'])} | {r['seconds']} |")
    lines.append(f"| **total** | | {total_json} | {sum(r['json'] // 4 for r in rows)} | {total_toon} | {sum(r['toon'] // 4 for r in rows)} | "
                 f"{saved(total_json, total_toon)} | |")
    lines += ["", f"Saved per command: {min(savings):.1f}% to {max(savings):.1f}%; {saved(total_json, total_toon)} over all commands."]
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("-o", "--out", help="write the Markdown report here (default: print it)")
    parser.add_argument("--size", type=int, default=100, help="n, the items per command (default: 100)")
    args = parser.parse_args()
    if args.size < 1:
        parser.error("--size must be at least 1")
    text = report(measure(args.size), args.size)
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
    else:
        print(text, end="")


if __name__ == "__main__":
    main()
