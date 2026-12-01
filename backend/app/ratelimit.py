"""Token bucket per key (session id, falling back to client IP)."""
from __future__ import annotations

import time
from dataclasses import dataclass


@dataclass
class Bucket:
    tokens: float
    updated: float


class TokenBucketLimiter:
    def __init__(self, capacity: int, refill_per_s: float):
        self.capacity = capacity
        self.refill = refill_per_s
        self._b: dict[str, Bucket] = {}

    def take(self, key: str) -> tuple[bool, float]:
        """Returns (allowed, retry_after_seconds)."""
        now = time.monotonic()
        b = self._b.get(key)
        if b is None:
            b = self._b[key] = Bucket(self.capacity, now)
        b.tokens = min(self.capacity, b.tokens + (now - b.updated) * self.refill)
        b.updated = now
        if b.tokens >= 1:
            b.tokens -= 1
            return True, 0.0
        return False, (1 - b.tokens) / self.refill if self.refill else 60.0
