from __future__ import annotations

import contextlib
import logging
import threading
import time
from collections import deque
from collections.abc import Iterator
from typing import Any, Protocol
from uuid import uuid4

import redis
from redis.exceptions import RedisError

from app.core.config import Settings
from app.core.errors import (
    CoordinationBackendError,
    RateLimitExceededError,
    ZipExportConcurrencyError,
)

logger = logging.getLogger(__name__)

# Atomic sliding-window rate limiter script:
# KEYS[1] = rate limit ZSET key
# ARGV[1] = now_ms
# ARGV[2] = window_ms
# ARGV[3] = limit
# ARGV[4] = unique member id
_SLIDING_WINDOW_LUA = """
local key = KEYS[1]
local now_ms = tonumber(ARGV[1])
local window_ms = tonumber(ARGV[2])
local limit = tonumber(ARGV[3])
local member = ARGV[4]

redis.call('ZREMRANGEBYSCORE', key, '-inf', now_ms - window_ms)
local current = redis.call('ZCARD', key)
if current >= limit then
    return 0
end
redis.call('ZADD', key, now_ms, member)
redis.call('PEXPIRE', key, window_ms + 1000)
return 1
"""

# Atomic distributed concurrency lease script with TTL expiry (crash-safe):
# KEYS[1] = active leases ZSET key (score = expires_at_ms, member = lease_id)
# ARGV[1] = now_ms
# ARGV[2] = expires_at_ms
# ARGV[3] = max_concurrent
# ARGV[4] = lease_id
# ARGV[5] = key_ttl_ms
_ACQUIRE_LEASE_LUA = """
local key = KEYS[1]
local now_ms = tonumber(ARGV[1])
local expires_at_ms = tonumber(ARGV[2])
local max_concurrent = tonumber(ARGV[3])
local lease_id = ARGV[4]
local key_ttl_ms = tonumber(ARGV[5])

redis.call('ZREMRANGEBYSCORE', key, '-inf', now_ms)
local active = redis.call('ZCARD', key)
if active >= max_concurrent then
    return 0
end
redis.call('ZADD', key, expires_at_ms, lease_id)
redis.call('PEXPIRE', key, key_ttl_ms)
return 1
"""

_COUNT_ACTIVE_LEASES_LUA = """
local key = KEYS[1]
local now_ms = tonumber(ARGV[1])
redis.call('ZREMRANGEBYSCORE', key, '-inf', now_ms)
return redis.call('ZCARD', key)
"""


class RateLimiterProtocol(Protocol):
    def check_and_consume(
        self,
        key: str,
        *,
        limit: int,
        fail_closed: bool = True,
    ) -> None: ...


class ZipLeaseLimiterProtocol(Protocol):
    @contextlib.contextmanager
    def acquire_slot(self, *, ttl_seconds: int | None = None) -> Iterator[None]: ...

    def active_lease_count(self) -> int: ...


class LocalSlidingWindowRateLimiter:
    """Single-process in-memory sliding-window rate limiter (dev/test default)."""

    def __init__(self, *, window_seconds: float = 60.0) -> None:
        self._window_seconds = window_seconds
        self._lock = threading.Lock()
        self._buckets: dict[str, deque[float]] = {}

    def check_and_consume(
        self,
        key: str,
        *,
        limit: int,
        fail_closed: bool = True,
    ) -> None:
        _ = fail_closed
        now = time.monotonic()
        cutoff = now - self._window_seconds
        with self._lock:
            bucket = self._buckets.setdefault(key, deque())
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= limit:
                raise RateLimitExceededError(
                    "Rate limit exceeded for photo portal access. Please retry shortly."
                )
            bucket.append(now)


class LocalZipLeaseLimiter:
    """Single-process bounded concurrency semaphore (dev/test fallback)."""

    def __init__(self, max_concurrent_jobs: int) -> None:
        self._max = max(1, max_concurrent_jobs)
        self._semaphore = threading.BoundedSemaphore(self._max)
        self._lock = threading.Lock()
        self._active = 0

    @contextlib.contextmanager
    def acquire_slot(self, *, ttl_seconds: int | None = None) -> Iterator[None]:
        _ = ttl_seconds
        acquired = self._semaphore.acquire(blocking=False)
        if not acquired:
            raise ZipExportConcurrencyError()
        with self._lock:
            self._active += 1
        try:
            yield
        finally:
            with self._lock:
                self._active = max(0, self._active - 1)
            self._semaphore.release()

    def active_lease_count(self) -> int:
        with self._lock:
            return self._active


class RedisCoordinationClient:
    """Bounded synchronous Redis client wrapper supporting TLS and health probes."""

    def __init__(self, settings: Settings) -> None:
        raw_url = settings.redis_url.get_secret_value() if settings.redis_url else ""
        if not raw_url.strip():
            raise RuntimeError("REDIS_URL must be configured when REDIS_ENABLED=true.")
        if settings.redis_tls_enabled and raw_url.startswith("redis://"):
            raw_url = raw_url.replace("redis://", "rediss://", 1)

        self._key_prefix = settings.redis_key_prefix.strip(":") or "studioflow"
        self._client: Any = redis.Redis.from_url(
            raw_url,
            socket_connect_timeout=settings.redis_connect_timeout_seconds,
            socket_timeout=settings.redis_operation_timeout_seconds,
            decode_responses=True,
            health_check_interval=30,
        )

    @property
    def client(self) -> Any:
        return self._client

    @property
    def key_prefix(self) -> str:
        return self._key_prefix

    def prefixed_key(self, *parts: str) -> str:
        cleaned = [p.strip(":") for p in parts if p]
        return ":".join([self._key_prefix, *cleaned])

    def health_check(self) -> tuple[bool, str]:
        try:
            ok = bool(self._client.ping())
            return (True, "redis_reachable") if ok else (False, "redis_ping_failed")
        except RedisError:
            return False, "redis_unreachable"

    def close(self) -> None:
        with contextlib.suppress(Exception):
            self._client.close()


