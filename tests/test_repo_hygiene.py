"""Repository hygiene checks.

Each check takes a repo root, so it runs against the real tree and against
temporary copies (a missing file, bad content, a known-good tree).
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import unicodedata
from pathlib import Path

import pytest

from plex_library_tools.evidence.text import fold

REPO_ROOT = Path(__file__).resolve().parent.parent

LICENSE_HOLDER = "Sam Estrin"
LICENSE_YEAR = "2026"
VISION_HEADINGS = ("Purpose", "Audience", "Out of scope")
PRIVATE_PATTERNS = (
    re.compile(r"\b[\w-]+\.lan\b"),
    re.compile(r"\b192\.168\.\d+\.\d+\b"),
    re.compile(r"\b10\.\d+\.\d+\.\d+\b"),
    re.compile(r"\b172\.(?:1[6-9]|2\d|3[01])\.\d+\.\d+\b"),
    re.compile(r"/Users/samestrin\b"),
)
SKIP_DIRS = {".git", ".venv", ".atcr", "__pycache__", ".pytest_cache", ".ruff_cache", "build", "dist", ".planning"}


def check_license(root: Path) -> list[str]:
    path = Path(root) / "LICENSE"
    if not path.is_file():
        return ["LICENSE is missing"]
    text = path.read_text(encoding="utf-8")
    problems = []
    if not text.startswith("MIT License"):
        problems.append('LICENSE must start with "MIT License"')
    if LICENSE_HOLDER not in text:
        problems.append(f"LICENSE must name the holder {LICENSE_HOLDER!r}")
    if LICENSE_YEAR not in text:
        problems.append(f"LICENSE must name the year {LICENSE_YEAR}")
    return problems


def check_vision(root: Path) -> list[str]:
    path = Path(root) / "VISION.md"
    if not path.is_file():
        return ["VISION.md is missing"]
    headings = {
        line.lstrip("#").strip()
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.startswith("#")
    }
    return [f"VISION.md is missing the heading {h!r}" for h in VISION_HEADINGS if h not in headings]


def check_changelog(root: Path) -> list[str]:
    path = Path(root) / "CHANGELOG.md"
    if not path.is_file():
        return ["CHANGELOG.md is missing"]
    text = path.read_text(encoding="utf-8")
    problems = []
    if "Keep a Changelog" not in text:
        problems.append("CHANGELOG.md must say it follows Keep a Changelog")
    if "Semantic Versioning" not in text:
        problems.append("CHANGELOG.md must say it uses Semantic Versioning")
    if "## [Unreleased]" not in text:
        problems.append("CHANGELOG.md must have an [Unreleased] section")
    return problems


def check_private_info(root: Path) -> list[str]:
    """No private host names, LAN addresses or personal paths in the repo's text files."""
    problems = []
    for path in sorted(Path(root).rglob("*")):
        rel = path.relative_to(root)
        if any(part in SKIP_DIRS for part in rel.parts) or not path.is_file():
            continue
        if rel.name == "test_repo_hygiene.py":
            continue  # holds the patterns themselves
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        for pattern in PRIVATE_PATTERNS:
            for match in pattern.finditer(text):
                problems.append(f"{rel}: private value {match.group(0)!r}")
    return problems


CHECKS = (check_license, check_vision, check_changelog, check_private_info)

# Titles from the owner's own media library must never appear in the repo. The list is private: it is read
# from a file outside the repo, and the real-repo test is skipped when the file is absent (as in CI).
PRIVATE_TITLES_FILE = Path(
    os.environ.get("PLT_PRIVATE_TITLES") or Path.home() / ".config" / "plex-library-tools" / "private-titles.txt"
)
# Function words only: a title such as "Big Little Qwzx" keeps "big" and "little" as significant words.
STOPWORDS = frozenset(
    "the a an of in on at to for and or is it if as by with from into out up down off over under this that these "
    "those my your our his her its their me you we us they them be are was were not no".split()
)
TOKEN_RE = re.compile(r"[^\W_]+")
# What follows a title in a folder or release name: " (2020)", ".2020.", ".S01" / " - S01E02", " - 05".
SHAPE_RE = re.compile(
    r"\s*\((?:19|20)\d\d\)|\.(?:19|20)\d\d(?:\.|$)|[._ ]+(?:-[._ ]+)?S\d{1,2}(?:E\d{1,3})?(?![A-Za-z])|\s+-\s+\d{2,3}(?!\d)",
    re.IGNORECASE | re.MULTILINE,
)


