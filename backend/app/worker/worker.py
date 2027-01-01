"""Works through the inbox: in order within a lane, lanes side by side.

The inbox table is the queue. Memory holds only what is running now, so after a restart
every unfinished event is simply found again.
"""

import asyncio
import logging
from collections import deque
from datetime import UTC, datetime

from sqlalchemy import select

from app.city.client import CityClient
from app.city.errors import CityError, CityOutcomeUnknown, CityUnavailable
from app.db import Sessions
from app.models import EventStatus, InboxEvent, Run, StepStatus
from app.records.recorder import record_step
from app.worker.catch_up import catch_up, has_gap, open_runs
from app.worker.handlers import Context, handler_for
from app.worker.lanes import lane_of

logger = logging.getLogger(__name__)

IDLE_SECONDS = 1.0
MAX_ATTEMPTS = 4

LaneKey = tuple[int, str]


class Worker:
    def __init__(
        self, sessions: Sessions, city: CityClient, city_url: str, retry_delay: float = 1.0
    ) -> None:
        self._sessions = sessions
        self._city = city
        self._city_url = city_url
        self._retry_delay = retry_delay
        self._context = Context(sessions, city)
        self._wake = asyncio.Event()
        self._lanes: dict[LaneKey, deque[InboxEvent]] = {}
        self._tasks: set[asyncio.Task[None]] = set()
        self._taken: set[int] = set()  # Ids of events that are in a lane now
        self._behind: dict[int, Run] = {}  # Runs to compare with the city's inbox

    def wake(self) -> None:
        self._wake.set()

    async def run(self) -> None:
        try:
            await self._find_open_runs()
            while True:
                self._wake.clear()
                try:
                    await self._catch_up_runs()
                    await self._dispatch()
                except Exception:
                    logger.exception("The worker loop failed and will try again")
                    await asyncio.sleep(IDLE_SECONDS)
                try:
                    await asyncio.wait_for(self._wake.wait(), IDLE_SECONDS)
                except TimeoutError:
                    pass
        finally:
            for task in self._tasks:
                task.cancel()
            await asyncio.gather(*self._tasks, return_exceptions=True)

    async def _find_open_runs(self) -> None:
        self._behind = {run.id: run for run in await open_runs(self._sessions, self._city_url)}

    async def _catch_up_runs(self) -> None:
        for run in list(self._behind.values()):
            try:
                await catch_up(self._sessions, self._city, run)
                del self._behind[run.id]
            except CityError as error:
                logger.warning("Can't catch up run %s yet: %s", run.city_run_id, error.code)

    async def _dispatch(self) -> None:
        pending = await self._pending_events()
        for run_id in {event.run_id for event in pending}:
            if run_id not in self._behind and await has_gap(self._sessions, run_id):
                async with self._sessions() as session:
                    self._behind[run_id] = await session.get_one(Run, run_id)
        if self._behind:
            await self._catch_up_runs()
            pending = await self._pending_events()

        for event in pending:
            async with self._sessions() as session:
                lane = (event.run_id, await lane_of(session, event))
            self._taken.add(event.id)
            if lane in self._lanes:
                self._lanes[lane].append(event)
            else:
                self._lanes[lane] = deque([event])
                task = asyncio.create_task(self._work_lane(lane))
                self._tasks.add(task)
                task.add_done_callback(self._tasks.discard)

    async def _pending_events(self) -> list[InboxEvent]:
        async with self._sessions() as session:
            events = await session.scalars(
                select(InboxEvent)
                .where(InboxEvent.status == EventStatus.PENDING)
                .order_by(InboxEvent.run_id, InboxEvent.n)
            )
            return [event for event in events if event.id not in self._taken]

    async def _work_lane(self, lane: LaneKey) -> None:
        queue = self._lanes[lane]
        while queue:
            event = queue.popleft()
            try:
                await self._process(event)
            except Exception:
                # Only the database can fail here. The event stays PENDING and is found again.
                logger.exception("Event %d could not be finished", event.id)
                await asyncio.sleep(self._retry_delay)
            self._taken.discard(event.id)
        del self._lanes[lane]

    async def _process(self, event: InboxEvent) -> None:
        async with self._sessions() as session:
            run = await session.get_one(Run, event.run_id)
        for attempt in range(1, MAX_ATTEMPTS + 1):
            try:
                await handler_for(event.kind)(self._context, run, event)
            except Exception as error:
                logger.exception("%s n=%d failed, attempt %d", event.kind, event.n, attempt)
                if not _worth_retrying(error) or attempt == MAX_ATTEMPTS:
                    await self._finish(event, attempt, error)
                    return
                await asyncio.sleep(self._retry_delay * 2 ** (attempt - 1))
            else:
                await self._finish(event, attempt)
                return

    async def _finish(
        self, event: InboxEvent, attempts: int, error: Exception | None = None
    ) -> None:
        async with self._sessions.begin() as session:
            row = await session.get_one(InboxEvent, event.id)
            row.attempts += attempts
            row.processed_at = datetime.now(UTC)
            row.status = EventStatus.FAILED if error else EventStatus.DONE
            if error:
                row.error = f"{type(error).__name__}: {error}"
                record_step(
                    session, event, module="worker", name="EVENT_FAILED",
                    status=StepStatus.FAILED,
                    summary=f"{event.kind} failed after {attempts} attempts",
                    detail={"n": event.n, "error": row.error},
                )  # fmt: skip


def _worth_retrying(error: Exception) -> bool:
    """A refusal by the city stays a refusal. Anything else may pass."""
    if isinstance(error, CityError):
        return isinstance(error, CityUnavailable | CityOutcomeUnknown)
    return True
