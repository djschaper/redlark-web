"""In-memory rate limits for sign-up, sign-in and email requests (hosted app).

Hits are counted per key (for example ``login-ip:203.0.113.5``) in a sliding window. The counts
live in the app process, which is enough for the single-process server (one uvicorn worker);
a restart clears them.
"""

from __future__ import annotations

import math
import threading
import time
from collections import deque

from fastapi import HTTPException, Request

# (limit, window in seconds)
# Wrong passwords for one email: from one network, then from everywhere together (so someone guessing
# can't lock the real person out of their own phone with a handful of tries).
LOGIN_FAILS_PER_EMAIL_IP = (10, 15 * 60)
LOGIN_FAILS_PER_EMAIL = (100, 15 * 60)
LOGIN_FAILS_PER_IP = (50, 15 * 60)
EMAIL_SENDS_PER_EMAIL = (5, 60 * 60)
EMAIL_SENDS_PER_IP = (20, 60 * 60)
TOKEN_TRIES_PER_IP = (30, 15 * 60)


class RateLimiter:
    def __init__(self, enabled: bool = True, clock=time.monotonic):
        self.enabled = enabled
        self._clock = clock
        self._hits: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def _recent(self, key: str, window: float, now: float) -> deque[float]:
        hits = self._hits.get(key)
        if hits is None:
            return deque()
        while hits and hits[0] <= now - window:
            hits.popleft()
        if not hits:
            del self._hits[key]
        return hits

    def _sweep(self, now: float) -> None:
        # Forget keys with no hit in the last day, so the table doesn't grow forever.
        if len(self._hits) > 10_000:
            for key in [k for k, v in self._hits.items() if not v or v[-1] < now - 86_400]:
                del self._hits[key]

    def check(self, key: str, limit: int, window: float) -> None:
        """Raise 429 if ``key`` already has ``limit`` hits in the window (records nothing)."""
        if not self.enabled:
            return
        with self._lock:
            now = self._clock()
            hits = self._recent(key, window, now)
            if len(hits) >= limit:
                retry = max(1, math.ceil(hits[0] + window - now))
                raise TooManyRequests(retry)

    def record(self, key: str) -> None:
        if not self.enabled:
            return
        with self._lock:
            now = self._clock()
            self._sweep(now)
            self._hits.setdefault(key, deque()).append(now)

    def hit(self, key: str, limit: int, window: float) -> None:
        """Check, then count this attempt."""
        self.check(key, limit, window)
        self.record(key)

    def unrecord(self, key: str) -> None:
        """Take back the latest hit on ``key`` (a try that turned out fine)."""
        with self._lock:
            hits = self._hits.get(key)
            if hits:
                hits.pop()
                if not hits:
                    del self._hits[key]

    def reset(self, key: str) -> None:
        with self._lock:
            self._hits.pop(key, None)


def _wait_text(seconds: int) -> str:
    if seconds < 90:
        return "a minute"
    minutes = math.ceil(seconds / 60)
    return f"{minutes} minutes"


class TooManyRequests(HTTPException):
    def __init__(self, retry_after: int):
        super().__init__(
            429,
            f"Too many tries. Please wait {_wait_text(retry_after)} and try again.",
            headers={"Retry-After": str(retry_after)},
        )


def client_ip(request: Request) -> str:
    """The caller's address. Behind Caddy, uvicorn's --proxy-headers has already put the address from
    X-Forwarded-For here (Caddy replaces any X-Forwarded-For the caller sent)."""
    return request.client.host if request.client else "unknown"
