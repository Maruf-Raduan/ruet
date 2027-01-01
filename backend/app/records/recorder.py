"""The one way to write a step. Every module uses it."""

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.masking import mask_data, mask_text
from app.models import InboxEvent, Step, StepStatus


def record_step(
    session: AsyncSession,
    event: InboxEvent,
    *,
    module: str,
    name: str,
    summary: str,
    status: StepStatus = StepStatus.OK,
    case_id: int | None = None,
    detail: dict[str, Any] | None = None,
) -> Step:
    """Add a step to the caller's transaction, so a step and its effect are saved together."""
    step = Step(
        run_id=event.run_id,
        case_id=case_id,
        event_id=event.id,
        module=module,
        name=name,
        status=status,
        summary=mask_text(summary),
        detail=mask_data(detail or {}),
        city_time=event.city_time,
    )
    session.add(step)
    return step
