import asyncio
import contextlib
from collections.abc import AsyncIterator, Callable
from datetime import UTC, datetime
from typing import Any

import pytest
from sqlalchemy import select

from app.cases.clock import CityClock
from app.cases.services import Services
from app.city.errors import CityError, CityUnavailable
from app.db import Sessions
from app.ingest.store import store_event
from app.models import Action, BankConnection, Case, EventStatus, InboxEvent, Run, RunStatus, Step
from app.worker import handlers
from app.worker.worker import Worker
from tests.test_store import CITY, event


class FakeCity:
    def __init__(self, inbox: list[dict[str, Any]] | None = None) -> None:
        self.inbox = inbox
        self.failures: list[CityError] = []
        self.connected: list[str] = []

    async def get_inbox(self, run: str, after: int = 0) -> list[dict[str, Any]]:
        if self.inbox is None:
            raise CityError(404, "RUN_NOT_FOUND", "")
        return self.inbox

    async def connect_bank(self, run: str, bank: str, token: str) -> None:
        if self.failures:
            raise self.failures.pop(0)
        self.connected.append(bank)


def joined(n: int, bank: str) -> dict[str, Any]:
    return event(n, "BANK_JOINED", bank=bank, name=bank, token=f"secret-{bank}")


async def store_all(sessions: Sessions, *payloads: dict[str, Any]) -> None:
    for payload in payloads:
        async with sessions.begin() as session:
            await store_event(session, CITY, payload)


@pytest.fixture(autouse=True)
def messages_need_no_work(monkeypatch: pytest.MonkeyPatch) -> None:
    """These tests are about the queue. Case work has its own tests."""
    monkeypatch.setitem(handlers.HANDLERS, "MESSAGE", handlers.note_event)


@contextlib.asynccontextmanager
async def working(sessions: Sessions, city: FakeCity) -> AsyncIterator[Worker]:
    services = Services(sessions, city, None, CityClock(city))  # type: ignore[arg-type]
    worker = Worker(services, CITY, retry_delay=0.01)
    task = asyncio.create_task(worker.run())
    try:
        yield worker
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


async def until(check: Callable[[], Any]) -> None:
    async with asyncio.timeout(5):
        while not await check():
            await asyncio.sleep(0.02)


async def statuses(sessions: Sessions) -> list[str]:
    async with sessions() as session:
        return list(await session.scalars(select(InboxEvent.status).order_by(InboxEvent.n)))


def all_are(sessions: Sessions, status: str, number: int) -> Callable[[], Any]:
    async def check() -> bool:
        return await statuses(sessions) == [status] * number

    return check


async def test_connects_banks_and_forgets_the_tokens(sessions: Sessions) -> None:
    events = [joined(1, "BCB"), joined(2, "NEON")]
    await store_all(sessions, *events)
    async with working(sessions, FakeCity(events)) as _:
        await until(all_are(sessions, EventStatus.DONE, 2))
    async with sessions() as session:
        assert set(await session.scalars(select(BankConnection.bank))) == {"BCB", "NEON"}
        payloads = list(await session.scalars(select(InboxEvent.payload)))
    assert "secret" not in str(payloads)


async def test_a_restart_fetches_missed_events_once(sessions: Sessions) -> None:
    inbox = [joined(1, "BCB"), joined(2, "NEON"), event(3, id="MSG-1")]
    await store_all(sessions, inbox[0])
    for _ in range(2):
        async with working(sessions, FakeCity(inbox)):
            await until(all_are(sessions, EventStatus.DONE, 3))


async def test_a_gap_between_events_is_filled(sessions: Sessions) -> None:
    inbox = [event(n, id=f"MSG-{n}") for n in (1, 2, 3)]
    async with working(sessions, FakeCity(inbox)) as worker:
        await store_all(sessions, inbox[0], inbox[2])
        worker.wake()
        await until(all_are(sessions, EventStatus.DONE, 3))


async def test_a_run_the_city_forgot_is_abandoned(sessions: Sessions) -> None:
    await store_all(sessions, event(1, id="MSG-1"))

    async def abandoned() -> bool:
        async with sessions() as session:
            return await session.scalar(select(Run.status)) == RunStatus.ABANDONED

    async with working(sessions, FakeCity(None)):
        await until(abandoned)


async def test_retries_a_bank_that_is_down_but_not_a_refusal(sessions: Sessions) -> None:
    events = [joined(1, "BCB")]
    await store_all(sessions, *events)
    city = FakeCity(events)
    city.failures = [CityUnavailable(503, "BANK_UNAVAILABLE", "")]
    async with working(sessions, city):
        await until(all_are(sessions, EventStatus.DONE, 1))

    events.append(joined(2, "NEON"))
    await store_all(sessions, events[1])
    city.failures = [CityError(403, "TOKEN_INVALID", "")]

    async def failed() -> bool:
        return await statuses(sessions) == [EventStatus.DONE, EventStatus.FAILED]

    async with working(sessions, city):
        await until(failed)
    async with sessions() as session:
        assert await session.scalar(select(Step.name).where(Step.status == "FAILED"))


async def test_one_case_in_order_and_cases_side_by_side(
    sessions: Sessions, monkeypatch: pytest.MonkeyPatch
) -> None:
    inbox = [
        event(1, id="MSG-1"),
        event(2, id="MSG-2"),
        event(3, "ACTION_RESULT", action_id="A-1", result={}),
    ]
    await store_all(sessions, *inbox)
    async with sessions.begin() as session:
        run_id = await session.scalar(select(Run.id))
        case = Case(
            run_id=run_id, city_case_id="C-1", lane="message:MSG-1", kind="THEFT", bank="BCB",
            customer_id="C-1", opened_at=datetime.now(UTC),
        )  # fmt: skip
        session.add(case)
        await session.flush()
        session.add(
            Action(
                run_id=run_id,
                case_id=case.id,
                type="ASK_CALLER",
                idempotency_key="k",
                city_action_id="A-1",
                request={},
                purpose="k",
                planned_at=datetime.now(UTC),
            )  # fmt: skip
        )

    order: list[str] = []
    other_case_done = asyncio.Event()

    async def slow_first_case(context: Any, run: Run, item: InboxEvent) -> None:
        if item.n == 1:
            await asyncio.wait_for(other_case_done.wait(), 2)  # Hangs unless lanes are parallel
        order.append(f"n{item.n}")
        if item.n == 2:
            other_case_done.set()

    monkeypatch.setattr(handlers, "HANDLERS", dict.fromkeys(("MESSAGE", "ACTION_RESULT"),
                                                            slow_first_case))  # fmt: skip
    async with working(sessions, FakeCity(inbox)):
        await until(all_are(sessions, EventStatus.DONE, 3))
    assert order == ["n2", "n1", "n3"]
