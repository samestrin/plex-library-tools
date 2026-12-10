"""A fake HTTP transport: tests list the responses, the fake records the requests."""

from __future__ import annotations

import json
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import parse_qs, urlsplit


class Reply:
    def __init__(self, status: int = 200, body: Any = None, headers: Optional[Dict[str, str]] = None, raw: Optional[bytes] = None):
        self.status = status
        self.headers = {k.lower(): v for k, v in (headers or {}).items()}
        self.raw = raw if raw is not None else json.dumps(body if body is not None else {}).encode()


class Call:
    def __init__(self, method: str, url: str, headers: Dict[str, str], body: Optional[bytes]):
        self.method, self.url, self.headers, self.body = method, url, headers, body
        parts = urlsplit(url)
        self.path = parts.path
        self.query = {k: v[0] for k, v in parse_qs(parts.query).items()}

    def json(self) -> Any:
        return json.loads(self.body) if self.body else None


class FakeTransport:
    """Answers by (method, path); each route has a list of replies used in order (the last one repeats)."""

    def __init__(self, routes: Optional[Dict[Tuple[str, str], List[Reply]]] = None):
        self.routes = {key: list(replies) for key, replies in (routes or {}).items()}
        self.calls: List[Call] = []

    def add(self, method: str, path: str, *replies: Reply) -> None:
        self.routes.setdefault((method, path), []).extend(replies)

    def __call__(self, method, url, headers, body, timeout):
        call = Call(method, url, dict(headers), body)
        self.calls.append(call)
        replies = self.routes.get((method, call.path))
        if not replies:
            return 404, {}, b'{"status_message": "not found"}'
        reply = replies.pop(0) if len(replies) > 1 else replies[0]
        return reply.status, dict(reply.headers), reply.raw

    def paths(self) -> List[str]:
        return [c.path for c in self.calls]
