import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_single_file_tool_runs_from_anywhere(tmp_path):
    # Acceptance criterion 6: built from the same package, run in isolated mode
    # (no site-packages, no current directory on the path).
    subprocess.run([sys.executable, str(ROOT / "scripts" / "build_zipapp.py"), "--out", str(tmp_path)], check=True)
    pyz = tmp_path / "plex_correct_tv_dirs.pyz"
    assert pyz.exists()
    # Keep the real environment: some Pythons need LD_LIBRARY_PATH to find themselves.
    env = dict(os.environ, TVDB_API_KEY="SECRET-IN-ENV-789", HOME=str(tmp_path))
    done = subprocess.run([sys.executable, "-I", str(pyz), "--help"], capture_output=True, text=True, cwd=tmp_path, env=env)
    assert done.returncode == 0, done.stderr
    assert "--recheck-years" in done.stdout and "SECRET" not in done.stdout



def test_the_anime_tool_is_built_too(tmp_path):
    subprocess.run([sys.executable, str(ROOT / "scripts" / "build_zipapp.py"), "--out", str(tmp_path)], check=True)
    pyz = tmp_path / "plex_correct_anime_dirs.pyz"
    env = dict(os.environ, HOME=str(tmp_path))
    done = subprocess.run([sys.executable, "-I", str(pyz), "--help"], capture_output=True, text=True, cwd=tmp_path, env=env)
    assert done.returncode == 0, done.stderr
    assert "--import-overrides" in done.stdout


def test_plex_correct_dirs_is_built_too(tmp_path):
    subprocess.run([sys.executable, str(ROOT / "scripts" / "build_zipapp.py"), "--out", str(tmp_path)], check=True)
    env = dict(os.environ, HOME=str(tmp_path))
    done = subprocess.run([sys.executable, "-I", str(tmp_path / "plex_correct_dirs.pyz"), "--help"], capture_output=True, text=True, cwd=tmp_path, env=env)
    assert done.returncode == 0, done.stderr
    assert "--execute" in done.stdout and "--tvdb-key" not in done.stdout


def test_the_season_tools_are_built_with_their_own_entry_points(tmp_path):
    subprocess.run([sys.executable, str(ROOT / "scripts" / "build_zipapp.py"), "--out", str(tmp_path)], check=True)
    env = dict(os.environ, HOME=str(tmp_path))
    for name in ("plex_make_seasons", "plex_make_all_seasons"):
        done = subprocess.run([sys.executable, "-I", str(tmp_path / f"{name}.pyz"), "--help"], capture_output=True, text=True, cwd=tmp_path, env=env)
        assert done.returncode == 0 and done.stdout.startswith(f"usage: {name} "), done.stderr


def test_plex_make_shows_is_built_too(tmp_path):
    subprocess.run([sys.executable, str(ROOT / "scripts" / "build_zipapp.py"), "--out", str(tmp_path)], check=True)
    env = dict(os.environ, HOME=str(tmp_path))
    done = subprocess.run([sys.executable, "-I", str(tmp_path / "plex_make_shows.pyz"), "--help"], capture_output=True, text=True, cwd=tmp_path, env=env)
    assert done.returncode == 0 and done.stdout.startswith("usage: plex_make_shows "), done.stderr


def test_plex_make_movie_years_is_built_too(tmp_path):
    subprocess.run([sys.executable, str(ROOT / "scripts" / "build_zipapp.py"), "--out", str(tmp_path)], check=True)
    env = dict(os.environ, HOME=str(tmp_path))
    done = subprocess.run([sys.executable, "-I", str(tmp_path / "plex_make_movie_years.pyz"), "--help"], capture_output=True, text=True, cwd=tmp_path, env=env)
    assert done.returncode == 0 and done.stdout.startswith("usage: plex_make_movie_years "), done.stderr


def test_plex_reduce_duplicates_is_built_too(tmp_path):
    subprocess.run([sys.executable, str(ROOT / "scripts" / "build_zipapp.py"), "--out", str(tmp_path)], check=True)
    env = dict(os.environ, HOME=str(tmp_path))
    done = subprocess.run([sys.executable, "-I", str(tmp_path / "plex_reduce_duplicates.pyz"), "--help"], capture_output=True, text=True, cwd=tmp_path, env=env)
    assert done.returncode == 0 and "--rank-by" in done.stdout, done.stderr


def test_plex_make_movie_extras_is_built_too(tmp_path):
    subprocess.run([sys.executable, str(ROOT / "scripts" / "build_zipapp.py"), "--out", str(tmp_path)], check=True)
    env = dict(os.environ, HOME=str(tmp_path))
    done = subprocess.run([sys.executable, "-I", str(tmp_path / "plex_make_movie_extras.pyz"), "--help"], capture_output=True, text=True, cwd=tmp_path, env=env)
    assert done.returncode == 0 and done.stdout.startswith("usage: plex_make_movie_extras "), done.stderr


def test_the_version_fast_path_prints_the_bare_version_without_loading_the_tool(tmp_path):
    from plex_library_tools import __version__

    subprocess.run([sys.executable, str(ROOT / "scripts" / "build_zipapp.py"), "--out", str(tmp_path)], check=True)
    env = dict(os.environ, HOME=str(tmp_path))
    probe = ("import runpy, sys; sys.argv = [sys.argv[1], '--version']; "
             "sys.path.insert(0, sys.argv[0]); "
             "\ntry:\n    runpy.run_path(sys.argv[0], run_name='__main__')\nexcept SystemExit:\n    pass\n"
             "print(sorted(m for m in sys.modules if m.startswith('plex_library_tools')))")
    for flag in ("-v", "-V", "--version"):
        done = subprocess.run([sys.executable, "-I", str(tmp_path / "plex_reduce_duplicates.pyz"), flag], capture_output=True, text=True, env=env)
        assert (done.returncode, done.stdout) == (0, f"{__version__}\n"), done.stderr
    done = subprocess.run([sys.executable, "-I", "-c", probe, str(tmp_path / "plex_reduce_duplicates.pyz")], capture_output=True, text=True, env=env)
    assert done.stdout.splitlines()[-1] == "['plex_library_tools']", done.stdout + done.stderr  # nothing but the leaf module


def test_the_home_command_is_built_too(tmp_path):
    subprocess.run([sys.executable, str(ROOT / "scripts" / "build_zipapp.py"), "--out", str(tmp_path)], check=True)
    env = dict(os.environ, HOME=str(tmp_path), PLT_OUTPUT="axi")
    done = subprocess.run([sys.executable, "-I", str(tmp_path / "plex-library-tools.pyz")], capture_output=True, text=True, cwd=tmp_path, env=env)
    assert done.returncode == 0 and done.stdout.startswith("bin: ") and "looks_like:" in done.stdout, done.stderr
