"""Optional Redis, for counters that must survive a restart and be shared between processes.

Redis is never required. Without REDIS_URL, or while Redis can't be reached, `run` returns
None and the caller goes on with the counter it keeps in memory. Postgres stays the only
place for data.
"""

import asyncio
import logging
import os
import time
from collections.abc import Awaitable, Callable

from redis.asyncio import Redis
from redis.exceptions import RedisError

logger = logging.getLogger(__name__)

# A slow Redis must not slow down a freeze, so we give up quickly and leave it for a while.
TIMEOUT_SECONDS = 0.2
PAUSE_SECONDS = 5.0


class RedisStore:
    def __init__(self, url: str) -> None:
        self._url = url
        self._client: Redis | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._paused_until = 0.0

    async def run[T](self, command: Callable[[Redis], Awaitable[T]]) -> T | None:
        if not self._url or time.monotonic() < self._paused_until:
            return None
        # A connection belongs to the event loop that opened it.
        loop = asyncio.get_running_loop()
        if self._client is None or self._loop is not loop:
            self._loop = loop
            self._client = Redis.from_url(
                self._url,
                socket_timeout=TIMEOUT_SECONDS,
                socket_connect_timeout=TIMEOUT_SECONDS,
            )
        try:
            return await command(self._client)
        except (RedisError, OSError) as error:
            self._paused_until = time.monotonic() + PAUSE_SECONDS
            logger.warning("Redis is not reachable (%s). Using memory.", type(error).__name__)
            return None

    async def close(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None


store = RedisStore(os.getenv("REDIS_URL", ""))
