"""Thread-safe sliding-window rate limiter for authentication endpoints."""

from __future__ import annotations

import math
import time
from collections import deque
from threading import Lock


class SlidingWindowRateLimiter:
    """In-memory bounded sliding-window rate limiter keyed by endpoint + client/account."""

    def __init__(self) -> None:
        self._buckets: dict[str, deque[float]] = {}
        self._lock = Lock()

    def check_and_consume(
        self,
        key: str,
        *,
        max_attempts: int,
        window_seconds: int,
    ) -> tuple[bool, int]:
        """Record an attempt and return (allowed, retry_after_seconds)."""
        now = time.monotonic()
        cutoff = now - float(window_seconds)
        with self._lock:
            bucket = self._buckets.setdefault(key, deque())
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= max_attempts:
                retry_after = max(1, math.ceil(bucket[0] + float(window_seconds) - now))
                return False, retry_after
            bucket.append(now)
            return True, 0

    def reset_key(self, key: str) -> None:
        with self._lock:
            self._buckets.pop(key, None)

    def reset_all(self) -> None:
        with self._lock:
            self._buckets.clear()


auth_rate_limiter = SlidingWindowRateLimiter()
