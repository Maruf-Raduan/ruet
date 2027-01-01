import asyncio
from typing import Any

from sqlalchemy import func, select

from app.db import Sessions
from app.ingest.store import store_event
from app.models import InboxEvent, Run, RunStatus

CITY = "http://city"


def event(n: int, kind: str = "MESSAGE", run_id: str = "R-1", **extra: Any) -> dict[str, Any]:
    return {"run_id": run_id, "n": n, "kind": kind, "at": "2027-01-01T23:10:00+06:00", **extra}


async def store(sessions: Sessions, payload: dict[str, Any], city: str = CITY) -> bool:
    async with sessions.begin() as session:
        return await store_event(session, city, payload)


async def count(sessions: Sessions, table: type) -> int:
    async with sessions() as session:
        return await session.scalar(select(func.count()).select_from(table)) or 0


async def test_a_repeated_event_is_stored_once(sessions: Sessions) -> None:
    results = await asyncio.gather(*[store(sessions, event(1)) for _ in range(5)])
    assert sorted(results) == [False] * 4 + [True]
    assert (await count(sessions, InboxEvent), await count(sessions, Run)) == (1, 1)


async def test_a_reused_run_id_gets_its_own_row(sessions: Sessions) -> None:
    await store(sessions, event(1, "BANK_JOINED", token="old"))
    await store(sessions, event(2, text="old"))
    await store(sessions, event(1, "BANK_JOINED", token="new"))
    await store(sessions, event(2, text="new"))
    async with sessions() as session:
        runs = list(await session.scalars(select(Run).order_by(Run.id)))
    assert [run.status for run in runs] == [RunStatus.ABANDONED, RunStatus.JOINING]
    assert await count(sessions, InboxEvent) == 4


async def test_an_event_after_the_end_belongs_to_a_new_run(sessions: Sessions) -> None:
    await store(sessions, event(1, "RUN_ENDED"))
    await store(sessions, event(2))
    assert await count(sessions, Run) == 2


async def test_two_runs_and_two_cities_stay_apart(sessions: Sessions) -> None:
    await store(sessions, event(1))
    await store(sessions, event(1, run_id="R-2"))
    await store(sessions, event(1), city="http://evaluator")
    assert await count(sessions, Run) == 3
