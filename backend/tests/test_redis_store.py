"""Redis is optional. The tests that need a server are skipped without TEST_REDIS_URL."""

import os
import time
from uuid import uuid4

import pytest

from app.city.rate_limit import RateLimiter
from app.portal.auth import MAX_FAILURES, FailureCounter
from app.redis_store import RedisStore

URL = os.getenv("TEST_REDIS_URL", "")
needs_redis = pytest.mark.skipif(not URL, reason="TEST_REDIS_URL is not set")


async def test_works_without_a_reachable_redis() -> None:
    gone = RedisStore("redis://127.0.0.1:1/0")
    limiter = RateLimiter(limit=2, period=0.2, shared=gone)
    failures = FailureCounter(shared=gone)
    key = ("a@example.com", "127.0.0.1")

    started = time.monotonic()
    for _ in range(3):
        await limiter.wait("R-1")
    for _ in range(MAX_FAILURES):
        await failures.add(key)

    assert time.monotonic() - started >= 0.2
    assert await failures.blocked(key)
    await gone.close()


@needs_redis
async def test_two_processes_share_one_request_limit() -> None:
    first, second = RedisStore(URL), RedisStore(URL)
    run = uuid4().hex
    one = RateLimiter(limit=3, period=0.3, shared=first)
    two = RateLimiter(limit=3, period=0.3, shared=second)

    started = time.monotonic()
    for _ in range(3):
        await one.wait(run)
    await two.wait(run)

    assert time.monotonic() - started >= 0.28
    await first.close()
    await second.close()


@needs_redis
async def test_wrong_passwords_are_remembered_after_a_restart() -> None:
    shared = RedisStore(URL)
    key = (f"{uuid4().hex}@example.com", "127.0.0.1")
    before = FailureCounter(shared=shared)
    for _ in range(MAX_FAILURES):
        await before.add(key)

    after = FailureCounter(shared=shared)
    assert await after.blocked(key)
    await after.clear(key)
    assert not await after.blocked(key)
    await shared.close()
