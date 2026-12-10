"""A small JSON HTTP client: retries, header-only auth, and no secret in any message."""

from __future__ import annotations

import email.utils
import json
import logging
import re
import socket
import time
import urllib.error
import urllib.request
from typing import Any, Callable, Dict, Iterable, Optional, Tuple
from urllib.parse import quote, quote_plus, urlencode

log = logging.getLogger("plex_library_tools")

RETRY_STATUS = {429, 500, 502, 503, 504}
MAX_WAIT = 60.0
SECRET_PARAM_RE = re.compile(r"((?:api_?key|apikey|token|key|pin|access_token)=)[^&\s\"']+", re.IGNORECASE)
USER_AGENT = "plex-library-tools"

# (method, url, headers, body, timeout) -> (status, headers with lowercase names, body)
Transport = Callable[[str, str, Dict[str, str], Optional[bytes], float], Tuple[int, Dict[str, str], bytes]]


class NetworkError(Exception):
    """The server could not be reached (refused, timed out, DNS)."""


class HttpError(Exception):
    """The server answered with an error, or with something that is not JSON."""

    def __init__(self, message: str, status: Optional[int] = None):
        super().__init__(message)
        self.status = status


def urllib_transport(method, url, headers, body, timeout):
    request = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.status, {k.lower(): v for k, v in response.headers.items()}, response.read()
    except urllib.error.HTTPError as err:
        return err.code, {k.lower(): v for k, v in (err.headers or {}).items()}, err.read() or b""
    except (urllib.error.URLError, socket.timeout, ConnectionError, OSError) as err:
        reason = getattr(err, "reason", err)
        raise NetworkError(f"{method} {url} failed: {reason}") from None


class Http:
    def __init__(
        self,
        transport: Optional[Transport] = None,
        secrets: Iterable[str] = (),
        sleep: Callable[[float], None] = time.sleep,
        tries: int = 5,
        base_delay: float = 1.0,
        timeout: float = 20.0,
    ):
        self.transport = transport or urllib_transport
        self.secrets = []
        for secret in secrets:
            self.add_secret(secret)
        self.sleep = sleep
        self.tries = tries
        self.base_delay = base_delay
        self.timeout = timeout

    def add_secret(self, secret: Optional[str]) -> None:
        """Hide this value in every message from now on (keys, PINs, tokens)."""
        if not secret or len(secret) < 4:
            return
        # Servers may echo a value URL-encoded or JSON-escaped; hide those forms too.
        escaped = json.dumps(secret)[1:-1]
        for form in (secret, quote(secret, safe=""), quote_plus(secret), escaped, escaped.replace("/", "\\/")):
            if form not in self.secrets:
                self.secrets.append(form)
        self.secrets.sort(key=len, reverse=True)

    def redact(self, text: str) -> str:
        for secret in self.secrets:
            text = text.replace(secret, "***")
        return SECRET_PARAM_RE.sub(r"\1***", text)

    def get_json(self, url: str, params: Optional[Dict[str, Any]] = None, headers: Optional[Dict[str, str]] = None) -> Any:
        if params:
            url = f"{url}{'&' if '?' in url else '?'}{urlencode(params)}"
        return self._request("GET", url, headers or {}, None)

    def post_json(self, url: str, payload: Any, headers: Optional[Dict[str, str]] = None) -> Any:
        merged = dict(headers or {})
        merged["Content-Type"] = "application/json"
        return self._request("POST", url, merged, json.dumps(payload).encode())

    def _wait_for(self, attempt: int, retry_after: Optional[str]) -> float:
        if retry_after:
            try:
                return min(MAX_WAIT, max(0.0, float(retry_after)))
            except ValueError:
                try:
                    when = email.utils.parsedate_to_datetime(retry_after).timestamp()
                    return min(MAX_WAIT, max(0.0, when - time.time()))
                except (TypeError, ValueError):
                    pass
        return min(MAX_WAIT, self.base_delay * (2 ** attempt))

    def _request(self, method: str, url: str, headers: Dict[str, str], body: Optional[bytes]) -> Any:
        headers = {"Accept": "application/json", "User-Agent": USER_AGENT, **headers}
        shown = self.redact(url)
        for attempt in range(self.tries):
            last = attempt == self.tries - 1
            try:
                status, reply_headers, raw = self.transport(method, url, headers, body, self.timeout)
            except NetworkError as err:
                log.debug("%s %s: network error (try %d of %d)", method, shown, attempt + 1, self.tries)
                if last:
                    raise NetworkError(self.redact(str(err))) from None
                self.sleep(self._wait_for(attempt, None))
                continue
            log.debug("%s %s -> %d", method, shown, status)
            if status in RETRY_STATUS and not last:
                self.sleep(self._wait_for(attempt, reply_headers.get("retry-after")))
                continue
            if status >= 400:
                snippet = self.redact(raw.decode("utf-8", "replace"))[:200]
                raise HttpError(f"{method} {shown} returned HTTP {status}: {snippet}", status)
            try:
                return json.loads(raw.decode("utf-8")) if raw else None
            except (UnicodeDecodeError, ValueError):
                raise HttpError(f"{method} {shown} returned a reply that is not JSON", status) from None
        raise AssertionError("unreachable")  # pragma: no cover