def is_latin_word(word: str) -> bool:
    return all(c.isascii() or unicodedata.name(c, "").startswith("LATIN") for c in word)


def weight(word: str) -> int:
    """How much one word tells a title apart: a native-script word (one CJK run is one token) counts as two."""
    if not is_latin_word(word):
        return 2
    return 1 if word.isalpha() and len(word) >= 3 and word not in STOPWORDS else 0


def tokens(text: str) -> list[str]:
    return [fold(word) for word in TOKEN_RE.findall(text)]


def load_titles(lines) -> tuple[dict, dict]:
    """Split titles into ones that match anywhere (two or more significant words) and ones that match only
    in a folder or release shape ("Title (2020)", "Title.2020", "Title.S01", "Title - 05")."""
    anywhere, shaped = {}, {}
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        words = tuple(tokens(line))
        if not any((w.isalpha() and len(w) >= 3) or not is_latin_word(w) for w in words):
            continue  # a title of only numbers or short words ("1917", "Us") cannot be told apart from other text
        (anywhere if sum(map(weight, words)) >= 2 else shaped).setdefault(words[0], set()).add(words)
    return anywhere, shaped


def native_titles(lines) -> set[str]:
    """Titles that are one native-script word: CJK text has no spaces, so these are found as a substring."""
    found = set()
    for line in lines:
        line = line.strip()
        words = tokens(line) if line and not line.startswith("#") else []
        if len(words) == 1 and not is_latin_word(words[0]):
            found.add(words[0])
    return found


def find_titles(text: str, anywhere: dict, shaped: dict) -> set[str]:
    found = set()
    matches = list(TOKEN_RE.finditer(text))
    spans = [(fold(m.group()), m.end()) for m in matches]
    words = [w for w, _ in spans]

    def starts_a_name(i: int) -> bool:
        """A shaped title must start the name: after the line start, a slash, a quote, a bracket, "->" and the
        like, never right after another word: "Qwzx Zorvex (2019)" is not the one-word title "Zorvex"."""
        gap = text[matches[i - 1].end():matches[i].start()] if i else "\n"
        return bool(re.search(r"[^ ._]|\.\s", gap))  # ". " ends a sentence; a lone "." joins a release name
    for i, word in enumerate(words):
        for table, needs_shape in ((anywhere, False), (shaped, True)):
            for title in table.get(word, ()):
                end = i + len(title)
                if tuple(words[i:end]) != title:
                    continue
                if needs_shape and not (starts_a_name(i) and SHAPE_RE.match(text, spans[end - 1][1])):
                    continue
                found.add(" ".join(title))
    return found


def tracked_files(root: Path) -> list[Path]:
    """The files git tracks (what a push publishes), or every file when the folder is not the top of a git repo
    (a temporary test folder, even one that happens to sit inside another repo)."""
    def git(*args):
        return subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, check=True).stdout

    try:
        if Path(git("rev-parse", "--show-toplevel").strip()).resolve() == Path(root).resolve():
            return [Path(root) / name for name in git("ls-files", "-z").split("\0") if name]
    except (OSError, subprocess.CalledProcessError):
        pass
    return [p for p in sorted(Path(root).rglob("*")) if p.is_file()]


def check_private_titles(root: Path, titles) -> list[str]:
    """No title from the private list in any tracked text file."""
    titles = list(titles)
    anywhere, shaped = load_titles(titles)
    native = native_titles(titles)
    problems = []
    for path in tracked_files(root):
        rel = path.relative_to(root)
        if any(part in SKIP_DIRS for part in rel.parts) or rel.name == "uv.lock" or not path.is_file():
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        folded = fold(text)
        hits = find_titles(text, anywhere, shaped) | {t for t in native if t in folded}
        problems += [f"{rel}: private title {t!r}" for t in sorted(hits)]
    return problems


def copy_repo(destination: Path) -> Path:
    shutil.copytree(REPO_ROOT, destination, ignore=shutil.ignore_patterns(*SKIP_DIRS, ".env", "*.pyc"))
    return destination


