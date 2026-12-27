"""Thread-safe in-memory sliding-window rate limiter and failed-attempt lockout."""

from collections import defaultdict, deque
from dataclasses import dataclass
import math
import threading
import time
from typing import Deque, Dict, Optional


@dataclass(frozen=True)
class RateLimitResult:
    allowed: bool
    retry_after: int = 0
    remaining: int = 0


class SlidingWindowRateLimiter:
    """Limits requests per key to max_requests within window_seconds."""

    def __init__(self, max_requests: int, window_seconds: int) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._hits: Dict[str, Deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def _prune(self, bucket: Deque[float], now: float) -> None:
        cutoff = now - self.window_seconds
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()

    def check(self, key: str) -> RateLimitResult:
        now = time.monotonic()
        with self._lock:
            bucket = self._hits[key]
            self._prune(bucket, now)
            if len(bucket) >= self.max_requests:
                retry_after = max(1, math.ceil(self.window_seconds - (now - bucket[0])))
                return RateLimitResult(allowed=False, retry_after=retry_after, remaining=0)
            bucket.append(now)
            return RateLimitResult(
                allowed=True,
                retry_after=0,
                remaining=self.max_requests - len(bucket),
            )

    def reset(self, key: Optional[str] = None) -> None:
        with self._lock:
            if key is None:
                self._hits.clear()
            else:
                self._hits.pop(key, None)


class FailedAttemptTracker:
    """Locks a key for lockout_seconds after max_failures within window_seconds."""

    def __init__(
        self,
        max_failures: int = 5,
        window_seconds: int = 300,
        lockout_seconds: int = 300,
    ) -> None:
        self.max_failures = max_failures
        self.window_seconds = window_seconds
        self.lockout_seconds = lockout_seconds
        self._failures: Dict[str, Deque[float]] = defaultdict(deque)
        self._locked_until: Dict[str, float] = {}
        self._lock = threading.Lock()

    def _prune(self, bucket: Deque[float], now: float) -> None:
        cutoff = now - self.window_seconds
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()

    def is_locked(self, key: str) -> RateLimitResult:
        now = time.monotonic()
        with self._lock:
            until = self._locked_until.get(key)
            if until is not None:
                if now < until:
                    return RateLimitResult(
                        allowed=False,
                        retry_after=max(1, math.ceil(until - now)),
                        remaining=0,
                    )
                del self._locked_until[key]

            bucket = self._failures.get(key)
            if not bucket:
                return RateLimitResult(allowed=True, retry_after=0, remaining=self.max_failures)

            self._prune(bucket, now)
            if not bucket:
                self._failures.pop(key, None)
                return RateLimitResult(allowed=True, retry_after=0, remaining=self.max_failures)

            return RateLimitResult(
                allowed=True,
                retry_after=0,
                remaining=max(0, self.max_failures - len(bucket)),
            )

    def record_failure(self, key: str) -> RateLimitResult:
        now = time.monotonic()
        with self._lock:
            bucket = self._failures[key]
            self._prune(bucket, now)
            bucket.append(now)
            if len(bucket) >= self.max_failures:
                self._locked_until[key] = now + self.lockout_seconds
                bucket.clear()
                return RateLimitResult(
                    allowed=False,
                    retry_after=self.lockout_seconds,
                    remaining=0,
                )
            return RateLimitResult(
                allowed=True,
                retry_after=0,
                remaining=self.max_failures - len(bucket),
            )

    def clear(self, key: str) -> None:
        with self._lock:
            self._failures.pop(key, None)
            self._locked_until.pop(key, None)

    def reset_all(self) -> None:
        with self._lock:
            self._failures.clear()
            self._locked_until.clear()
