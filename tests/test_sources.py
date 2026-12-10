import logging

import pytest

from plex_library_tools.net.cache import Cache
from plex_library_tools.net.http import Http, HttpError
from plex_library_tools.sources.tmdb import TMDB
from plex_library_tools.sources.tvdb import TVDB, parse_year
from tests.fakes import FakeTransport, Reply

KEY = "tvdb-key-SECRET-0001"
PIN = "pin-SECRET-0002"
JWT = "jwt-token-SECRET-0003"
TMDB_TOKEN = "tmdb-token-SECRET-0004"

TVDB_SEARCH = {
    "status": "success",
    "data": [
        {"objectID": "series-90001", "tvdb_id": "90001", "name": "Starhold Keldar (2003)", "year": "2004",
         "aliases": ["SHV"], "translations": {"eng": "Starhold Keldar (2003)"}, "primary_language": "eng",
         "overviews": {"eng": "The last colony ships flee the Drovers."}},
        {"objectID": "series-90002", "tvdb_id": "90002", "name": "Starhold Keldar", "year": "1978",
         "primary_language": "eng", "overview": "Commander Halvard leads a fleet."},
        {"objectID": "series-999", "tvdb_id": "999", "name": "Keldar Fan Film", "year": ""},
    ],
}
TVDB_EXTENDED = {
    "data": {
        "id": 90001, "name": "Starhold Keldar (2003)", "year": "2004", "originalLanguage": "eng",
        "aliases": [{"language": "eng", "name": "SHV 2004"}],
        "remoteIds": [{"id": "9001", "type": 12, "sourceName": "TheMovieDB.com"}, {"id": "tt9900001", "type": 2, "sourceName": "IMDB"}],
    }
}
TVDB_EPISODES_0 = {
    "data": {"episodes": [
        {"seasonNumber": 0, "number": 1, "name": "Miniseries"},
        {"seasonNumber": 1, "number": 1, "name": "41"},
        {"seasonNumber": 1, "number": 2, "name": "Drift"},
    ]},
    "links": {"next": "https://api4.thetvdb.com/v4/series/90001/episodes/default?page=1"},
}
TVDB_EPISODES_1 = {
    "data": {"episodes": [{"seasonNumber": 4, "number": 1, "name": "He Who Keeps the Light"}]},
    "links": {"next": None},
}
TMDB_SEARCH = {
    "results": [
        {"id": 9001, "name": "Starhold Keldar", "original_name": "Starhold Keldar", "first_air_date": "2004-10-14",
         "original_language": "en", "overview": "The last colony ships flee the Drovers."},
        {"id": 9002, "name": "Starhold Keldar", "original_name": "Starhold Keldar", "first_air_date": "1978-09-12",
         "original_language": "en"},
        {"id": 7, "name": "Tōkaren", "original_name": "東花蓮", "first_air_date": "", "original_language": "ja"},
    ]
}
TMDB_DETAILS = {
    "id": 9001, "name": "Starhold Keldar", "original_name": "Starhold Keldar", "first_air_date": "2004-10-14",
    "original_language": "en",
    "seasons": [{"season_number": 0, "episode_count": 20}, {"season_number": 1, "episode_count": 13}, {"season_number": 4, "episode_count": 20}],
    "alternative_titles": {"results": [{"title": "SHV", "iso_3166_1": "US"}]},
    "external_ids": {"tvdb_id": 90001, "imdb_id": "tt9900001"},
}


def tvdb_transport():
    t = FakeTransport()
    t.add("POST", "/v4/login", Reply(200, {"data": {"token": JWT}}))
    t.add("GET", "/v4/search", Reply(200, TVDB_SEARCH))
    t.add("GET", "/v4/series/90001/extended", Reply(200, TVDB_EXTENDED))
    t.add("GET", "/v4/series/90001/episodes/default", Reply(200, TVDB_EPISODES_0), Reply(200, TVDB_EPISODES_1))
    return t


def tmdb_transport():
    t = FakeTransport()
    t.add("GET", "/3/search/tv", Reply(200, TMDB_SEARCH))
    t.add("GET", "/3/tv/9001", Reply(200, TMDB_DETAILS))
    return t


def tvdb(t, cache=None):
    return TVDB(Http(transport=t, sleep=lambda s: None), api_key=KEY, pin=PIN, cache=cache)


def tmdb(t, cache=None):
    return TMDB(Http(transport=t, sleep=lambda s: None), token=TMDB_TOKEN, cache=cache)


@pytest.mark.parametrize("raw,year", [("2004", 2004), (2004, 2004), ("2004-10-14", 2004), ("", None), (None, None), ("n/a", None), ("0", None),
                                      ("2004abc", None), ("20040", None), ("\u00b2004", None), (True, None)])
def test_parse_year(raw, year):
    # Acceptance criterion 2.
    assert parse_year(raw) == year