@pytest.mark.parametrize("check", CHECKS, ids=lambda c: c.__name__)
def test_real_repo_passes(check):
    assert check(REPO_ROOT) == []


@pytest.mark.parametrize("check", CHECKS, ids=lambda c: c.__name__)
def test_known_good_copy_passes(check, tmp_path):
    assert check(copy_repo(tmp_path / "repo")) == []


@pytest.mark.parametrize(
    "name,check",
    [("LICENSE", check_license), ("VISION.md", check_vision), ("CHANGELOG.md", check_changelog)],
)
def test_missing_file_fails(name, check, tmp_path):
    root = copy_repo(tmp_path / "repo")
    (root / name).unlink()
    assert check(root) == [f"{name} is missing"]


def test_wrong_license_fails(tmp_path):
    root = copy_repo(tmp_path / "repo")
    (root / "LICENSE").write_text("Apache License\nCopyright 2019 Someone Else\n", encoding="utf-8")
    assert len(check_license(root)) == 3


def test_vision_without_headings_fails(tmp_path):
    root = copy_repo(tmp_path / "repo")
    (root / "VISION.md").write_text("# Vision\n\nSome text.\n", encoding="utf-8")
    assert len(check_vision(root)) == 3


def test_changelog_without_unreleased_fails(tmp_path):
    root = copy_repo(tmp_path / "repo")
    (root / "CHANGELOG.md").write_text("# Changelog\n\nKeep a Changelog. Semantic Versioning.\n", encoding="utf-8")
    assert check_changelog(root) == ["CHANGELOG.md must have an [Unreleased] section"]


def test_private_host_is_found(tmp_path):
    root = copy_repo(tmp_path / "repo")
    host = "media" + "server.lan"
    (root / "docs.md").write_text(f"Run it on {host} or 192.168.1.20.\n", encoding="utf-8")
    problems = check_private_info(root)
    assert len(problems) == 2
    assert all(p.startswith("docs.md:") for p in problems)


def test_every_private_address_range_is_found(tmp_path):
    root = copy_repo(tmp_path / "repo")
    (root / "notes.md").write_text("10.0.0.5 172.16.1.20 172.31.255.1 192.168.0.9\n", encoding="utf-8")
    assert len(check_private_info(root)) == 4
    (root / "notes.md").write_text("172.15.0.1 172.32.0.1 version 1.2.3.4\n", encoding="utf-8")
    assert check_private_info(root) == []


@pytest.mark.skipif(not PRIVATE_TITLES_FILE.is_file(), reason="the private title list is not on this machine")
def test_real_repo_has_no_private_titles():
    titles = PRIVATE_TITLES_FILE.read_text(encoding="utf-8").splitlines()
    assert check_private_titles(REPO_ROOT, titles) == []


PLANTED = ["Qwzx Planted Drama", "Zorvex", "The Zorvex", "# a comment line"]


def test_planted_title_is_found(tmp_path):
    (tmp_path / "notes.md").write_text("A folder named Qwzx.Planted.Drama.S01.1080p sits here.\n", encoding="utf-8")
    assert check_private_titles(tmp_path, PLANTED) == ["notes.md: private title 'qwzx planted drama'"]


def test_one_word_title_needs_a_folder_shape(tmp_path):
    (tmp_path / "a.md").write_text("Zorvex is just a word here, and so is zorvex.\n", encoding="utf-8")
    assert check_private_titles(tmp_path, PLANTED) == []
    for shaped in ("Zorvex (2019)", "Zorvex.2019.1080p", "Zorvex.S02E03", "[Group] Zorvex - 05"):
        (tmp_path / "a.md").write_text(f"{shaped}\n", encoding="utf-8")
        assert check_private_titles(tmp_path, PLANTED) == ["a.md: private title 'zorvex'"], shaped


def test_title_with_one_significant_word_needs_a_folder_shape(tmp_path):
    (tmp_path / "a.md").write_text("Read the zorvex notes first.\n", encoding="utf-8")
    assert check_private_titles(tmp_path, PLANTED) == []
    (tmp_path / "a.md").write_text("The.Zorvex.S01E01.mkv\n", encoding="utf-8")
    assert check_private_titles(tmp_path, PLANTED) == ["a.md: private title 'the zorvex'"]


