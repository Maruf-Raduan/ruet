"""Stores what the city sends about a running case, before the case is planned again."""

from typing import Any

from sqlalchemy import select

from app.actions.executor import describe
from app.cases.services import Services
from app.llm.types import Link, LlmFailure
from app.models import (
    Action,
    ActionStatus,
    CaseMessage,
    InboxEvent,
    Message,
    Run,
    Statement,
    StepStatus,
)
from app.records.recorder import Scope, record_step
from app.understand.reader import read_answer, read_files


async def save_result(services: Services, run: Run, event: InboxEvent) -> int:
    """Returns the case of the action."""
    payload = event.payload
    async with services.sessions() as session:
        action = await session.scalar(
            select(Action).where(
                Action.run_id == run.id, Action.city_action_id == payload["action_id"]
            )
        )
    if action is None:
        # The answer that names this action is still on its way to us. Try again.
        raise LookupError(f"Unknown action {payload['action_id']}")
    # The phone number of SEND_CODE is nobody's business here.
    result = {key: value for key, value in payload["result"].items() if key != "phone"}
    if action.type == "ASK_CALLER":
        info, source = action.request["info"], action.request.get("message_id")
        await save_statement(services, run, event, action.case_id, info, source, result)
    async with services.sessions.begin() as session:
        row = await session.get_one(Action, action.id)
        if action.type == "LIST_REQUESTS":
            result["read_at"] = event.city_time.isoformat()
        row.result, row.status = result, ActionStatus.DONE
        status = result.get("status")
        bad = status in ("REJECTED", "REFUSED")
        outcome = ", ".join(str(v) for v in (status, result.get("reason")) if v) or "done"
        record_step(
            session, Scope.of(event, action.case_id), module="actions", name="ACTION_FINISHED",
            summary=f"{describe(action)}: {outcome}",
            status=StepStatus.FAILED if bad else StepStatus.OK,
            detail={k: v for k, v in result.items() if k not in ("code", "text")},
        )  # fmt: skip
    return action.case_id


async def save_statement(
    services: Services, run: Run, event: InboxEvent, case_id: int, info: str,
    message_id: str | None, answer: dict[str, Any],
) -> None:  # fmt: skip
    """Read an answer once and keep it next to what the caller said before."""
    async with services.sessions() as session:
        known = select(Statement.id).where(
            Statement.run_id == run.id, Statement.event_id == event.id
        )
        if await session.scalar(known):
            return
        messages = list(await session.scalars(select(Message).where(Message.case_id == case_id)))
        statements = list(
            await session.scalars(
                select(Statement).where(Statement.case_id == case_id).order_by(Statement.id)
            )
        )
    text, link = answer.get("text") or "", Link(run.id, case_id, message_id)
    reading = None
    if text:
        earlier = [m.text for m in messages] + [s.text for s in statements if s.text]
        found = await read_answer(services.llm, info, text, earlier, link)
        reading = None if isinstance(found, LlmFailure) else found.model_dump()
    files = await read_files(
        services.llm, services.city, run.city_run_id, answer.get("attachments") or [], link
    )
    async with services.sessions.begin() as session:
        session.add(
            Statement(
                run_id=run.id,
                case_id=case_id,
                event_id=event.id,
                info=info,
                status=answer.get("status", "AVAILABLE"),
                evidence_id=answer.get("evidence_id"),
                text=text,
                reading=reading,
                files=files,
                city_time=event.city_time,
            )  # fmt: skip
        )
        said = (reading or {}).get("summary") or text or answer.get("status", "")
        record_step(
            session, Scope.of(event, case_id), module="understand", name="ANSWER_RECEIVED",
            summary=f"{info}: {said}", detail={"reading": reading, "files": files},
        )  # fmt: skip


async def save_caller_update(services: Services, run: Run, event: InboxEvent) -> int | None:
    payload = event.payload
    async with services.sessions() as session:
        case_id = await session.scalar(
            select(CaseMessage.case_id).where(
                CaseMessage.run_id == run.id, CaseMessage.message_id == payload["message_id"]
            )
        )
    if case_id is None:
        return None
    answer = {**payload, "status": "AVAILABLE"}
    await save_statement(
        services, run, event, case_id, payload["info"], payload["message_id"], answer
    )
    return case_id