class RedisSlidingWindowRateLimiter:
    """Multi-worker atomic Redis sliding-window rate limiter using Lua scripting.

    Keys must contain only opaque/hashed identifiers (never raw tokens or PII).
    """

    def __init__(
        self,
        coordination: RedisCoordinationClient,
        *,
        window_seconds: float = 60.0,
        fallback_limiter: LocalSlidingWindowRateLimiter | None = None,
        on_redis_error: Any | None = None,
    ) -> None:
        self._coord = coordination
        self._window_ms = max(1000, int(window_seconds * 1000))
        self._fallback = fallback_limiter or LocalSlidingWindowRateLimiter(
            window_seconds=window_seconds
        )
        self._on_redis_error = on_redis_error
        self._script = self._coord.client.register_script(_SLIDING_WINDOW_LUA)

    def check_and_consume(
        self,
        key: str,
        *,
        limit: int,
        fail_closed: bool = True,
    ) -> None:
        redis_key = self._coord.prefixed_key("rl", key)
        now_ms = int(time.time() * 1000)
        member = f"{now_ms}:{uuid4().hex[:12]}"
        try:
            allowed = int(
                self._script(
                    keys=[redis_key],
                    args=[now_ms, self._window_ms, int(limit), member],
                )
            )
        except RedisError as exc:
            if callable(self._on_redis_error):
                self._on_redis_error()
            logger.warning("Redis rate limiter unavailable (fail_closed=%s).", fail_closed)
            if fail_closed:
                raise CoordinationBackendError(
                    "Distributed coordination backend is temporarily unavailable."
                ) from exc
            self._fallback.check_and_consume(key, limit=limit, fail_closed=False)
            return

        if allowed != 1:
            raise RateLimitExceededError(
                "Rate limit exceeded for photo portal access. Please retry shortly."
            )


class RedisZipLeaseLimiter:
    """Distributed, TTL-backed ZIP export concurrency limiter safe against worker crashes.

    Leases are stored in a Redis sorted set keyed by expiration timestamp in ms.
    If a worker dies mid-export, expired leases are automatically evicted on the next
    acquire or probe so permits can never leak permanently.
    """

    def __init__(
        self,
        coordination: RedisCoordinationClient,
        *,
        max_concurrent_jobs: int,
        default_ttl_seconds: int = 60,
        on_redis_error: Any | None = None,
    ) -> None:
        self._coord = coordination
        self._max = max(1, max_concurrent_jobs)
        self._default_ttl_seconds = max(5, default_ttl_seconds)
        self._on_redis_error = on_redis_error
        self._lease_key = self._coord.prefixed_key("zip", "leases")
        self._acquire_script = self._coord.client.register_script(_ACQUIRE_LEASE_LUA)
        self._count_script = self._coord.client.register_script(_COUNT_ACTIVE_LEASES_LUA)

    def acquire_lease(self, *, ttl_seconds: int | None = None) -> str:
        ttl_s = max(1, ttl_seconds if ttl_seconds is not None else self._default_ttl_seconds)
        now_ms = int(time.time() * 1000)
        ttl_ms = int(ttl_s * 1000)
        expires_at_ms = now_ms + ttl_ms
        lease_id = uuid4().hex
        try:
            acquired = int(
                self._acquire_script(
                    keys=[self._lease_key],
                    args=[now_ms, expires_at_ms, self._max, lease_id, ttl_ms * 2],
                )
            )
        except RedisError as exc:
            if callable(self._on_redis_error):
                self._on_redis_error()
            raise CoordinationBackendError(
                "Distributed ZIP export coordination backend is unavailable."
            ) from exc

        if acquired != 1:
            raise ZipExportConcurrencyError()
        return lease_id

    def release_lease(self, lease_id: str) -> None:
        try:
            self._coord.client.zrem(self._lease_key, lease_id)
        except RedisError:
            # TTL guarantees eventual cleanup even if release encounters transient Redis error.
            if callable(self._on_redis_error):
                self._on_redis_error()

    def active_lease_count(self) -> int:
        now_ms = int(time.time() * 1000)
        try:
            return int(self._count_script(keys=[self._lease_key], args=[now_ms]))
        except RedisError:
            return -1

    @contextlib.contextmanager
    def acquire_slot(self, *, ttl_seconds: int | None = None) -> Iterator[None]:
        lease_id = self.acquire_lease(ttl_seconds=ttl_seconds)
        try:
            yield
        finally:
            self.release_lease(lease_id)


def build_coordination_components(
    settings: Settings,
    *,
    on_redis_error: Any | None = None,
) -> tuple[RedisCoordinationClient | None, RateLimiterProtocol, ZipLeaseLimiterProtocol]:
    """Build either Redis-backed multi-worker coordination or single-worker local fallbacks."""
    if not settings.redis_enabled:
        return (
            None,
            LocalSlidingWindowRateLimiter(window_seconds=60.0),
            LocalZipLeaseLimiter(settings.photo_zip_max_concurrent_jobs),
        )

    coord = RedisCoordinationClient(settings)
    rate_limiter = RedisSlidingWindowRateLimiter(
        coord,
        window_seconds=60.0,
        on_redis_error=on_redis_error,
    )
    zip_limiter = RedisZipLeaseLimiter(
        coord,
        max_concurrent_jobs=settings.photo_zip_max_concurrent_jobs,
        default_ttl_seconds=settings.photo_zip_lease_ttl_seconds,
        on_redis_error=on_redis_error,
    )
    return coord, rate_limiter, zip_limiter
