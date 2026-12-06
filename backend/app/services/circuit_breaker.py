"""Per-provider circuit breaker for the Central AI Gateway (Phase 4 — T4.1).

State machine (per provider id):
    closed    -> normal traffic; consecutive upstream failures increment counter.
                 Reaching ``failure_threshold`` trips the circuit to ``open``.
    open      -> fail-fast without touching the network until ``cooldown_seconds``
                 elapse, then transition lazily to ``half_open``.
    half_open -> allows up to ``half_open_max_calls`` concurrent probe calls.
                 Success closes the circuit and resets failures; any upstream
                 failure immediately re-opens it with a fresh cooldown.

Storage:
    Uses Redis (``settings.redis_url``) when configured and reachable so multiple
    API/worker replicas share circuit state, mirroring ``rate_limiter.py``.
    Falls back seamlessly to an in-process dictionary when Redis is unavailable
    or unconfigured (local dev / unit tests). Zero extra dependencies required.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from typing import Any, Callable

from app.core.config import get_settings

logger = logging.getLogger(__name__)

STATE_CLOSED = "closed"
STATE_OPEN = "open"
STATE_HALF_OPEN = "half_open"

REDIS_KEY_PREFIX = "darsyar:cb:provider:"
REDIS_RETRY_COOLDOWN_SECONDS = 30.0


class CircuitBreakerOpenError(RuntimeError):
    """Raised when a provider (or every candidate in a route) has an open circuit."""

    def __init__(
        self,
        provider_key: str,
        retry_after_seconds: float,
        last_error: str | None = None,
    ) -> None:
        self.provider_key = provider_key
        self.retry_after_seconds = max(0.0, round(retry_after_seconds, 2))
        self.last_error = last_error
        self.status_code = 503
        msg = (
            f"Circuit breaker open for provider {provider_key}; "
            f"retry after {self.retry_after_seconds:.1f}s"
        )
        if last_error:
            msg = f"{msg} (last error: {last_error})"
        super().__init__(msg)


@dataclass(frozen=True)
class BreakerConfig:
    enabled: bool
    failure_threshold: int
    cooldown_seconds: float
    half_open_max_calls: int


@dataclass
class _Entry:
    state: str = STATE_CLOSED
    consecutive_failures: int = 0
    total_failures: int = 0
    total_opened: int = 0
    opened_at: float = 0.0
    last_failure_at: float = 0.0
    last_error: str | None = None
    half_open_in_flight: int = 0


def get_breaker_config() -> BreakerConfig:
    """Read effective breaker settings tolerating minimal SimpleNamespace stubs in tests."""
    settings = get_settings()
    enabled = bool(getattr(settings, "ai_circuit_breaker_enabled", True))
    threshold = max(1, int(getattr(settings, "ai_circuit_breaker_failure_threshold", 3)))
    cooldown = max(0.05, float(getattr(settings, "ai_circuit_breaker_cooldown_seconds", 60.0)))
    half_open_max = max(1, int(getattr(settings, "ai_circuit_breaker_half_open_max_calls", 1)))
    return BreakerConfig(
        enabled=enabled,
        failure_threshold=threshold,
        cooldown_seconds=cooldown,
        half_open_max_calls=half_open_max,
    )


class ProviderCircuitBreaker:
    """Async per-provider circuit breaker with optional Redis state sharing."""

    def __init__(self, clock: Callable[[], float] | None = None) -> None:
        self._clock: Callable[[], float] = clock or time.time
        self._local: dict[str, _Entry] = {}
        self._redis_client: Any = None
        self._redis_retry_after: float = 0.0
        self._last_backend: str = "memory"

    @property
    def backend(self) -> str:
        return self._last_backend

    def set_clock(self, clock: Callable[[], float] | None) -> None:
        """Override wall clock (used by deterministic unit tests)."""
        self._clock = clock or time.time

    def _now(self) -> float:
        return float(self._clock())

    def _mark_redis_down(self) -> None:
        self._redis_client = None
        self._redis_retry_after = time.monotonic() + REDIS_RETRY_COOLDOWN_SECONDS
        self._last_backend = "memory"

    async def _get_redis(self) -> Any | None:
        settings = get_settings()
        url = (getattr(settings, "redis_url", None) or "").strip()
        if not url:
            self._last_backend = "memory"
            return None
        if self._redis_client is not None:
            self._last_backend = "redis"
            return self._redis_client
        if time.monotonic() < self._redis_retry_after:
            self._last_backend = "memory"
            return None
        try:
            from redis.asyncio import Redis  # optional runtime dependency

            client = Redis.from_url(url, socket_connect_timeout=0.5, socket_timeout=0.5)
            await client.ping()
            self._redis_client = client
            self._last_backend = "redis"
            return client
        except Exception:  # noqa: BLE001
            logger.debug("circuit_breaker.redis_unavailable; using in-process fallback")
            self._mark_redis_down()
            return None

    @staticmethod
    def _redis_key(provider_key: str) -> str:
        return f"{REDIS_KEY_PREFIX}{provider_key}"

    async def _load_entry(self, provider_key: str) -> _Entry:
        redis = await self._get_redis()
        if redis is not None:
            try:
                raw = await redis.hgetall(self._redis_key(provider_key))
                if not raw:
                    return _Entry()
                decoded = {
                    (k.decode() if isinstance(k, bytes) else str(k)): (
                        v.decode() if isinstance(v, bytes) else str(v)
                    )
                    for k, v in raw.items()
                }
                return _Entry(
                    state=decoded.get("state", STATE_CLOSED),
                    consecutive_failures=int(decoded.get("consecutive_failures", "0") or 0),
                    total_failures=int(decoded.get("total_failures", "0") or 0),
                    total_opened=int(decoded.get("total_opened", "0") or 0),
                    opened_at=float(decoded.get("opened_at", "0") or 0.0),
                    last_failure_at=float(decoded.get("last_failure_at", "0") or 0.0),
                    last_error=decoded.get("last_error") or None,
                    half_open_in_flight=int(decoded.get("half_open_in_flight", "0") or 0),
                )
            except Exception:  # noqa: BLE001
                self._mark_redis_down()
        return self._local.get(provider_key, _Entry())

    async def _save_entry(
        self, provider_key: str, entry: _Entry, config: BreakerConfig
    ) -> None:
        self._local[provider_key] = entry
        redis = await self._get_redis()
        if redis is not None:
            try:
                key = self._redis_key(provider_key)
                mapping = {
                    "state": entry.state,
                    "consecutive_failures": str(entry.consecutive_failures),
                    "total_failures": str(entry.total_failures),
                    "total_opened": str(entry.total_opened),
                    "opened_at": str(entry.opened_at),
                    "last_failure_at": str(entry.last_failure_at),
                    "last_error": (entry.last_error or "")[:240],
                    "half_open_in_flight": str(entry.half_open_in_flight),
                }
                ttl = max(300, int(config.cooldown_seconds * 10))
                await redis.hset(key, mapping=mapping)
                await redis.expire(key, ttl)
            except Exception:  # noqa: BLE001
                self._mark_redis_down()

    async def _delete_entry(self, provider_key: str) -> None:
        self._local.pop(provider_key, None)
        redis = await self._get_redis()
        if redis is not None:
            try:
                await redis.delete(self._redis_key(provider_key))
            except Exception:  # noqa: BLE001
                self._mark_redis_down()

    def _effective_state(self, entry: _Entry, now: float, config: BreakerConfig) -> tuple[str, float]:
        if entry.state == STATE_OPEN:
            elapsed = max(0.0, now - entry.opened_at)
            if elapsed >= config.cooldown_seconds:
                return STATE_HALF_OPEN, 0.0
            return STATE_OPEN, config.cooldown_seconds - elapsed
        return entry.state, 0.0

    async def allow_request(self, provider_key: str) -> tuple[bool, float, str | None]:
        """Check whether a call to ``provider_key`` is permitted right now.

        Returns ``(allowed, retry_after_seconds, last_error)``.
        When an ``open`` breaker finishes its cooldown, it transitions to
        ``half_open`` and admits up to ``half_open_max_calls`` probe requests.
        """
        config = get_breaker_config()
        if not config.enabled:
            return True, 0.0, None
        now = self._now()
        entry = await self._load_entry(provider_key)
        effective, retry_after = self._effective_state(entry, now, config)

        if effective == STATE_CLOSED:
            return True, 0.0, None

        if effective == STATE_OPEN:
            return False, retry_after, entry.last_error

        # half_open
        if entry.state == STATE_OPEN:
            entry = _Entry(
                state=STATE_HALF_OPEN,
                consecutive_failures=entry.consecutive_failures,
                total_failures=entry.total_failures,
                total_opened=entry.total_opened,
                opened_at=entry.opened_at,
                last_failure_at=entry.last_failure_at,
                last_error=entry.last_error,
                half_open_in_flight=1,
            )
            await self._save_entry(provider_key, entry, config)
            return True, 0.0, entry.last_error

        if entry.half_open_in_flight < config.half_open_max_calls:
            entry.half_open_in_flight += 1
            await self._save_entry(provider_key, entry, config)
            return True, 0.0, entry.last_error

        return False, min(5.0, config.cooldown_seconds), entry.last_error

    async def record_success(self, provider_key: str) -> None:
        """Close the circuit and reset consecutive failure count after a healthy response."""
        config = get_breaker_config()
        if not config.enabled:
            return
        entry = await self._load_entry(provider_key)
        if (
            entry.state == STATE_CLOSED
            and entry.consecutive_failures == 0
            and entry.half_open_in_flight == 0
        ):
            return
        if entry.state != STATE_CLOSED:
            logger.info("circuit_breaker.closed provider=%s", provider_key)
        updated = _Entry(
            state=STATE_CLOSED,
            consecutive_failures=0,
            total_failures=entry.total_failures,
            total_opened=entry.total_opened,
            opened_at=0.0,
            last_failure_at=entry.last_failure_at,
            last_error=None,
            half_open_in_flight=0,
        )
        await self._save_entry(provider_key, updated, config)

    async def record_failure(self, provider_key: str, error: Exception | str) -> str:
        """Record an upstream/transport failure and return the resulting state."""
        config = get_breaker_config()
        if not config.enabled:
            return STATE_CLOSED
        now = self._now()
        entry = await self._load_entry(provider_key)
        was_half_open = entry.state == STATE_HALF_OPEN or (
            entry.state == STATE_OPEN and (now - entry.opened_at) >= config.cooldown_seconds
        )
        consecutive = entry.consecutive_failures + 1
        err_text = (
            f"{type(error).__name__}: {error}" if isinstance(error, Exception) else str(error)
        )[:240]

        if was_half_open or consecutive >= config.failure_threshold:
            new_state = STATE_OPEN
            opened_at = now
            total_opened = entry.total_opened + (1 if entry.state != STATE_OPEN or was_half_open else 0)
            logger.warning(
                "circuit_breaker.opened provider=%s consecutive_failures=%s cooldown_s=%.1f error=%s",
                provider_key,
                consecutive,
                config.cooldown_seconds,
                err_text,
            )
        else:
            new_state = STATE_CLOSED
            opened_at = entry.opened_at
            total_opened = entry.total_opened

        updated = _Entry(
            state=new_state,
            consecutive_failures=consecutive,
            total_failures=entry.total_failures + 1,
            total_opened=total_opened,
            opened_at=opened_at,
            last_failure_at=now,
            last_error=err_text,
            half_open_in_flight=0,
        )
        await self._save_entry(provider_key, updated, config)
        return new_state

    async def release_half_open_on_non_trip_error(self, provider_key: str) -> None:
        """Release a half-open probe slot when a non-provider application error happens."""
        config = get_breaker_config()
        if not config.enabled:
            return
        entry = await self._load_entry(provider_key)
        if entry.state == STATE_HALF_OPEN and entry.half_open_in_flight > 0:
            entry.half_open_in_flight = max(0, entry.half_open_in_flight - 1)
            await self._save_entry(provider_key, entry, config)

    async def get_snapshot(self, provider_key: str) -> dict[str, Any]:
        """Return a JSON-safe status snapshot for one provider."""
        config = get_breaker_config()
        now = self._now()
        entry = await self._load_entry(provider_key)
        effective, retry_after = self._effective_state(entry, now, config)
        return {
            "provider_key": provider_key,
            "state": effective if config.enabled else STATE_CLOSED,
            "consecutive_failures": entry.consecutive_failures,
            "failure_threshold": config.failure_threshold,
            "total_failures": entry.total_failures,
            "total_opened": entry.total_opened,
            "retry_after_seconds": round(retry_after, 1) if config.enabled else 0.0,
            "cooldown_seconds": config.cooldown_seconds,
            "last_error": entry.last_error,
            "half_open_in_flight": entry.half_open_in_flight,
        }

    async def reset(self, provider_key: str) -> dict[str, Any]:
        """Manually reset a provider's circuit back to closed."""
        await self._delete_entry(provider_key)
        return await self.get_snapshot(provider_key)

    def clear_local(self) -> None:
        """Clear all in-memory circuit entries (test helper)."""
        self._local.clear()


_BREAKER = ProviderCircuitBreaker()


def get_circuit_breaker() -> ProviderCircuitBreaker:
    return _BREAKER


def provider_breaker_key(provider_id: int) -> str:
    return f"provider:{provider_id}"


async def snapshot_all_providers(provider_ids: list[int]) -> dict[str, Any]:
    """Return structured circuit-breaker overview for admin provider pages."""
    config = get_breaker_config()
    breaker = get_circuit_breaker()
    items: dict[str, dict[str, Any]] = {}
    open_count = 0
    half_open_count = 0
    for pid in provider_ids:
        snap = await breaker.get_snapshot(provider_breaker_key(pid))
        snap["provider_id"] = pid
        items[str(pid)] = snap
        if snap["state"] == STATE_OPEN:
            open_count += 1
        elif snap["state"] == STATE_HALF_OPEN:
            half_open_count += 1
    return {
        "enabled": config.enabled,
        "backend": breaker.backend,
        "failure_threshold": config.failure_threshold,
        "cooldown_seconds": config.cooldown_seconds,
        "half_open_max_calls": config.half_open_max_calls,
        "open_count": open_count,
        "half_open_count": half_open_count,
        "by_provider_id": items,
    }
