"""Takes in a new message: understand it, then open a case, join one, or just reply."""

import asyncio
from typing import Any

from sqlalchemy import select, update

from app.cases.advance import advance
from app.cases.closing import CaseResult, close_case
from app.cases.matching import find_same_theft
from app.cases.questions import answer_message
from app.cases.services import Services
from app.cases.work import CaseWork
from app.llm.types import Link, LlmFailure
from app.models import (
    Case,
    CaseKind,
    CaseMessage,
    CaseStatus,
    InboxEvent,
    LlmCall,
    Message,
    Run,
)
from app.records.recorder import Scope, record_step
from app.understand.reader import read_files, read_message, without_model
from app.worker.lanes import message_lane

NEEDS_NO_SECOND_LOOK = ("THEFT_REPORT", "TRADE_DISPUTE", "ACCOUNT_INFO_REQUEST")
CASE_KINDS = {
    "THEFT_REPORT": CaseKind.THEFT,
    "TRADE_DISPUTE": CaseKind.THEFT,
    "RELEASE_REQUEST": CaseKind.RELEASE,
}


async def receive_message(services: Services, run: Run, event: InboxEvent) -> None:
    message = await _understand(services, run, event)
    if message.reply is not None:
        return
    kind = CASE_KINDS.get(message.understanding["intent"])
    if message.case_id is None and kind is None:
        await answer_message(services, run, message, event.id)
        return
    if message.case_id is None:
        assert kind is not None
        async with services.matching_locks[run.id]:
            duplicate = await _place(services, run, message, kind, event)
        if duplicate:
            await _close_duplicate(services, message, event.id)
            return
    assert message.case_id is not None
    await advance(services, message.case_id, event.id)


async def _understand(services: Services, run: Run, event: InboxEvent) -> Message:
    payload = event.payload
    async with services.sessions() as session:
        saved = await session.scalar(
            select(Message).where(Message.run_id == run.id, Message.message_id == payload["id"])
        )
    if saved:
        return saved
    link = Link(run_id=run.id, message_id=payload["id"])
    attachments: list[dict[str, Any]] = payload["attachments"]
    understanding, files = await asyncio.gather(
        read_message(services.llm, payload["text"], payload["transfer_ref"], link),
        read_files(services.llm, services.city, run.city_run_id, attachments, link),
    )
    is_read = not isinstance(understanding, LlmFailure)
    if isinstance(understanding, LlmFailure):
        understanding = without_model(payload["transfer_ref"], bool(attachments))
    if payload["transfer_ref"] and understanding.intent not in NEEDS_NO_SECOND_LOOK:
        # A customer who picks a payment in the app writes about that payment. A model can
        # misread a word, and then a theft would be missed.
        understanding.unclear.append(f"Read as {understanding.intent}, but a payment was chosen")
        understanding.intent = "THEFT_REPORT"
    message = Message(
        run_id=run.id, message_id=payload["id"], bank=payload["bank"],
        customer=payload["customer"], text=payload["text"],
        transfer_ref=payload["transfer_ref"], 
        understanding={**understanding.model_dump(), "is_read": is_read},
        files=files, city_time=event.city_time,
    )  # fmt: skip
    async with services.sessions.begin() as session:
        session.add(message)
        record_step(
            session, Scope.of(event), module="understand", name="MESSAGE_UNDERSTOOD",
            summary=f"{message.message_id}: {understanding.intent}. {understanding.summary}",
            detail={**understanding.model_dump(), "files": files},
        )  # fmt: skip
    return message


async def _place(
    services: Services, run: Run, message: Message, kind: CaseKind, event: InboxEvent
) -> bool:
    """Put the message into a case. True if a closed case already covered it."""
    async with services.sessions() as session:
        same = await find_same_theft(session, message) if kind is CaseKind.THEFT else None
    joins = same is not None and same.status == CaseStatus.OPEN
    if joins:
        assert same is not None
        await services.city.add_message(run.city_run_id, same.city_case_id, message.message_id)
        city_case_id = same.city_case_id
    else:
        city_case_id = await services.city.open_case(run.city_run_id, [message.message_id])

    async with services.sessions.begin() as session:
        case = same if joins else None
        if case is None:
            case = Case(
                run_id=run.id, city_case_id=city_case_id, kind=kind,
                lane=message_lane(message.message_id), bank=message.bank,
                customer_id=message.customer["id"], opened_at=event.city_time,
                is_urgent=kind is CaseKind.THEFT, reported_refs=[],
            )  # fmt: skip
            session.add(case)
            await session.flush()
        session.add(CaseMessage(run_id=run.id, case_id=case.id, message_id=message.message_id))
        message.case_id = case.id
        await session.merge(message)
        await session.execute(
            update(LlmCall)
            .where(LlmCall.run_id == run.id, LlmCall.message_id == message.message_id)
            .values(case_id=case.id)
        )
        summary = f"{message.message_id} joins {city_case_id}, the same theft" if joins else (
            f"{city_case_id} opened for {message.message_id}"
        )  # fmt: skip
        record_step(
            session, Scope.of(event, case.id), module="case",
            name="MESSAGE_JOINED" if joins else "CASE_OPENED", summary=summary,
        )  # fmt: skip
    return same is not None and not joins


async def _close_duplicate(services: Services, message: Message, event_id: int) -> None:
    assert message.case_id is not None
    async with services.case_locks[message.case_id]:
        work = await CaseWork.load(services, message.case_id, event_id)
        if work.case.status == CaseStatus.OPEN:
            is_owner = message.understanding["whose_money"] == "OWN"
            result = CaseResult(
                "DUPLICATE", "A closed case already covers this theft",
                evidence=[message.transfer_ref] if message.transfer_ref else [],
                is_owner=is_owner,
            )  # fmt: skip
            await close_case(work, result)
