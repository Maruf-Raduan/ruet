"""What to do for each kind of event. A handler can run twice, so it must be repeatable."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import update
from sqlalchemy.dialects.postgresql import insert

from app.city.client import CityClient
from app.db import Sessions
from app.ingest.events import EventKind
from app.models import BankConnection, InboxEvent, Run, RunStatus
from app.records.recorder import record_step


@dataclass(frozen=True)
class Context:
    sessions: Sessions
    city: CityClient


Handler = Callable[[Context, Run, InboxEvent], Awaitable[None]]


async def connect_bank(context: Context, run: Run, event: InboxEvent) -> None:
    bank, name = event.payload["bank"], event.payload["name"]
    await context.city.connect_bank(run.city_run_id, bank, event.payload["token"])

    async with context.sessions.begin() as session:
        await session.execute(
            insert(BankConnection)
            .values(run_id=run.id, bank=bank, name=name)
            .on_conflict_do_nothing()
        )
        # The token has done its job, so we don't keep the secret.
        await session.execute(
            update(InboxEvent)
            .where(InboxEvent.id == event.id)
            .values(payload={**event.payload, "token": None})
        )
        record_step(
            session, event, module="bank_connection", name="BANK_CONNECTED",
            summary=f"{name} connected", detail={"bank": bank},
        )  # fmt: skip


async def start_run(context: Context, run: Run, event: InboxEvent) -> None:
    payload = event.payload
    async with context.sessions.begin() as session:
        await session.execute(
            update(Run)
            .where(Run.id == run.id)
            .values(
                status=RunStatus.RUNNING,
                starts_at=datetime.fromisoformat(payload["starts_at"]),
                ends_at=datetime.fromisoformat(payload["ends_at"]),
                seconds_per_minute=payload["seconds_per_minute"],
            )
        )
        record_step(
            session, event, module="run", name="RUN_STARTED",
            summary="All banks are connected and the clock is running",
            detail={key: payload[key] for key in ("starts_at", "ends_at", "seconds_per_minute")},
        )  # fmt: skip


async def end_run(context: Context, run: Run, event: InboxEvent) -> None:
    async with context.sessions.begin() as session:
        await session.execute(update(Run).where(Run.id == run.id).values(status=RunStatus.ENDED))
        record_step(session, event, module="run", name="RUN_ENDED", summary="The run is over")


async def note_event(context: Context, run: Run, event: InboxEvent) -> None:
    """Kinds that have no logic yet: say honestly that nothing was done."""
    async with context.sessions.begin() as session:
        record_step(
            session, event, module="worker", name="EVENT_NOT_HANDLED",
            summary=f"{event.kind} was saved. Nothing handles it yet", detail={"n": event.n},
        )  # fmt: skip


HANDLERS: dict[str, Handler] = {
    EventKind.BANK_JOINED: connect_bank,
    EventKind.RUN_STARTED: start_run,
    EventKind.RUN_ENDED: end_run,
}


def handler_for(kind: str) -> Handler:
    return HANDLERS.get(kind, note_event)
