import asyncio
import time
from collections.abc import Callable

import httpx
import pytest

from app.city.client import MAX_ATTEMPTS, CityClient
from app.city.errors import CityError, CityOutcomeUnknown, CityUnavailable
from app.city.rate_limit import RateLimiter
from app.city.schemas import RequestFreeze

FREEZE = RequestFreeze(account_id="NB-1", amount=5, basis="DOC", evidence=["TX-1"])
STARTED = httpx.Response(202, json={"action_id": "A-1", "ready_at": "2027-01-01T23:10:00+06:00"})


def refusal(status: int, code: str, **extra: str) -> httpx.Response:
    return httpx.Response(status, json={"error": code, "message": "", **extra})


class FakeCity:
    def __init__(self, *answers: httpx.Response | Exception) -> None:
        self.answers = list(answers)
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


def client(city: Callable[[httpx.Request], httpx.Response]) -> CityClient:
    return CityClient(
        "http://city", "key", transport=httpx.MockTransport(city), first_retry_delay=0
    )


async def test_503_is_sent_again_with_the_same_key() -> None:
    city = FakeCity(refusal(503, "BANK_UNAVAILABLE"), STARTED)
    started = await client(city).start_action("R-1", "C-1", FREEZE, "key-1")
    assert started.action_id == "A-1"
    assert [r.headers["idempotency-key"] for r in city.requests] == ["key-1", "key-1"]


@pytest.mark.parametrize("answer", [refusal(504, "BANK_TIMEOUT"), httpx.ReadTimeout("late")])
async def test_an_action_without_an_answer_is_never_repeated(
    answer: httpx.Response | Exception,
) -> None:
    city = FakeCity(answer)
    with pytest.raises(CityOutcomeUnknown):
        await client(city).start_action("R-1", "C-1", FREEZE, "key-1")
    assert len(city.requests) == 1


async def test_a_lookup_without_an_answer_is_repeated() -> None:
    city = FakeCity(httpx.ReadTimeout("late"), httpx.Response(200, json={"events": []}))
    assert await client(city).get_inbox("R-1") == []


async def test_gives_up_when_the_bank_stays_down() -> None:
    city = FakeCity(*[refusal(503, "BANK_UNAVAILABLE")] * MAX_ATTEMPTS)
    with pytest.raises(CityUnavailable):
        await client(city).start_action("R-1", "C-1", FREEZE, "key-1")


async def test_a_refusal_is_not_repeated() -> None:
    city = FakeCity(refusal(403, "TOKEN_INVALID"))
    with pytest.raises(CityError, match="TOKEN_INVALID"):
        await client(city).connect_bank("R-1", "BCB", "t")


async def test_open_case_finds_the_case_a_lost_request_opened() -> None:
    city = FakeCity(refusal(504, "BANK_TIMEOUT"), refusal(409, "MESSAGE_IN_CASE", case_id="CASE-7"))
    assert await client(city).open_case("R-1", ["MSG-1"]) == "CASE-7"


async def test_rate_limit_holds_for_each_run_separately() -> None:
    limiter = RateLimiter(limit=3, period=0.2)
    start = time.monotonic()
    await asyncio.gather(*[limiter.wait("R-1") for _ in range(3)], limiter.wait("R-2"))
    assert time.monotonic() - start < 0.1
    await asyncio.gather(*[limiter.wait("R-1") for _ in range(4)])
    assert time.monotonic() - start >= 0.38
