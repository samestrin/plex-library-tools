import json
import logging

import pytest

from plex_library_tools.llm import LLM, parse_reply
from plex_library_tools.net.cache import Cache
from plex_library_tools.net.http import Http
from tests.fakes import FakeTransport, Reply

KEY = "llm-key-SECRET-5555"
CANDIDATES = [
    {"key": "tvdb:90012+tmdb:9012", "name": "Captain Meridian", "year": 2005},
    {"key": "tvdb:90011+tmdb:9011", "name": "Captain Meridian", "year": 1963},
]
FACTS = {"folder": "Captain Meridian", "files": ["Season 13/Captain Meridian - S13E01.mkv"]}


def answer(content):
    return Reply(200, {"choices": [{"message": {"role": "assistant", "content": content}}]})


def pick(key, confidence="high"):
    return answer(json.dumps({"id": key, "confidence": confidence, "reason": "season 13 of the 1963 run aired in 1975"}))


def make(*replies, url="http://llm.test:4000", cache=None, model="llm-small"):
    t = FakeTransport()
    path = "/v1/chat/completions"
    t.add("POST", path, *replies)
    return LLM(Http(transport=t, sleep=lambda s: None), url=url, model=model, key=KEY, cache=cache), t


def test_both_orders_agree_on_a_listed_show():
    llm, t = make(pick("tvdb:90011+tmdb:9011"), pick("tvdb:90011+tmdb:9011"))
    result = llm.tie_break(FACTS, CANDIDATES)
    assert result.key == "tvdb:90011+tmdb:9011" and "1975" in result.reason
    first, second = (c.json() for c in t.calls)
    assert first["model"] == "llm-small" and first["temperature"] == 0
    assert t.calls[0].headers["Authorization"] == f"Bearer {KEY}"
    # The second question lists the shows in reverse order.
    keys = lambda body: [c["id"] for c in json.loads(body["messages"][-1]["content"])["candidates"]]  # noqa: E731
    assert keys(first) == list(reversed(keys(second)))


@pytest.mark.parametrize(
    "replies,why",
    [
        ((pick("tvdb:999"), pick("tvdb:999")), "not one of the candidates"),  # criterion 1
        ((answer("I think it is the old one"),), "not JSON"),  # criterion 2
        ((pick(None), pick(None)), "no show"),
        ((pick("tvdb:90011+tmdb:9011", "medium"), pick("tvdb:90011+tmdb:9011", "medium")), "not sure"),
        ((pick("tvdb:90011+tmdb:9011"), pick("tvdb:90012+tmdb:9012")), "two answers differ"),  # criterion 3
        ((Reply(500, {"error": f"bad key {KEY}"}),), "failed"),
    ],
)
def test_the_llm_abstains(replies, why, caplog):
    caplog.set_level(logging.DEBUG, logger="plex_library_tools")
    llm, _ = make(*replies)
    result = llm.tie_break(FACTS, CANDIDATES)
    assert result.key is None and why in result.reason
    assert KEY not in result.reason + caplog.text


@pytest.mark.parametrize(
    "content",
    [
        '```json\n{"id": "a", "confidence": "high", "reason": "r"}\n```',
        '<think>Hmm, the 1963 show ran 26 seasons.</think>{"id": "a", "confidence": "high", "reason": "r"}',
        'Answer: {"id": "a", "confidence": "high", "reason": "r"} (done)',
    ],
)
def test_json_is_found_in_wrapped_replies(content):
    assert parse_reply(content) == {"id": "a", "confidence": "high", "reason": "r"}


def test_a_url_that_already_ends_in_v1():
    llm, t = make(pick("tvdb:90011+tmdb:9011"), url="http://llm.test:4000/v1")
    llm.tie_break(FACTS, CANDIDATES)
    assert t.calls[0].path == "/v1/chat/completions"


def test_the_request_leaves_room_for_thinking_models():
    llm, t = make(pick("tvdb:90011+tmdb:9011"))
    llm.tie_break(FACTS, CANDIDATES)
    assert t.calls[0].json()["max_tokens"] >= 8192


def test_a_reply_cut_off_by_its_length_says_so():
    cut = Reply(200, {"choices": [{"finish_reason": "length", "message": {"role": "assistant", "content": ""}}]})
    llm, _ = make(cut)
    result = llm.tie_break(FACTS, CANDIDATES)
    assert result.key is None and "cut off" in result.reason


@pytest.mark.parametrize("body", [[], {"choices": []}, {"choices": [None]}, {"choices": [{"message": None}]}, "text"])
def test_odd_server_replies_mean_no_decision(body):
    llm, _ = make(Reply(200, body))
    result = llm.tie_break(FACTS, CANDIDATES)
    assert result.key is None


@pytest.mark.parametrize("bad_id", [["tvdb:90011+tmdb:9011"], {"tvdb": 90011}, 90011])
def test_an_id_that_is_not_text_means_no_decision(bad_id):
    reply = answer(json.dumps({"id": bad_id, "confidence": "high", "reason": "r"}))
    llm, _ = make(reply, reply)
    assert llm.tie_break(FACTS, CANDIDATES).key is None


