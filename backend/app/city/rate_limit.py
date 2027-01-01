"""Keeps us under the city's limit of 10 requests a second for each run."""

import asyncio
import time
from collections import defaultdict, deque


class RateLimiter:
    """Sliding window: at most `limit` requests in any `period` seconds, for each key."""

    def __init__(self, limit: int = 10, period: float = 1.1) -> None:
        # The period is a little over a second, because requests can bunch up on the network.
        self._limit = limit
        self._period = period
        self._sent: dict[str, deque[float]] = defaultdict(deque)
        self._locks: dict[str, asyncio.Lock] = defaultdict(asyncio.Lock)

    async def wait(self, key: str) -> None:
        async with self._locks[key]:
            sent = self._sent[key]
            if len(sent) >= self._limit:
                await asyncio.sleep(max(0.0, sent[0] + self._period - time.monotonic()))
                sent.popleft()
            sent.append(time.monotonic())
