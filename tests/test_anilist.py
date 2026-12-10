import pytest

from plex_library_tools.net.cache import Cache
from plex_library_tools.net.http import Http, HttpError
from plex_library_tools.models import Candidate
from plex_library_tools.sources.anilist import DELAY, AniList
from tests.fakes import FakeTransport, Reply


def media(id, romaji, english=None, native=None, year=2023, fmt="TV", episodes=12, country="JP", synonyms=()):
    return {"id": id, "title": {"romaji": romaji, "english": english, "native": native}, "synonyms": list(synonyms),
            "startDate": {"year": year}, "format": fmt, "episodes": episodes, "countryOfOrigin": country}


PAGE = {"data": {"Page": {"media": [
    media(80001, "Hakuchou no Lirien", "Lirien: Beyond the Long Road’s End", "白鳥のリリエン", 2023, episodes=28, synonyms=["Lirien at the Lakeside"]),
    media(80002, "Hakuchou no Lirien 2nd Season", None, "白鳥のリリエン 第2期", 2026, episodes=10),
    media(9, "Hakuchou no Lirien Movie", "Lirien: The Movie", None, 2025, fmt="MOVIE"),
    media(10, "Lirien Music Video", None, None, 2024, fmt="MUSIC"),
    media(11, "Donghua Show", None, "某某", None, fmt="ONA", country="CN"),
]}}}


class Clock:
    def __init__(self):
        self.now = 1000.0
        self.sleeps = []

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.now += seconds


def make(*replies, cache=None):
    t = FakeTransport()
    t.add("POST", "/", *replies)
    clock = Clock()
    http = Http(transport=t, sleep=clock.sleep)
    return AniList(http, cache=cache, clock=clock, sleep=clock.sleep), t, clock


def test_search_maps_every_show_and_drops_movies_and_music():
    source, t, _ = make(Reply(200, PAGE))
    found = source.search("Hakuchou no Lirien")
    assert [(c.id, c.name, c.year) for c in found] == [
        ("80001", "Lirien: Beyond the Long Road’s End", 2023),
        ("80002", "Hakuchou no Lirien 2nd Season", 2026),  # no English title: the romaji one
        ("11", "Donghua Show", None),
    ]
    first = found[0]
    assert first.source == "anilist" and first.key == "anilist:80001" and first.detailed
    assert set(first.aliases) == {"Hakuchou no Lirien", "白鳥のリリエン", "Lirien at the Lakeside"}
    assert first.original_language == "ja" and first.episodes == 28
    assert found[2].original_language == "zh"
    body = t.calls[0].json()
    assert body["variables"] == {"search": "Hakuchou no Lirien"} and "countryOfOrigin" in body["query"]
    assert t.calls[0].url == "https://graphql.anilist.co/"


def test_details_add_nothing_and_refuse_other_sources():
    source, _, _ = make(Reply(200, PAGE))
    show = source.search("Lirien")[0]
    assert source.details(show) is show
    with pytest.raises(ValueError):
        source.details(Candidate("tmdb", "1", "X", 2000))


def test_requests_are_paced_and_cache_hits_never_wait(tmp_path):
    source, t, clock = make(Reply(200, PAGE), cache=Cache(tmp_path / "c.db"))
    source.search("Lirien")
    clock.now += 0.5
    source.search("Ginkaze")
    assert clock.sleeps == [pytest.approx(DELAY - 0.5)] and DELAY >= 2.1
    source.search("Lirien")  # cached: no request, no wait
    assert len(t.calls) == 2 and len(clock.sleeps) == 1


def test_a_429_waits_as_told_then_succeeds():
    source, t, clock = make(Reply(429, {}, headers={"Retry-After": "7"}), Reply(200, PAGE))
    assert len(source.search("Lirien")) == 3
    assert clock.sleeps == [7.0] and len(t.calls) == 2


def test_graphql_errors_are_an_error_and_are_not_cached(tmp_path):
    bad = Reply(200, {"data": None, "errors": [{"message": "Too Many Requests.", "status": 429}]})
    source, t, _ = make(bad, Reply(200, PAGE), cache=Cache(tmp_path / "c.db"))
    with pytest.raises(HttpError, match="Too Many Requests"):
        source.search("Lirien")
    assert len(source.search("Lirien")) == 3 and len(t.calls) == 2
