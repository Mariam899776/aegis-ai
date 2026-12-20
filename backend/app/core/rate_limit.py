"""Rate limiting.

Two implementations behind one protocol:

* :class:`RedisRateLimiter` - fixed-window counters in Redis, shared across API
  processes. This is what runs in full deployment mode.
* :class:`InMemoryRateLimiter` - a per-process window used in demo mode and in
  tests, where Redis is not present.

A limiter that cannot reach its store fails open for reads but logs loudly: a
login endpoint that hard-fails when Redis is down is worse than one that is
briefly unprotected, and the failure is visible in the log.
"""

from __future__ import annotations

import time
from dataclasses import dataclass

from app.core.logging import get_logger

logger = get_logger(__name__)


@dataclass(frozen=True)
class RateLimitResult:
    allowed: bool
    remaining: int
    retry_after_seconds: int


class RateLimiter:
    def hit(self, key: str, *, limit: int, window_seconds: int) -> RateLimitResult:
        raise NotImplementedError


class InMemoryRateLimiter(RateLimiter):
    """Fixed window per key, held in process memory."""

    def __init__(self) -> None:
        self._buckets: dict[str, tuple[float, int]] = {}

    def hit(self, key: str, *, limit: int, window_seconds: int) -> RateLimitResult:
        now = time.monotonic()
        window_start, count = self._buckets.get(key, (now, 0))
        if now - window_start >= window_seconds:
            window_start, count = now, 0
        count += 1
        self._buckets[key] = (window_start, count)
        remaining = max(0, limit - count)
        retry_after = max(0, int(window_seconds - (now - window_start)) + 1)
        return RateLimitResult(
            allowed=count <= limit, remaining=remaining, retry_after_seconds=retry_after
        )

    def reset(self) -> None:
        self._buckets.clear()


class RedisRateLimiter(RateLimiter):
    """Fixed window per key using INCR + EXPIRE."""

    def __init__(self, client: object) -> None:
        self._client = client

    def hit(self, key: str, *, limit: int, window_seconds: int) -> RateLimitResult:
        try:
            pipe = self._client.pipeline()  # type: ignore[attr-defined]
            pipe.incr(key)
            pipe.ttl(key)
            count, ttl = pipe.execute()
            if ttl is None or int(ttl) < 0:
                self._client.expire(key, window_seconds)  # type: ignore[attr-defined]
                ttl = window_seconds
            count = int(count)
            return RateLimitResult(
                allowed=count <= limit,
                remaining=max(0, limit - count),
                retry_after_seconds=max(1, int(ttl)),
            )
        except Exception as exc:  # pragma: no cover - depends on external service
            logger.warning("rate_limiter_unavailable", error=str(exc))
            return RateLimitResult(allowed=True, remaining=limit, retry_after_seconds=0)


_limiter: RateLimiter | None = None


def get_rate_limiter() -> RateLimiter:
    """Process-wide limiter chosen by configuration."""
    global _limiter
    if _limiter is None:
        from app.core.config import DeploymentMode, get_settings

        settings = get_settings()
        if settings.deployment_mode is DeploymentMode.FULL and settings.redis.enabled:
            import redis as redis_lib

            client = redis_lib.Redis.from_url(settings.redis.url, decode_responses=True)
            _limiter = RedisRateLimiter(client)
        else:
            _limiter = InMemoryRateLimiter()
    return _limiter


def set_rate_limiter(limiter: RateLimiter | None) -> None:
    """Swap the limiter (tests)."""
    global _limiter
    _limiter = limiter
