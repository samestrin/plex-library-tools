from plex_library_tools.net.cache import MISS, Cache
from plex_library_tools.net.config import get_setting, read_env_file


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def test_cache_round_trip_and_expiry(tmp_path):
    clock = Clock()
    cache = Cache(tmp_path / "c.db", clock=clock)
    cache.set("tvdb", "search:shv", [{"id": 1}], ttl=60)
    assert cache.get("tvdb", "search:shv") == [{"id": 1}]
    clock.now += 61
    assert cache.get("tvdb", "search:shv") is MISS


def test_empty_result_is_cached_and_reused(tmp_path):
    # Acceptance criterion 5.
    calls = []

    def fetch():
        calls.append(1)
        return []

    cache = Cache(tmp_path / "c.db", clock=Clock())
    assert cache.cached("tmdb", "search:nothing", fetch, ttl=600, empty_ttl=60) == []
    assert cache.cached("tmdb", "search:nothing", fetch, ttl=600, empty_ttl=60) == []
    assert len(calls) == 1


def test_empty_result_expires_sooner(tmp_path):
    clock = Clock()
    cache = Cache(tmp_path / "c.db", clock=clock)
    cache.cached("tmdb", "a", lambda: [], ttl=600, empty_ttl=60)
    cache.cached("tmdb", "b", lambda: [1], ttl=600, empty_ttl=60)
    clock.now += 120
    assert cache.get("tmdb", "a") is MISS
    assert cache.get("tmdb", "b") == [1]


def test_disabled_cache_never_stores(tmp_path):
    cache = Cache(None)
    cache.set("x", "y", 1, ttl=60)
    assert cache.get("x", "y") is MISS


def test_clear(tmp_path):
    cache = Cache(tmp_path / "sub" / "c.db", clock=Clock())
    cache.set("x", "y", 1, ttl=60)
    cache.clear()
    assert cache.get("x", "y") is MISS


def test_read_env_file(tmp_path):
    path = tmp_path / ".env"
    path.write_text('# comment\nexport TVDB_API_KEY="abc"\nTMDB_READ_ACCESS_TOKEN=\'tok\'\nEMPTY=\nbroken line\n', encoding="utf-8")
    assert read_env_file(path) == {"TVDB_API_KEY": "abc", "TMDB_READ_ACCESS_TOKEN": "tok", "EMPTY": ""}
    assert read_env_file(tmp_path / "missing") == {}


def test_setting_order_cli_then_env_then_files(tmp_path):
    first, second = tmp_path / "a.env", tmp_path / "b.env"
    first.write_text("TVDB_API_KEY=from-first\n", encoding="utf-8")
    second.write_text("TVDB_API_KEY=from-second\nTVDB_PIN=pin-2\n", encoding="utf-8")
    files = [first, second]
    assert get_setting("TVDB_API_KEY", cli="from-cli", env={"TVDB_API_KEY": "from-env"}, files=files) == "from-cli"
    assert get_setting("TVDB_API_KEY", env={"TVDB_API_KEY": "from-env"}, files=files) == "from-env"
    assert get_setting("TVDB_API_KEY", env={}, files=files) == "from-first"
    assert get_setting("TVDB_PIN", env={}, files=files) == "pin-2"
    assert get_setting("NOPE", env={}, files=files) is None
    assert get_setting("TVDB_API_KEY", env={"TVDB_API_KEY": ""}, files=[]) is None


def test_default_env_files_include_the_old_tools_file():
    from plex_library_tools.net.config import default_env_files

    names = [str(p) for p in default_env_files()]
    assert names[0].endswith(".env") and any(".media-library-tools" in n for n in names)


def test_inline_comments_and_other_encodings_in_env_files(tmp_path):
    path = tmp_path / ".env"
    path.write_bytes('TVDB_API_KEY=abc123 # work key\nTMDB_READ_ACCESS_TOKEN="tok#1" # note\nPLAIN=a#b\n# caf\xe9\n'.encode("latin-1"))
    assert read_env_file(path) == {"TVDB_API_KEY": "abc123", "TMDB_READ_ACCESS_TOKEN": "tok#1", "PLAIN": "a#b"}


def test_cache_close_and_expired_rows_are_removed(tmp_path):
    clock = Clock()
    path = tmp_path / "c.db"
    with Cache(path, clock=clock) as cache:
        cache.set("x", "old", 1, ttl=10)
        cache.set("x", "new", 2, ttl=1000)
    clock.now += 100
    with Cache(path, clock=clock) as cache:
        rows = cache.db.execute("SELECT key FROM cache").fetchall()
    assert rows == [("new",)]
