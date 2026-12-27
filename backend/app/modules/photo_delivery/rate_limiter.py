from __future__ import annotations

import threading
import time
from collections import deque

from app.core.errors import RateLimitExceededError


class SlidingWindowRateLimiter:
    """Thread-safe in-memory sliding-window rate limiter for public portal endpoints."""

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
