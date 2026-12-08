"""Redis-backed sliding-window rate limiting with an in-process fallback.

Redis is optional: when `REDIS_URL` is missing or unreachable the limiter keeps
per-process counters so local/demo environments and the test suite never need a
Redis server. Production deployments should set `REDIS_URL` (docker-compose
already ships a `redis` service).

Failure policy (Phase 08): a per-process fallback is NOT safe for multi-worker
production — every worker gets its own budget, so a Redis outage silently
multiplies the effective limits. Therefore:

* When Redis is configured but unreachable, sensitive callers pass
  `fail_closed=True` and the request is refused with HTTP 503 instead of being
  limited per-process. Non-sensitive callers (AI quota) may opt into the
  legacy per-process fallback with `fail_closed=False`.
* `RATE_LIMIT_FAILURE_MODE=fail_open` restores the legacy behaviour globally
  (ops escape hatch, documented in the settings module).
* Unavailability is retried after a short cooldown, so the limiter recovers
  automatically once Redis comes back (the old sticky flag never recovered).
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections import defaultdict, deque
from dataclasses import dataclass
from uuid import uuid4

from fastapi import HTTPException

from app.core.config import get_settings

logger = logging.getLogger(__name__)

_redis_client = None
_redis_retry_after: float = 0.0  # monotonic timestamp of the next reconnect attempt
REDIS_RETRY_COOLDOWN_SECONDS = 30.0
_local_windows: dict[str, deque[float]] = defaultdict(deque)
_local_lock = asyncio.Lock()

# Atomic Redis sliding-window limiter. Redis server time avoids clock skew between
# application workers; denied requests are not added to the sorted set.
_REDIS_SLIDING_WINDOW_SCRIPT = """
local key = KEYS[1]
local window = tonumber(ARGV[1])
local limit = tonumber(ARGV[2])
local member = ARGV[3]
local redis_time = redis.call('TIME')
local now = tonumber(redis_time[1]) + (tonumber(redis_time[2]) / 1000000)
local cutoff = now - window

redis.call('ZREMRANGEBYSCORE', key, '-inf', cutoff)
local count = redis.call('ZCARD', key)

if count >= limit then
  local oldest = redis.call('ZRANGE', key, 0, 0, 'WITHSCORES')
  local retry_after = window
  if oldest[2] then
    retry_after = math.max(1, math.ceil(window - (now - tonumber(oldest[2]))))
  end
  redis.call('EXPIRE', key, math.ceil(window))
  return {0, count, retry_after}
end

redis.call('ZADD', key, now, member)
redis.call('EXPIRE', key, math.ceil(window))
return {1, count + 1, 0}
"""


@dataclass(frozen=True)
class RateLimitDecision:
    allowed: bool
    limit: int
    remaining: int
    retry_after_seconds: int


def _bucket_key(identity: str, bucket: str) -> str:
    return f"iran-tutor:rl:{bucket}:{identity}"


def _failure_is_closed(fail_closed: bool) -> bool:
    """Only the explicit fail_open setting may relax a caller's fail-closed policy."""
    mode = str(getattr(get_settings(), "rate_limit_failure_mode", "fail_closed") or "fail_closed").strip().lower()
    return fail_closed and mode != "fail_open"


def _redis_down() -> None:
    """Raise 503 for fail-closed callers; signal fallback for everyone else."""
    if _failure_is_closed(True):
        raise HTTPException(
            status_code=503,
            detail="سرویس موقتاً در دسترس نیست. لطفاً کمی بعد دوباره تلاش کنید.",
            headers={"Retry-After": "5"},
        )


async def _get_redis():
    global _redis_client, _redis_retry_after
    settings = get_settings()
    url = getattr(settings, "redis_url", None)
    if not url:
        return None
    now = time.monotonic()
    if _redis_client is None and now < _redis_retry_after:
        return None  # still inside the reconnect cooldown
    if _redis_client is None:
        try:
            from redis.asyncio import Redis  # imported lazily: redis is optional

            client = Redis.from_url(url, encoding="utf-8", decode_responses=True)
            await client.ping()
            _redis_client = client
            logger.info("rate_limiter.redis_connected")
        except Exception as error:  # noqa: BLE001 - degrade gracefully
            _redis_retry_after = time.monotonic() + REDIS_RETRY_COOLDOWN_SECONDS
            logger.warning("rate_limiter.redis_unavailable: %s", type(error).__name__)
            return None
    return _redis_client


async def _check_local(identity: str, bucket: str, limit: int, window_seconds: int) -> RateLimitDecision:
    now = time.monotonic()
    key = _bucket_key(identity, bucket)
    async with _local_lock:
        window = _local_windows[key]
        cutoff = now - window_seconds
        while window and window[0] < cutoff:
            window.popleft()
        if len(window) >= limit:
            retry_after = int(max(1, window_seconds - (now - window[0])))
            return RateLimitDecision(False, limit, 0, retry_after)
        window.append(now)
        return RateLimitDecision(True, limit, max(0, limit - len(window)), 0)


async def check_rate_limit(
    *,
    identity: str,
    bucket: str,
    limit: int,
    window_seconds: int,
    fail_closed: bool = False,
) -> RateLimitDecision:
    """Record one hit for `identity` and report whether it is within the window.

    Sensitive auth callers (OTP, login, admin) pass `fail_closed=True`: when Redis
    is configured but unreachable they get HTTP 503 instead of a per-process
    fallback that a multi-worker deployment could not enforce.
    """
    settings = get_settings()
    if not getattr(settings, "rate_limit_enabled", True) or limit <= 0:
        return RateLimitDecision(True, limit, limit, 0)

    client = await _get_redis()
    if client is None:
        if fail_closed and getattr(settings, "redis_url", None):
            _redis_down()
        return await _check_local(identity, bucket, limit, window_seconds)

    key = _bucket_key(identity, bucket)
    try:
        result = await client.eval(
            _REDIS_SLIDING_WINDOW_SCRIPT,
            1,
            key,
            int(window_seconds),
            int(limit),
            uuid4().hex,
        )
        allowed, count, retry_after = (int(value) for value in result)
        return RateLimitDecision(
            allowed=allowed == 1,
            limit=limit,
            remaining=max(0, limit - count),
            retry_after_seconds=max(0, retry_after),
        )
    except Exception as error:  # noqa: BLE001 - fail closed (auth) or fall back per policy
        global _redis_retry_after
        _redis_retry_after = time.monotonic() + REDIS_RETRY_COOLDOWN_SECONDS
        logger.warning("rate_limiter.redis_error: %s", type(error).__name__)
        if fail_closed and getattr(settings, "redis_url", None):
            _redis_down()
        return await _check_local(identity, bucket, limit, window_seconds)


async def close_rate_limiter() -> None:
    """Release the Redis connection and in-process windows on shutdown/tests."""
    global _redis_client, _redis_retry_after
    if _redis_client is not None:
        try:
            await _redis_client.aclose()
        except Exception:  # noqa: BLE001
            pass
    _redis_client = None
    _redis_retry_after = 0.0
    _local_windows.clear()