def test_an_unreachable_llm_is_tried_once_per_run():
    from plex_library_tools.net.http import NetworkError

    calls = []

    def dead(method, url, headers, body, timeout):
        calls.append(timeout)
        raise NetworkError("timed out")

    llm = LLM(Http(transport=dead, sleep=lambda s: None), url="http://llm.test", model="m")
    first = llm.tie_break(FACTS, CANDIDATES)
    second = llm.tie_break(FACTS, CANDIDATES)
    assert first.key is None and second.key is None and "unreachable" in second.reason
    assert len(calls) == 2  # one question, one retry, then skipped for the rest of the run


FOLDER = {"folder": "Hakuchu no Ririen", "titles": ["Hakuchu no Ririen"], "files": ["Hakuchu no Ririen - 01.mkv"]}


def titles(*names):
    return answer(json.dumps({"titles": list(names)}))


def test_suggestions_are_new_clean_titles():
    llm, t = make(titles("Hakuchou no Lirien", "hakuchu no RIRIEN", "  ", "x" * 101, "Bell\x07Title", "Lirien"))
    result = llm.suggest_titles(FOLDER, ["Hakuchu no Ririen"])
    assert result.titles == ["Hakuchou no Lirien", "Lirien"]  # the searched title, blanks, long and control text are dropped
    body = t.calls[0].json()
    assert len(t.calls) == 1 and body["temperature"] == 0
    assert "Hakuchu no Ririen" in body["messages"][-1]["content"]


def test_at_most_three_suggestions_are_used():
    llm, _ = make(titles("A", "B", "C", "D", "E"))
    assert llm.suggest_titles(FOLDER, ["X"]).titles == ["A", "B", "C"]


@pytest.mark.parametrize(
    "content",
    ["I think it is Lirien", json.dumps({"titles": "Lirien"}), json.dumps({"titles": ["Lirien", 7]}), json.dumps({"id": "x"})],
)
def test_a_bad_reply_gives_no_suggestions(content):
    llm, _ = make(answer(content))
    result = llm.suggest_titles(FOLDER, ["X"])
    assert result.titles == [] and result.reason


def test_an_empty_list_says_the_llm_had_no_other_title():
    llm, _ = make(titles())
    result = llm.suggest_titles(FOLDER, ["X"])
    assert result.titles == [] and "no other title" in result.reason


def test_suggestions_are_cached_per_model_and_title_and_errors_are_not(tmp_path):
    cache = Cache(tmp_path / "cache.db")
    busy = Reply(500, {"error": "busy"})
    llm, t = make(busy, busy, titles("Hakuchou no Lirien"), cache=cache)  # the question and its one retry both fail
    assert llm.suggest_titles(FOLDER, ["Hakuchu no Ririen"]).titles == []  # an error: not kept
    assert llm.suggest_titles(FOLDER, ["Hakuchu no Ririen"]).titles == ["Hakuchou no Lirien"]
    assert llm.suggest_titles(FOLDER, ["Hakuchu no Ririen"]).titles == ["Hakuchou no Lirien"]
    assert len(t.calls) == 2 + 1  # the 500 is retried once (Http), then one good answer, then the cache
    other, t2 = make(titles("Lirien"), cache=cache, model="llm-large")
    assert other.suggest_titles(FOLDER, ["Hakuchu no Ririen"]).titles == ["Lirien"] and len(t2.calls) == 1


def test_suggestions_skip_an_llm_that_was_unreachable():
    from plex_library_tools.net.http import NetworkError

    calls = []

    def dead(method, url, headers, body, timeout):
        calls.append(url)
        raise NetworkError("timed out")

    llm = LLM(Http(transport=dead, sleep=lambda s: None), url="http://llm.test", model="m")
    assert "unreachable" in llm.suggest_titles(FOLDER, ["X"]).reason
    assert "unreachable" in llm.suggest_titles(FOLDER, ["Y"]).reason
    assert len(calls) == 2  # one question and its retry, then skipped


def test_a_failed_suggestion_never_shows_the_key(caplog):
    caplog.set_level(logging.DEBUG, logger="plex_library_tools")
    llm, _ = make(Reply(500, {"error": f"bad key {KEY}"}))
    result = llm.suggest_titles(FOLDER, ["X"])
    assert result.titles == [] and KEY not in result.reason + caplog.text


def test_the_suggestion_cache_is_per_server_folder_and_titles(tmp_path):
    cache = Cache(tmp_path / "cache.db")
    llm, t = make(titles("A"), titles("B"), titles("C"), cache=cache)
    llm.suggest_titles(FOLDER, ["Hakuchu no Ririen"])
    llm.suggest_titles(dict(FOLDER, folder="Hakuchu no Ririen (2023)"), ["Hakuchu no Ririen"])  # another folder
    llm.suggest_titles(FOLDER, ["Hakuchu no Ririen", "Ririen"])  # other titles
    assert len(t.calls) == 3
    other_server, t2 = make(titles("D"), cache=cache, url="http://other.test:4000")
    assert other_server.suggest_titles(FOLDER, ["Hakuchu no Ririen"]).titles == ["D"] and len(t2.calls) == 1
