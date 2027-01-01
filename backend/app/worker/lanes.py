"""Chooses the lane of an event.

Events in one lane run one after another, and lanes run side by side. A case uses the
lane of the message that opened it. So a result that arrives while that message is
still being worked on waits for its turn.
"""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ingest.events import EventKind
from app.models import Action, Case, CaseMessage, InboxEvent

RUN_LANE = "run"


def message_lane(message_id: str) -> str:
    return f"message:{message_id}"


async def lane_of(session: AsyncSession, event: InboxEvent) -> str:
    payload = event.payload
    match event.kind:
        case EventKind.BANK_JOINED:
            return f"bank:{payload['bank']}"
        case EventKind.MESSAGE:
            return message_lane(payload["id"])
        case EventKind.CALLER_UPDATE:
            message_id = payload["message_id"]
            lane = await session.scalar(
                select(Case.lane)
                .join(CaseMessage, CaseMessage.case_id == Case.id)
                .where(CaseMessage.run_id == event.run_id, CaseMessage.message_id == message_id)
            )
            return lane or message_lane(message_id)
        case EventKind.ACTION_RESULT | EventKind.TRANSFER_SEEN:
            action_id = payload["action_id"]
            lane = await session.scalar(
                select(Case.lane)
                .join(Action, Action.case_id == Case.id)
                .where(Action.run_id == event.run_id, Action.city_action_id == action_id)
            )
            return lane or f"action:{action_id}"
        case EventKind.FREEZE_LAPSED:
            lane = await session.scalar(
                select(Case.lane)
                .join(Action, Action.case_id == Case.id)
                .where(
                    Action.run_id == event.run_id,
                    Action.result["freeze_id"].astext == payload["freeze_id"],
                )
                .limit(1)
            )
            return lane or f"freeze:{payload['freeze_id']}"
        case _:
            return RUN_LANE