def test_accents_and_case_are_folded(tmp_path):
    (tmp_path / "a.md").write_text("QWZX PLANTÉD drama\n", encoding="utf-8")
    assert check_private_titles(tmp_path, PLANTED) == ["a.md: private title 'qwzx planted drama'"]


needs_git = pytest.mark.skipif(shutil.which("git") is None, reason="git is not installed")


@needs_git
def test_only_tracked_files_count_at_the_top_of_a_repo(tmp_path):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    (tmp_path / "local.md").write_text("Qwzx Planted Drama\n", encoding="utf-8")
    assert check_private_titles(tmp_path, PLANTED) == []  # untracked: a push would not publish it
    subprocess.run(["git", "add", "local.md"], cwd=tmp_path, check=True)
    assert check_private_titles(tmp_path, PLANTED) == ["local.md: private title 'qwzx planted drama'"]


@needs_git
def test_a_folder_inside_another_repo_is_scanned_whole(tmp_path):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    (tmp_path / "inner").mkdir()
    (tmp_path / "inner" / "a.md").write_text("Qwzx Planted Drama\n", encoding="utf-8")
    assert check_private_titles(tmp_path / "inner", PLANTED) == ["a.md: private title 'qwzx planted drama'"]


def test_a_one_word_title_inside_a_longer_name_is_not_found(tmp_path):
    (tmp_path / "a.md").write_text("Qwzx Zorvex (2019) and Some.Zorvex.S01E02 are other shows.\n", encoding="utf-8")
    assert check_private_titles(tmp_path, PLANTED) == []
    for start in ("-> Zorvex (2019)", "Season 1/Zorvex - S01E01", '"Zorvex (2019)"', "## Zorvex.2019.1080p"):
        (tmp_path / "a.md").write_text(f"{start}\n", encoding="utf-8")
        assert check_private_titles(tmp_path, PLANTED) == ["a.md: private title 'zorvex'"], start


def test_a_native_script_title_matches_anywhere(tmp_path):
    (tmp_path / "a.md").write_text("A folder named 霧峰 sits here.\n", encoding="utf-8")
    assert check_private_titles(tmp_path, ["霧峰"]) == ["a.md: private title '霧峰'"]


def test_ordinary_title_words_count(tmp_path):
    (tmp_path / "a.md").write_text("I read big little qwzx last week.\n", encoding="utf-8")
    assert check_private_titles(tmp_path, ["Big Little Qwzx"]) == ["a.md: private title 'big little qwzx'"]


def test_a_year_shape_at_a_line_end_counts(tmp_path):
    (tmp_path / "a.md").write_text("Zorvex.2019\nmore text\n", encoding="utf-8")
    assert check_private_titles(tmp_path, PLANTED) == ["a.md: private title 'zorvex'"]


def test_lock_files_skipped_folders_and_binary_files_are_not_read(tmp_path):
    for rel in ("uv.lock", ".planning/notes.md", ".venv/x.py"):
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text("Qwzx Planted Drama\n", encoding="utf-8")
    (tmp_path / "frame.bin").write_bytes(b"\xff\xfe\x00Qwzx Planted Drama")
    assert check_private_titles(tmp_path, PLANTED) == []
    (tmp_path / "docs.md").write_text("Qwzx Planted Drama\n", encoding="utf-8")
    assert check_private_titles(tmp_path, PLANTED) == ["docs.md: private title 'qwzx planted drama'"]


def test_a_native_script_title_is_found_inside_longer_text(tmp_path):
    (tmp_path / "a.md").write_text("霧峰山の話と霧峰2020\n", encoding="utf-8")
    assert check_private_titles(tmp_path, ["霧峰"]) == ["a.md: private title '霧峰'"]


def test_a_one_word_title_after_a_full_stop_is_found(tmp_path):
    (tmp_path / "a.md").write_text("Read the notes. Zorvex (2019) is a show.\n", encoding="utf-8")
    assert check_private_titles(tmp_path, PLANTED) == ["a.md: private title 'zorvex'"]
    (tmp_path / "a.md").write_text("Some.Zorvex.S01E02.mkv\n", encoding="utf-8")
    assert check_private_titles(tmp_path, PLANTED) == []
