"""The LLM: it breaks ties between listed shows, and suggests search titles. It never names a folder.

Tie-break: it is asked only when two or more shows still fit after the evidence,
it sees only those shows, and it is asked twice with the list in reverse order.
Its answer counts only if both answers name the same listed show with high
confidence; any other answer, an error, or no answer means it could not decide.

Search titles: when a folder's titles find no show at all, it may suggest up to
three other titles. They are only searched; the evidence still decides.
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Sequence

from .evidence.text import fold
from .net.cache import Cache
from .net.http import Http, HttpError, NetworkError
from .sources.common import EMPTY_TTL, SEARCH_TTL

log = logging.getLogger("plex_library_tools")

SYSTEM = (
    "You help name TV show folders for a media server. You get the facts found in one folder and a list of "
    "candidate shows from TV databases. Pick the one candidate the folder holds, only if the facts show it. "
    "If the facts do not tell the candidates apart, or you are not sure, answer with id null. Never pick a "
    "show that is not in the list. Reply with JSON only: "
    '{"id": "<candidate id or null>", "confidence": "high" | "medium" | "low", "reason": "<one sentence>"}'
)
SUGGEST = (
    "You help find TV shows in the TV databases TVDB, TMDB and AniList. A search with this folder's titles found "
    "no show. Suggest up to 3 other titles the show may be listed under: its English title, its romaji or original "
    "title, or the title with its spelling fixed. Suggest only titles you know belong to this show; if you are not "
    'sure, answer an empty list. Reply with JSON only: {"titles": ["<title>", ...]}'
)
MAX_SUGGESTIONS = 3
CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]")
MAX_TOKENS = 8192  # thinking models spend most of it before they answer
THINK_RE = re.compile(r"<think>.*?</think>", re.DOTALL | re.IGNORECASE)


@dataclass
class Verdict:
    key: Optional[str]  # the chosen candidate, or None when the LLM could not decide
    reason: str


@dataclass
class Suggestion:
    titles: List[str]  # other titles to search, at most MAX_SUGGESTIONS
    reason: str  # why there are none, when the list is empty


def parse_reply(content: str) -> Optional[Dict[str, Any]]:
    """The first JSON object in a reply, ignoring thinking, code fences and text around it."""
    text = THINK_RE.sub("", content or "")
    decoder = json.JSONDecoder()
    for start, char in enumerate(text):
        if char == "{":
            try:
                value, _ = decoder.raw_decode(text, start)
            except ValueError:
                continue
            if isinstance(value, dict):
                return value
    return None


class LLM:
    def __init__(self, http: Http, url: str, model: str, key: Optional[str] = None, timeout: float = 60.0,
                 cache: Optional[Cache] = None):
        self.http = http
        self.cache = cache or Cache(None)
        base = url.rstrip("/")
        self.endpoint = base + ("/chat/completions" if base.endswith("/v1") else "/v1/chat/completions")
        self.model = model
        self.key = key
        self.unreachable = False  # set after a network failure: not asked again this run
        http.add_secret(key)
        http.timeout = timeout
        http.tries = 2  # one retry: a dead server must not hold up every tied folder

    def _ask(self, facts: Dict[str, Any], candidates: List[Dict[str, Any]]) -> Dict[str, Any]:
        listed = [{"id": c["key"], **{k: v for k, v in c.items() if k != "key"}} for c in candidates]
        return self._post(SYSTEM, {"facts": facts, "candidates": listed})

    def _post(self, system: str, question: Dict[str, Any]) -> Dict[str, Any]:
        """One question; the first JSON object of the reply."""
        payload = {
            "model": self.model,
            "temperature": 0,
            "max_tokens": MAX_TOKENS,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": json.dumps(question, ensure_ascii=False)},
            ],
        }
        headers = {"Authorization": f"Bearer {self.key}"} if self.key else {}
        reply = self.http.post_json(self.endpoint, payload, headers=headers)
        choices = reply.get("choices") if isinstance(reply, dict) else None
        choice = choices[0] if isinstance(choices, list) and choices and isinstance(choices[0], dict) else {}
        message = choice.get("message") if isinstance(choice.get("message"), dict) else {}
        content = message.get("content") if isinstance(message.get("content"), str) else ""
        parsed = parse_reply(content)
        if parsed is None:
            log.debug("LLM reply not JSON (finish_reason %s): %r", choice.get("finish_reason"), self.http.redact(content[:300]))
            if choice.get("finish_reason") == "length":
                raise ValueError("the reply was cut off before its answer (the model's output limit is too low)")
            raise ValueError("the reply was not JSON")
        return parsed

    def tie_break(self, facts: Dict[str, Any], candidates: List[Dict[str, Any]]) -> Verdict:
        if self.unreachable:
            return Verdict(None, "LLM unreachable earlier in this run")
        keys = {c["key"] for c in candidates}
        answers = []
        try:
            for order in (candidates, list(reversed(candidates))):
                answers.append(self._ask(facts, order))
        except NetworkError as err:
            self.unreachable = True
            log.warning("LLM unreachable, not asked again this run: %s", err)
            return Verdict(None, f"LLM unreachable: {err}")
        except HttpError as err:
            log.warning("LLM tie-break failed: %s", err)
            return Verdict(None, f"LLM failed: {err}")
        except ValueError as err:
            return Verdict(None, f"LLM: {err}")
        picks = [a.get("id") for a in answers]
        if any(p is not None and not isinstance(p, str) for p in picks):
            return Verdict(None, "LLM: its answer was not one of the candidates")
        if any(p is None for p in picks):
            return Verdict(None, "LLM: the facts point to no show")
        if any(p not in keys for p in picks):
            return Verdict(None, "LLM: its answer was not one of the candidates")
        if picks[0] != picks[1]:
            return Verdict(None, "LLM: the two answers differ")
        if any(str(a.get("confidence", "")).lower() != "high" for a in answers):
            return Verdict(None, "LLM: not sure")
        return Verdict(picks[0], str(answers[0].get("reason") or "").strip()[:300])

    def suggest_titles(self, facts: Dict[str, Any], searched: Sequence[str]) -> Suggestion:
        """Up to three other titles to search; none when the LLM is not sure, fails or answers oddly."""
        if self.unreachable:
            return Suggestion([], "LLM unreachable earlier in this run")
        # One answer per server, model, folder and searched titles: another folder may hold another show.
        key = "|".join([self.endpoint, self.model, fold(str(facts.get("folder", ""))), *(fold(t) for t in searched)])
        try:
            titles = self.cache.cached("llm:titles", key, lambda: self._suggest(facts, searched), ttl=SEARCH_TTL, empty_ttl=EMPTY_TTL)
        except NetworkError as err:
            self.unreachable = True
            log.warning("LLM unreachable, not asked again this run: %s", err)
            return Suggestion([], f"LLM unreachable: {err}")
        except HttpError as err:
            log.warning("LLM title suggestion failed: %s", err)
            return Suggestion([], f"LLM failed: {err}")
        except ValueError as err:
            return Suggestion([], f"LLM: {err}")
        return Suggestion(list(titles), "" if titles else "the LLM suggested no other title")

    def _suggest(self, facts: Dict[str, Any], searched: Sequence[str]) -> List[str]:
        reply = self._post(SUGGEST, {"facts": facts, "searched": list(searched)})
        raw = reply.get("titles")
        if not isinstance(raw, list) or not all(isinstance(t, str) for t in raw):
            raise ValueError("its answer was not a list of titles")
        seen = {fold(t) for t in searched}
        titles = []
        for title in (t.strip() for t in raw):
            if 0 < len(title) <= 100 and not CONTROL_RE.search(title) and fold(title) not in seen:
                seen.add(fold(title))
                titles.append(title)
        return titles[:MAX_SUGGESTIONS]