def test_tvdb_search_returns_every_result():
    # Acceptance criteria 1 and 2.
    t = tvdb_transport()
    found = tvdb(t).search("Starhold Keldar")
    assert [(c.id, c.name, c.year) for c in found] == [
        ("90001", "Starhold Keldar", 2004),
        ("90002", "Starhold Keldar", 1978),
        ("999", "Keldar Fan Film", None),
    ]
    first = found[0]
    assert first.source == "tvdb" and first.key == "tvdb:90001"
    assert "Starhold Keldar (2003)" in first.aliases and "SHV" in first.aliases
    assert first.original_language == "eng"
    assert first.overview.startswith("The last colony")
    login, search = t.calls[0], t.calls[1]
    assert login.json() == {"apikey": KEY, "pin": PIN}
    assert search.query == {"query": "Starhold Keldar", "type": "series"}
    assert search.headers["Authorization"] == f"Bearer {JWT}"


def test_tvdb_details_add_seasons_titles_and_ids():
    t = tvdb_transport()
    client = tvdb(t)
    show = client.details(client.search("Starhold Keldar")[0])
    assert show.detailed
    assert show.season_counts == {0: 1, 1: 2, 4: 1}
    assert show.episode_titles[(1, 2)] == "Drift"
    assert show.external_ids == {"tmdb": "9001", "imdb": "tt9900001"}
    assert "SHV 2004" in show.aliases
    assert [c.query.get("page") for c in t.calls if c.path.endswith("/episodes/default")] == ["0", "1"]


def test_tvdb_logs_in_again_once_when_the_token_expires():
    t = tvdb_transport()
    t.routes[("GET", "/v4/search")] = [Reply(401, {"message": "expired"}), Reply(200, TVDB_SEARCH)]
    assert len(tvdb(t).search("Starhold Keldar")) == 3
    assert t.paths().count("/v4/login") == 2


def test_tvdb_without_a_pin_sends_only_the_key():
    t = tvdb_transport()
    TVDB(Http(transport=t, sleep=lambda s: None), api_key=KEY).search("x")
    assert t.calls[0].json() == {"apikey": KEY}


def test_tmdb_search_returns_every_result_with_bearer_auth():
    # Acceptance criteria 1 and 2.
    t = tmdb_transport()
    found = tmdb(t).search("Starhold Keldar")
    assert [(c.id, c.year) for c in found] == [("9001", 2004), ("9002", 1978), ("7", None)]
    assert found[2].aliases == ("東花蓮",)
    call = t.calls[0]
    assert call.headers["Authorization"] == f"Bearer {TMDB_TOKEN}"
    assert TMDB_TOKEN not in call.url and "api_key" not in call.query
    assert call.query["include_adult"] == "false"


def test_tmdb_details_add_seasons_titles_and_ids():
    t = tmdb_transport()
    client = tmdb(t)
    show = client.details(client.search("Starhold Keldar")[0])
    assert show.season_counts == {0: 20, 1: 13, 4: 20}
    assert "SHV" in show.aliases
    assert show.external_ids == {"tvdb": "90001", "imdb": "tt9900001"}
    assert t.calls[-1].query == {"append_to_response": "alternative_titles,external_ids"}


def test_no_key_pin_or_token_in_errors_or_logs(caplog):
    # Acceptance criterion 3: the server echoes every secret back in its error.
    caplog.set_level(logging.DEBUG, logger="plex_library_tools")
    t = tvdb_transport()
    t.routes[("GET", "/v4/search")] = [Reply(500, {"message": f"{KEY} {PIN} {JWT}"})]
    with pytest.raises(HttpError) as err:
        tvdb(t).search("x")
    t2 = tmdb_transport()
    t2.routes[("GET", "/3/search/tv")] = [Reply(500, {"status_message": f"token {TMDB_TOKEN}"})]
    with pytest.raises(HttpError) as err2:
        tmdb(t2).search("x")
    text = str(err.value) + str(err2.value) + caplog.text
    for secret in (KEY, PIN, JWT, TMDB_TOKEN):
        assert secret not in text


def test_searches_and_details_are_cached(tmp_path):
    # Acceptance criterion 5: an empty search is served from the cache too.
    cache = Cache(tmp_path / "c.db")
    t = tmdb_transport()
    t.add("GET", "/3/search/tv")  # keeps the route
    client = tmdb(t, cache)
    first = client.search("Starhold Keldar")
    assert client.search("starhold keldar") == first
    client.details(first[0])
    client.details(first[0])
    assert t.paths().count("/3/search/tv") == 1 and t.paths().count("/3/tv/9001") == 1

    t.routes[("GET", "/3/search/tv")] = [Reply(200, {"results": []})]
    assert client.search("Nothing Here") == []
    assert client.search("Nothing Here") == []
    assert t.paths().count("/3/search/tv") == 2


