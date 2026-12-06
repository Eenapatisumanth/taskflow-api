"""Token-bucket rate limiting.

Each client gets a bucket holding up to `capacity` tokens that refills at
`capacity / 60` tokens per second. A request spends one token; an empty bucket
means HTTP 429. The in-memory store works for a single instance; for several
instances you would back it with Redis (same algorithm, atomic Lua script).
"""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass

from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware


@dataclass
class Bucket:
    tokens: float
    updated: float


class TokenBucketLimiter:
    def __init__(self, capacity: int, refill_per_sec: float, clock=time.monotonic):
        self.capacity = capacity
        self.refill = refill_per_sec
        self.clock = clock
        self.buckets: dict[str, Bucket] = {}
        self.lock = threading.Lock()

    def allow(self, key: str) -> tuple[bool, float]:
        """Return (allowed, seconds until next token)."""
        now = self.clock()
        with self.lock:
            b = self.buckets.get(key)
            if b is None:
                b = self.buckets[key] = Bucket(tokens=self.capacity, updated=now)
            b.tokens = min(self.capacity, b.tokens + (now - b.updated) * self.refill)
            b.updated = now
            if b.tokens >= 1:
                b.tokens -= 1
                return True, 0.0
            return False, (1 - b.tokens) / self.refill


class RateLimitMiddleware(BaseHTTPMiddleware):
    def __init__(self, app, per_minute: int, login_per_minute: int):
        super().__init__(app)
        self.general = TokenBucketLimiter(per_minute, per_minute / 60)
        self.login = TokenBucketLimiter(login_per_minute, login_per_minute / 60)  # stricter: brute-force defence

    async def dispatch(self, request: Request, call_next):
        client = request.client.host if request.client else "unknown"
        limiter = self.login if request.url.path == "/auth/login" else self.general
        allowed, retry_after = limiter.allow(client)
        if not allowed:
            return JSONResponse({"detail": "Too many requests"}, status_code=429,
                                headers={"Retry-After": str(max(1, round(retry_after)))})
        return await call_next(request)
