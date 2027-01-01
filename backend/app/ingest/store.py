"""Saves each event once, under the right run row."""

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ingest.events import EventEnvelope, EventKind, payload_hash
from app.models import InboxEvent, Run, RunStatus


async def store_event(session: AsyncSession, city_url: str, payload: dict[str, Any]) -> bool:
    """Save an event and return True, or return False if we already have it."""
    envelope = EventEnvelope.model_validate(payload)
    digest = payload_hash(payload)

    # One event of a run at a time, so two first events can't create two run rows.
    lock_key = func.hashtextextended(f"{city_url}|{envelope.run_id}", 0)
    await session.execute(select(func.pg_advisory_xact_lock(lock_key)))

    run = await _latest_run(session, city_url, envelope.run_id)
    if run is not None:
        saved_hash = await session.scalar(
            select(InboxEvent.payload_hash).where(
                InboxEvent.run_id == run.id, InboxEvent.n == envelope.n
            )
        )
        if saved_hash == digest:
            return False
        if saved_hash is not None or await _ended_before(session, run, envelope.n):
            # Same id and number but another event: the city started counting from R-1 again.
            if run.status != RunStatus.ENDED:
                run.status = RunStatus.ABANDONED
            run = None

    if run is None:
        run = Run(city_url=city_url, city_run_id=envelope.run_id)
        session.add(run)
        await session.flush()

    session.add(
        InboxEvent(
            run_id=run.id,
            n=envelope.n,
            kind=envelope.kind,
            city_time=envelope.at,
            payload=payload,
            payload_hash=digest,
        )
    )
    await session.flush()
    return True


async def _latest_run(session: AsyncSession, city_url: str, city_run_id: str) -> Run | None:
    return await session.scalar(
        select(Run)
        .where(Run.city_url == city_url, Run.city_run_id == city_run_id)
        .order_by(Run.id.desc())
        .limit(1)
    )


async def _ended_before(session: AsyncSession, run: Run, n: int) -> bool:
    """RUN_ENDED is a run's last event, so a later number belongs to another run."""
    last_n = await session.scalar(
        select(InboxEvent.n).where(
            InboxEvent.run_id == run.id, InboxEvent.kind == EventKind.RUN_ENDED
        )
    )
    return last_n is not None and n > last_n