def test_tvdb_cache_skips_login(tmp_path):
    cache = Cache(tmp_path / "c.db")
    tvdb(tvdb_transport(), cache).search("Starhold Keldar")
    t = tvdb_transport()
    assert len(tvdb(t, cache).search("Starhold Keldar")) == 3
    assert t.calls == []


def test_tvdb_login_without_a_token_is_an_error():
    t = tvdb_transport()
    t.routes[("POST", "/v4/login")] = [Reply(200, {"data": {}})]
    with pytest.raises(HttpError, match="no token"):
        tvdb(t).search("x")


def test_tvdb_skips_episodes_without_numbers_and_unknown_ids():
    t = tvdb_transport()
    t.routes[("GET", "/v4/series/90001/episodes/default")] = [Reply(200, {"data": {"episodes": [
        {"seasonNumber": 1, "number": None, "name": "?"}, {"seasonNumber": 1, "number": 3, "name": ""}]}, "links": {}})]
    extended = {"data": dict(TVDB_EXTENDED["data"], remoteIds=[{"id": "x", "sourceName": "Wikidata"}])}
    t.routes[("GET", "/v4/series/90001/extended")] = [Reply(200, extended)]
    client = tvdb(t)
    show = client.details(client.search("x")[0])
    assert show.season_counts == {1: 1} and show.episode_titles == {} and show.external_ids == {}


def test_tmdb_details_without_external_ids():
    t = tmdb_transport()
    t.routes[("GET", "/3/tv/9001")] = [Reply(200, dict(TMDB_DETAILS, external_ids={}, seasons=[{"episode_count": 3}]))]
    client = tmdb(t)
    show = client.details(client.search("x")[0])
    assert show.external_ids == {} and show.season_counts == {}


def test_tvdb_login_reply_with_null_data_is_a_clean_error():
    t = tvdb_transport()
    t.routes[("POST", "/v4/login")] = [Reply(200, {"data": None})]
    with pytest.raises(HttpError, match="no token"):
        tvdb(t).search("x")


def test_details_refuse_a_candidate_from_the_other_database():
    tv, tm = tvdb(tvdb_transport()), tmdb(tmdb_transport())
    with pytest.raises(ValueError):
        tv.details(tm.search("x")[0])
    with pytest.raises(ValueError):
        tm.details(tv.search("x")[0])


def test_tvdb_counts_each_episode_once_and_stops_on_a_page_that_does_not_advance():
    t = tvdb_transport()
    stuck = dict(TVDB_EPISODES_0, links={"next": "https://api4.thetvdb.com/v4/series/90001/episodes/default?page=0"})
    t.routes[("GET", "/v4/series/90001/episodes/default")] = [Reply(200, stuck)]
    client = tvdb(t)
    show = client.details(client.search("x")[0])
    assert show.season_counts == {0: 1, 1: 2}
    assert t.paths().count("/v4/series/90001/episodes/default") == 1


def test_tvdb_unfinished_episode_list_is_not_trusted_or_cached(tmp_path, monkeypatch):
    from plex_library_tools.sources import tvdb as tvdb_module

    monkeypatch.setattr(tvdb_module, "MAX_PAGES", 1)
    cache = Cache(tmp_path / "c.db")
    t = tvdb_transport()
    client = tvdb(t, cache)
    show = client.details(client.search("x")[0])
    assert show.detailed is False  # counts are partial: scoring must not use them
    client.details(client.search("x")[0])
    assert t.paths().count("/v4/series/90001/extended") == 2  # not cached


def test_tmdb_search_follows_every_page_up_to_a_limit():
    t = tmdb_transport()
    def page(n, ids):
        return Reply(200, {"page": n, "total_pages": 9, "results": [{"id": i, "name": "S", "first_air_date": ""} for i in ids]})
    t.routes[("GET", "/3/search/tv")] = [page(1, [1, 2]), page(2, [3]), page(3, [4]), page(4, [5]), page(5, [6]), page(6, [7])]
    found = tmdb(t).search("S")
    assert [c.id for c in found] == ["1", "2", "3", "4", "5", "6"]
    assert [c.query["page"] for c in t.calls] == ["1", "2", "3", "4", "5"]


def test_tvdb_uses_the_english_translation_as_the_name():
    # The database title is the default folder title, so it must be the English one when TVDB has it.
    row = {"objectID": "series-90031", "tvdb_id": "90031", "name": "La caja de carton", "year": "2017",
           "translations": {"eng": "Gilded Vault (2017)", "spa": "La caja de carton"}, "primary_language": "spa"}
    t = FakeTransport()
    t.add("POST", "/v4/login", Reply(200, {"data": {"token": JWT}}))
    t.add("GET", "/v4/search", Reply(200, {"data": [row]}))
    (show,) = tvdb(t).search("Gilded Vault")
    assert show.name == "Gilded Vault" and "La caja de carton" in show.aliases
