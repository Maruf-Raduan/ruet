"""Keeps us under the city's limit of 10 requests a second for each run.

The window is kept in memory. With Redis it is kept there too, so that several processes,
or a restarted one, count against the same limit.
"""

import asyncio
import time
from collections import defaultdict, deque
from uuid import uuid4

from app.redis_store import RedisStore, store

# Takes a place in the window and answers 0, or answers how many milliseconds to wait.
# One script, so that two processes can't take the last place. Redis's clock is used.
TAKE_PLACE = """
local now = redis.call('TIME')
local ms = now[1] * 1000 + math.floor(now[2] / 1000)
local limit, period = tonumber(ARGV[1]), tonumber(ARGV[2])
redis.call('ZREMRANGEBYSCORE', KEYS[1], '-inf', ms - period)
if redis.call('ZCARD', KEYS[1]) < limit then
  redis.call('ZADD', KEYS[1], ms, ARGV[3])
  redis.call('PEXPIRE', KEYS[1], period)
  return 0
end
local oldest = redis.call('ZRANGE', KEYS[1], 0, 0, 'WITHSCORES')
return math.max(1, tonumber(oldest[2]) + period - ms)
"""


class RateLimiter:
    """Sliding window: at most `limit` requests in any `period` seconds, for each key."""

    def __init__(self, limit: int = 10, period: float = 1.1, shared: RedisStore = store) -> None:
        # The period is a little over a second, because requests can bunch up on the network.
        self._limit = limit
        self._period = period
        self._shared = shared
        self._sent: dict[str, deque[float]] = defaultdict(deque)
        self._locks: dict[str, asyncio.Lock] = defaultdict(asyncio.Lock)

    async def wait(self, key: str) -> None:
        async with self._locks[key]:
            sent = self._sent[key]
            if len(sent) >= self._limit:
                await asyncio.sleep(max(0.0, sent[0] + self._period - time.monotonic()))
                sent.popleft()
            await self._wait_for_shared(key)
            sent.append(time.monotonic())

    async def _wait_for_shared(self, key: str) -> None:
        arguments = (self._limit, int(self._period * 1000))
        while wait_ms := await self._shared.run(
            lambda redis: redis.eval(TAKE_PLACE, 1, f"city-limit:{key}", *arguments, uuid4().hex)
        ):
            await asyncio.sleep(wait_ms / 1000)
