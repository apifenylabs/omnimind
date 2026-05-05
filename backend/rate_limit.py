"""OmniMind — Rate limiter (token bucket, per user_id)."""

import time
from collections import defaultdict

from .config import RATE_LIMIT_PER_SEC


class TokenBucket:
    """Per-user token bucket rate limiter."""

    def __init__(self, rate: int = RATE_LIMIT_PER_SEC):
        self.rate = rate
        self.buckets: dict[str, tuple[float, int]] = {}  # user_id -> (last_check, tokens)

    def check(self, user_id: str) -> bool:
        """Check if request is allowed. Returns False if rate limited."""
        now = time.monotonic()
        if user_id not in self.buckets:
            self.buckets[user_id] = (now, self.rate - 1)
            return True

        last_check, tokens = self.buckets[user_id]
        elapsed = now - last_check
        tokens = min(self.rate, tokens + elapsed * self.rate)
        if tokens < 1:
            return False

        self.buckets[user_id] = (now, tokens - 1)
        return True


rate_limiter = TokenBucket()


def reset_rate_limiter():
    """Clear all rate limit buckets. Used by tests."""
    rate_limiter.buckets.clear()
