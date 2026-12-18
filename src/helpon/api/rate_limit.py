"""Fixed-window rate limiting in Redis: N requests per minute per key (site + visitor IP)."""
import time
from functools import lru_cache
from typing import Any

import redis

from helpon.core.config import get_settings
from helpon.core.logging import get_logger

log = get_logger(__name__)


class RateLimiter:
    def __init__(self, client: Any, per_minute: int):
        self.client, self.per_minute = client, per_minute

    def allow(self, key: str) -> bool:
        window = int(time.time() // 60)
        k = f"rl:{key}:{window}"
        try:
            count = self.client.incr(k)
            if count == 1:
                self.client.expire(k, 70)
            return count <= self.per_minute
        except Exception as e:   # Redis down: fail open rather than break the shop's chat
            log.warning("rate limiter unavailable: %s", e)
            return True


@lru_cache
def get_rate_limiter() -> RateLimiter:
    s = get_settings()
    per_minute = s.section("security").get("rate_limit_per_minute", 20)
    return RateLimiter(redis.Redis.from_url(s.redis_url), per_minute)
