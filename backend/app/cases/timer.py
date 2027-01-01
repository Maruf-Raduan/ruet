"""Advances open cases as city time passes, also when no event arrives."""

import asyncio
import logging

from sqlalchemy import select

from app.cases.advance import advance
from app.cases.closing import MARGIN_MINUTES
from app.cases.services import Services
from app.models import Case, CaseStatus, Run, RunStatus

logger = logging.getLogger(__name__)

LOOK_EVERY_SECONDS = 1.0


class CaseTimer:
    def __init__(self, services: Services) -> None:
        self._services = services
        self._running: dict[int, asyncio.Task[None]] = {}

    async def run(self) -> None:
        try:
            while True:
                try:
                    await self._start_due_cases()
                except Exception:
                    logger.exception("The case timer failed and will try again")
                await asyncio.sleep(LOOK_EVERY_SECONDS)
        finally:
            for task in self._running.values():
                task.cancel()
            await asyncio.gather(*self._running.values(), return_exceptions=True)

    async def _start_due_cases(self) -> None:
        async with self._services.sessions() as session:
            rows = (
                await session.execute(
                    select(Case, Run)
                    .join(Run, Run.id == Case.run_id)
                    .where(Case.status == CaseStatus.OPEN, Run.status == RunStatus.RUNNING)
                )
            ).all()
        for case, run in rows:
            if case.id in self._running or case.next_check_at is None:
                continue
            now = await self._services.clock.now(run)
            minutes_left = (run.ends_at - now).total_seconds() / 60 if run.ends_at else 99
            if now >= case.next_check_at or minutes_left <= MARGIN_MINUTES:
                self._running[case.id] = asyncio.create_task(self._advance(case.id))

    async def _advance(self, case_id: int) -> None:
        try:
            await advance(self._services, case_id)
        except Exception:
            logger.exception("The timer could not advance case %d", case_id)
            await asyncio.sleep(LOOK_EVERY_SECONDS)
        finally:
            del self._running[case_id]
