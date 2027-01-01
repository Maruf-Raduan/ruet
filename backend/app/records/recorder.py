"""The one way to write a step. Every module uses it."""

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.masking import mask_data, mask_text
from app.models import InboxEvent, Step, StepStatus


@dataclass(frozen=True)
class Scope:
    """What a step belongs to. A step started by the timer has no event."""

    run_id: int
    city_time: datetime
    case_id: int | None = None
    event_id: int | None = None

    @classmethod
    def of(cls, event: InboxEvent, case_id: int | None = None) -> "Scope":
        return cls(event.run_id, event.city_time, case_id, event.id)


def record_step(
    session: AsyncSession,
    scope: Scope,
    *,
    module: str,
    name: str,
    summary: str,
    status: StepStatus = StepStatus.OK,
    detail: dict[str, Any] | None = None,
) -> Step:
    """Add a step to the caller's transaction, so a step and its effect are saved together."""
    step = Step(
        run_id=scope.run_id,
        case_id=scope.case_id,
        event_id=scope.event_id,
        module=module,
        name=name,
        status=status,
        summary=mask_text(summary),
        detail=mask_data(detail or {}),
        city_time=scope.city_time,
    )
    session.add(step)
    return step
