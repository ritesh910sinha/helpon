"""Conversation history in Redis, keyed by session (widget sessions are prefixed with the tenant)."""
import json
from functools import lru_cache

import redis

from helpon.core.config import get_settings


class ChatHistoryStore:
    def __init__(self, url: str, max_turns: int, ttl: int):
        self.r = redis.Redis.from_url(url, decode_responses=True)
        self.max_messages = max_turns * 2
        self.ttl = ttl

    def _key(self, session_id: str) -> str:
        return f"chat:{session_id}"

    def get(self, session_id: str) -> list[dict]:
        return [json.loads(m) for m in self.r.lrange(self._key(session_id), 0, -1)]

    def append(self, session_id: str, role: str, content: str) -> None:
        key = self._key(session_id)
        self.r.rpush(key, json.dumps({"role": role, "content": content}))
        self.r.ltrim(key, -self.max_messages, -1)
        self.r.expire(key, self.ttl)

    def clear(self, session_id: str) -> None:
        self.r.delete(self._key(session_id))


class InMemoryHistory:
    """Same interface without Redis (tests, local experiments)."""

    def __init__(self, max_messages: int = 20):
        self.data: dict[str, list[dict]] = {}
        self.max_messages = max_messages

    def get(self, session_id: str) -> list[dict]:
        return list(self.data.get(session_id, []))

    def append(self, session_id: str, role: str, content: str) -> None:
        self.data.setdefault(session_id, []).append({"role": role, "content": content})
        self.data[session_id] = self.data[session_id][-self.max_messages:]

    def clear(self, session_id: str) -> None:
        self.data.pop(session_id, None)


@lru_cache
def get_history_store() -> ChatHistoryStore:
    s = get_settings()
    m = s.section("memory")
    return ChatHistoryStore(s.redis_url, m.get("max_turns", 10), m.get("ttl_seconds", 86400))
