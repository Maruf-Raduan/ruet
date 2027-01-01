"""What to do for each kind of event. A handler can run twice, so it must be repeatable."""

from collections.abc import Awaitable, Callable
from datetime import datetime

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert

from app.cases.advance import advance, advance_freeze_owners
from app.cases.intake import receive_message
from app.cases.results import save_caller_update, save_result
from app.cases.services import Services
from app.city.schemas import Document
from app.ingest.events import EventKind
from app.models import Action, BankConnection, Freeze, InboxEvent, Run, RunStatus
from app.records.recorder import Scope, record_step
from app.rules.library import save_document

Handler = Callable[[Services, Run, InboxEvent], Awaitable[None]]


async def connect_bank(context: Services, run: Run, event: InboxEvent) -> None:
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
            session, Scope.of(event), module="bank_connection", name="BANK_CONNECTED",
            summary=f"{name} connected", detail={"bank": bank},
        )  # fmt: skip


async def start_run(context: Services, run: Run, event: InboxEvent) -> None:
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
            session, Scope.of(event), module="run", name="RUN_STARTED",
            summary="All banks are connected and the clock is running",
            detail={key: payload[key] for key in ("starts_at", "ends_at", "seconds_per_minute")},
        )  # fmt: skip


async def end_run(context: Services, run: Run, event: InboxEvent) -> None:
    async with context.sessions.begin() as session:
        await session.execute(update(Run).where(Run.id == run.id).values(status=RunStatus.ENDED))
        record_step(
            session, Scope.of(event), module="run", name="RUN_ENDED", summary="The run is over"
        )


async def note_event(context: Services, run: Run, event: InboxEvent) -> None:
    """Kinds we don't know: say honestly that nothing was done."""
    async with context.sessions.begin() as session:
        record_step(
            session, Scope.of(event), module="worker", name="EVENT_NOT_HANDLED",
            summary=f"{event.kind} was saved. Nothing handles it yet", detail={"n": event.n},
        )  # fmt: skip


async def take_result(context: Services, run: Run, event: InboxEvent) -> None:
    await advance(context, await save_result(context, run, event), event.id)


async def take_caller_update(context: Services, run: Run, event: InboxEvent) -> None:
    case_id = await save_caller_update(context, run, event)
    if case_id is None:
        await note_event(context, run, event)
        return
    await advance(context, case_id, event.id)


async def see_transfer(context: Services, run: Run, event: InboxEvent) -> None:
    """Money moved on a watched account: trace again at once."""
    transfer = event.payload["transfer"]
    async with context.sessions.begin() as session:
        case_id = await session.scalar(
            select(Action.case_id).where(
                Action.run_id == run.id, Action.city_action_id == event.payload["action_id"]
            )
        )
        direction = "out of" if transfer.get("dir") == "OUT" else "on"
        record_step(
            session, Scope.of(event, case_id), module="trace", name="TRANSFER_SEEN",
            summary=f"{transfer['amount']} Tk moved {direction} {event.payload['account_id']}",
            detail={"ref": transfer["ref"]},
        )  # fmt: skip
    if case_id is not None:
        await advance(context, case_id, event.id)


async def see_lapse(context: Services, run: Run, event: InboxEvent) -> None:
    payload = event.payload
    async with context.sessions.begin() as session:
        freeze = await session.scalar(
            select(Freeze).where(Freeze.run_id == run.id, Freeze.freeze_id == payload["freeze_id"])
        )
        case_id = freeze.case_id if freeze else None
        summary = f"{payload['freeze_id']} on {payload['account_id']} ended unconfirmed"
        if freeze and freeze.expires_at and event.city_time < freeze.expires_at:
            # Believe the API over the document, and say so.
            lasted = (event.city_time - freeze.made_at).total_seconds() / 60
            promised = (freeze.expires_at - freeze.made_at).total_seconds() / 60
            summary += f" after {lasted:.0f} minutes. {freeze.basis} says {promised:.0f}"
        record_step(
            session, Scope.of(event, case_id), module="actions", name="FREEZE_LAPSED",
            summary=summary,
        )  # fmt: skip
    if case_id is not None:
        await advance(context, case_id, event.id)


async def change_rule(context: Services, run: Run, event: InboxEvent) -> None:
    """Read the new document for this run only, then look again at every freeze."""
    payload = event.payload
    document = Document.model_validate(payload["document"])
    pdf = None
    if document.attachment:
        pdf = await context.city.download_document(document.id)
    await save_document(
        context.sessions, context.llm, document, pdf,
        run_id=run.id, withdraws=payload["withdrawn"],
    )  # fmt: skip
    async with context.sessions.begin() as session:
        under_review = payload["freezes_under_review"]
        record_step(
            session, Scope.of(event), module="rules", name="RULE_CHANGED",
            summary=f"{document.id} replaces {payload['withdrawn']}. "
            f"{len(under_review)} of our freezes must be confirmed again",
            detail={"bank": payload["bank"], "freezes": under_review},
        )  # fmt: skip
    await advance_freeze_owners(context, run.id, event.id)


HANDLERS: dict[str, Handler] = {
    EventKind.BANK_JOINED: connect_bank,
    EventKind.RUN_STARTED: start_run,
    EventKind.RUN_ENDED: end_run,
    EventKind.MESSAGE: receive_message,
    EventKind.ACTION_RESULT: take_result,
    EventKind.CALLER_UPDATE: take_caller_update,
    EventKind.TRANSFER_SEEN: see_transfer,
    EventKind.FREEZE_LAPSED: see_lapse,
    EventKind.RULE_CHANGE: change_rule,
}


def handler_for(kind: str) -> Handler:
    return HANDLERS.get(kind, note_event)
