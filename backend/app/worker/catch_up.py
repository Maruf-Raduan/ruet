"""Fetches events we missed, from the city's inbox."""

import logging

from sqlalchemy import func, select

from app.city.client import CityClient
from app.city.errors import CityError
from app.db import Sessions
from app.ingest.store import store_event
from app.models import InboxEvent, Run, RunStatus

logger = logging.getLogger(__name__)


async def open_runs(sessions: Sessions, city_url: str) -> list[Run]:
    async with sessions() as session:
        runs = await session.scalars(
            select(Run).where(
                Run.city_url == city_url, Run.status.in_([RunStatus.JOINING, RunStatus.RUNNING])
            )
        )
        return list(runs)


async def catch_up(sessions: Sessions, city: CityClient, run: Run) -> int:
    """Save every event we don't have yet, and return how many there were.

    We read from the first event, not the last one we have. Comparing old events is how
    store_event notices that this R-1 is a new run and not the one we knew.
    """
    try:
        events = await city.get_inbox(run.city_run_id)
    except CityError as error:
        if error.code != "RUN_NOT_FOUND":
            raise
        async with sessions.begin() as session:
            (await session.get_one(Run, run.id)).status = RunStatus.ABANDONED
        logger.info("Run %s (row %d) is unknown to the city: abandoned", run.city_run_id, run.id)
        return 0

    new = 0
    for payload in events:
        async with sessions.begin() as session:
            new += await store_event(session, run.city_url, payload)
    logger.info("Run %s (row %d): caught up %d events", run.city_run_id, run.id, new)
    return new


async def has_gap(sessions: Sessions, run_id: int) -> bool:
    """Events are numbered from 1, so fewer events than the highest number means one is missing."""
    async with sessions() as session:
        count, highest = (
            await session.execute(
                select(func.count(), func.max(InboxEvent.n)).where(InboxEvent.run_id == run_id)
            )
        ).one()
    return highest is not None and count < highest
