import os
import threading

import pytest

from plex_library_tools.evidence.media import MediaFile, Prober
from plex_library_tools.net.cache import MISS, Cache

INFO = MediaFile(height=720, duration=10.0, codec="h264", hdr=False, audio=("en", None, "ja"), subtitles=("en",), size=1)


@pytest.fixture
def video(tmp_path):
    path = tmp_path / "a.mkv"
    path.write_bytes(b"x")
    return path


def counting(result=INFO):
    calls = []

    def probe(path):
        calls.append(path)
        return result

    probe.calls = calls
    return probe


def test_a_second_run_reads_the_probe_from_the_cache(tmp_path, video):
    probe = counting()
    with Cache(tmp_path / "c.db") as cache:
        assert Prober(probe, cache)(video) == INFO
    with Cache(tmp_path / "c.db") as cache:
        assert Prober(probe, cache)(video) == INFO  # the tuples come back as tuples
    assert probe.calls == [video]


def test_a_changed_file_is_probed_again(tmp_path, video):
    probe = counting()
    with Cache(tmp_path / "c.db") as cache:
        Prober(probe, cache)(video)
        stat = os.stat(video)
        os.utime(video, ns=(stat.st_atime_ns, stat.st_mtime_ns + 5_000_000_000))
        Prober(probe, cache)(video)
        video.write_bytes(b"longer")
        Prober(probe, cache)(video)
    assert len(probe.calls) == 3


def test_a_failed_probe_is_not_cached(tmp_path, video):
    probe = counting(result=None)
    with Cache(tmp_path / "c.db") as cache:
        assert Prober(probe, cache)(video) is None
        assert Prober(probe, cache)(video) is None
    assert len(probe.calls) == 2


def test_without_a_cache_every_run_probes(video):
    probe = counting()
    Prober(probe, Cache(None))(video)
    Prober(probe)(video)
    assert len(probe.calls) == 2


def test_one_run_probes_a_file_once(video):
    probe = counting()
    prober = Prober(probe)
    prober.prefetch([video, video])
    prober(video)
    assert probe.calls == [video]


def test_a_probe_that_fails_counts_as_unreadable(video):
    def probe(path):
        raise OSError("gone")

    assert Prober(probe)(video) is None


def test_workers_probe_in_parallel_and_give_the_same_results(tmp_path):
    paths = []
    for i in range(4):
        paths.append(tmp_path / f"{i}.mkv")
        paths[-1].write_bytes(b"x")
    barrier = threading.Barrier(4, timeout=5)

    def parallel(path):
        barrier.wait()  # passes only when all four files are probed at the same time
        return MediaFile(height=100 + int(path.stem), duration=1.0, codec="h264", hdr=False, audio=(), subtitles=(), size=1)

    def serial(path):
        return MediaFile(height=100 + int(path.stem), duration=1.0, codec="h264", hdr=False, audio=(), subtitles=(), size=1)

    with Cache(tmp_path / "c.db") as cache:  # the cache is only touched on the calling thread (sqlite needs that)
        four = Prober(parallel, cache, workers=4)
        four.prefetch(paths)
    one = Prober(serial, workers=1)
    assert [four(p) for p in paths] == [one(p) for p in paths]


def test_workers_must_be_at_least_one():
    with pytest.raises(ValueError):
        Prober(counting(), workers=0)


def test_a_cached_row_this_version_cannot_read_is_probed_again(tmp_path, video):
    probe = counting()
    with Cache(tmp_path / "c.db") as cache:
        Prober(probe, cache)(video)
        key = Prober._key(video)
        cache.set("probe", key, {"height": 720}, 60)
        assert Prober(probe, cache)(video) == INFO
    assert len(probe.calls) == 2


def test_a_missing_file_is_probed_and_not_cached(tmp_path):
    probe = counting(result=None)
    with Cache(tmp_path / "c.db") as cache:
        assert Prober(probe, cache)(tmp_path / "gone.mkv") is None
    assert len(probe.calls) == 1


def test_a_file_that_changes_while_it_is_read_is_not_cached(tmp_path, video):
    def probe(path):
        path.write_bytes(b"rewritten while ffprobe ran")
        return INFO

    with Cache(tmp_path / "c.db") as cache:
        assert Prober(probe, cache)(video) == INFO
        assert cache.get("probe", Prober._key(video)) is MISS
