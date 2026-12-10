import logging

import pytest

from plex_library_tools.net.http import Http, HttpError, NetworkError
from tests.fakes import FakeTransport, Reply

SECRET = "SECRET-KEY-1234567890"


def make(transport, **kwargs):
    waits = []
    http = Http(transport=transport, secrets=[SECRET], sleep=waits.append, **kwargs)
    return http, waits


def test_json_get_with_header_auth():
    t = FakeTransport()
    t.add("GET", "/v1/thing", Reply(200, {"ok": True}))
    http, _ = make(t)
    assert http.get_json("https://api.example.com/v1/thing", params={"q": "a b"}, headers={"Authorization": f"Bearer {SECRET}"}) == {"ok": True}
    assert t.calls[0].query == {"q": "a b"}
    assert SECRET not in t.calls[0].url


def test_post_json_body():
    t = FakeTransport()
    t.add("POST", "/login", Reply(200, {"data": {"token": "t"}}))
    http, _ = make(t)
    assert http.post_json("https://api.example.com/login", {"apikey": SECRET}) == {"data": {"token": "t"}}
    assert t.calls[0].json() == {"apikey": SECRET}
    assert t.calls[0].headers["Content-Type"] == "application/json"


def test_429_then_200_waits_once_using_retry_after():
    # Acceptance criterion 4.
    t = FakeTransport()
    t.add("GET", "/x", Reply(429, {}, {"Retry-After": "3"}), Reply(200, {"ok": 1}))
    http, waits = make(t)
    assert http.get_json("https://api.example.com/x") == {"ok": 1}
    assert waits == [3.0]


def test_retry_after_as_a_date_is_understood():
    import email.utils
    import time

    soon = email.utils.formatdate(time.time() + 30, usegmt=True)
    t = FakeTransport()
    t.add("GET", "/x", Reply(429, {}, {"Retry-After": soon}), Reply(200, {}))
    http, waits = make(t)
    http.get_json("https://api.example.com/x")
    assert len(waits) == 1 and 25 <= waits[0] <= 31  # the date, not the 1-second backoff


def test_five_503s_give_a_clean_error():
    # Acceptance criterion 4.
    t = FakeTransport()
    t.add("GET", "/x", Reply(503, {"error": "busy"}))
    http, waits = make(t)
    with pytest.raises(HttpError) as err:
        http.get_json("https://api.example.com/x")
    assert err.value.status == 503
    assert len(t.calls) == 5 and len(waits) == 4
    assert waits == sorted(waits)  # backoff grows


def test_404_is_not_retried():
    t = FakeTransport()
    http, waits = make(t)
    with pytest.raises(HttpError) as err:
        http.get_json("https://api.example.com/missing")
    assert err.value.status == 404 and len(t.calls) == 1 and waits == []


def test_network_errors_are_retried_then_raised():
    calls = []

    def broken(method, url, headers, body, timeout):
        calls.append(url)
        raise NetworkError(f"connection refused for {url}")

    http, waits = make(broken)
    with pytest.raises(NetworkError):
        http.get_json("https://api.example.com/x")
    assert len(calls) == 5


def test_bad_json_is_a_clean_error():
    t = FakeTransport()
    t.add("GET", "/x", Reply(200, raw=b"<html>oops</html>"))
    http, _ = make(t)
    with pytest.raises(HttpError, match="not JSON"):
        http.get_json("https://api.example.com/x")


def test_no_secret_in_errors_or_logs(caplog):
    # Acceptance criterion 3: the server echoes the key in its error body,
    # and the key is also in a query parameter.
    t = FakeTransport()
    t.add("GET", "/x", Reply(500, {"message": f"bad key {SECRET}"}))
    http, _ = make(t)
    caplog.set_level(logging.DEBUG, logger="plex_library_tools")
    with pytest.raises(HttpError) as err:
        http.get_json("https://api.example.com/x", params={"api_key": SECRET, "token": "other-token-value"})
    text = str(err.value) + repr(err.value) + caplog.text
    assert SECRET not in text
    assert "other-token-value" not in text  # secret-named parameters are hidden too
    assert "api.example.com/x" in text  # the error still says where


def test_secrets_added_later_are_hidden():
    t = FakeTransport()
    t.add("GET", "/x", Reply(500, {"message": "token jwt-abc-123456 expired"}))
    http, _ = make(t)
    http.add_secret("jwt-abc-123456")
    with pytest.raises(HttpError) as err:
        http.get_json("https://api.example.com/x")
    assert "jwt-abc-123456" not in str(err.value)


def test_urllib_transport_success_http_error_and_network_error(monkeypatch):
    import io
    import urllib.error
    import urllib.request

    from plex_library_tools.net import http as http_module

    class Response(io.BytesIO):
        status = 200
        headers = {"Content-Type": "application/json"}

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    monkeypatch.setattr(urllib.request, "urlopen", lambda request, timeout: Response(b'{"a": 1}'))
    assert http_module.urllib_transport("GET", "https://x.test/a", {}, None, 5) == (200, {"content-type": "application/json"}, b'{"a": 1}')

    def http_error(request, timeout):
        raise urllib.error.HTTPError(request.full_url, 429, "slow down", {"Retry-After": "2"}, io.BytesIO(b"busy"))

    monkeypatch.setattr(urllib.request, "urlopen", http_error)
    assert http_module.urllib_transport("GET", "https://x.test/a", {}, None, 5) == (429, {"retry-after": "2"}, b"busy")

    def refused(request, timeout):
        raise urllib.error.URLError("connection refused")

    monkeypatch.setattr(urllib.request, "urlopen", refused)
    with pytest.raises(NetworkError, match="connection refused"):
        http_module.urllib_transport("GET", "https://x.test/a", {}, None, 5)


def test_unreadable_retry_after_falls_back_to_backoff():
    t = FakeTransport()
    t.add("GET", "/x", Reply(503, {}, {"Retry-After": "soon"}), Reply(200, {}))
    http, waits = make(t)
    http.get_json("https://api.example.com/x")
    assert waits == [1.0]


def test_escaped_forms_of_a_secret_are_hidden_too():
    secret = "abc+def/ghi=jkl"
    t = FakeTransport()
    t.add("GET", "/x", Reply(500, raw=b'{"echo": "abc%2Bdef%2Fghi%3Djkl and abc+def\\/ghi=jkl"}'))
    http, _ = make(t)
    http.add_secret(secret)
    with pytest.raises(HttpError) as err:
        http.get_json("https://api.example.com/x")
    assert "abc%2Bdef" not in str(err.value) and "def\\/ghi" not in str(err.value)


def test_secret_across_the_snippet_limit_is_still_hidden():
    t = FakeTransport()
    t.add("GET", "/x", Reply(500, raw=("x" * 190 + SECRET).encode()))
    http, _ = make(t)
    with pytest.raises(HttpError) as err:
        http.get_json("https://api.example.com/x")
    assert SECRET[:6] not in str(err.value)


def test_params_join_an_existing_query():
    t = FakeTransport()
    t.add("GET", "/x", Reply(200, {}))
    http, _ = make(t)
    http.get_json("https://api.example.com/x?a=1", params={"b": "2"})
    assert t.calls[0].query == {"a": "1", "b": "2"}
