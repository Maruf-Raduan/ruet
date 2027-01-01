"""Starts actions so that a repeat or a crash does no harm.

Every action is saved before it is sent, under a key made from our run, the case, its type
and its purpose. Asking for the same purpose again finds the saved action.
"""

import logging
from datetime import datetime

from pydantic import TypeAdapter
from sqlalchemy import select

from app.cases.services import Services
from app.city.errors import CityError, CityOutcomeUnknown, CityUnavailable
from app.city.schemas import (
    ActionState,
    AskCaller,
    ConfirmFreeze,
    Escalate,
    ListRequests,
    ReleaseFreeze,
    RequestFreeze,
    SendCode,
    WatchAccount,
)
from app.models import Action, ActionStatus, Case, Run, StepStatus
from app.records.recorder import Scope, record_step

logger = logging.getLogger(__name__)

AnyRequest = (
    WatchAccount | AskCaller | RequestFreeze | ConfirmFreeze | ReleaseFreeze | Escalate
    | SendCode | ListRequests
)  # fmt: skip
_requests: TypeAdapter[AnyRequest] = TypeAdapter(AnyRequest)


class Executor:
    """Starts the actions of one case. Used only while the case lock is held."""

    def __init__(self, services: Services, run: Run, case: Case, event_id: int | None) -> None:
        self._services = services
        self._run = run
        self._case = case
        self._event_id = event_id

    async def start(self, request: AnyRequest, purpose: str, now: datetime) -> Action:
        """Start an action once. Returns the saved action if this purpose was started before."""
        key = f"{self._run.id}-{self._case.id}-{request.type}-{purpose}"
        async with self._services.sessions.begin() as session:
            action = await session.scalar(
                select(Action).where(Action.run_id == self._run.id, Action.idempotency_key == key)
            )
            if action is not None:
                return action
            action = Action(
                run_id=self._run.id,
                case_id=self._case.id,
                type=request.type,
                purpose=purpose,
                account_id=getattr(request, "account_id", None),
                idempotency_key=key,
                request=request.model_dump(mode="json", exclude_none=True),
                planned_at=now,
            )
            session.add(action)
        return await self._send(action, now)

    async def finish_sending(self, now: datetime) -> None:
        """Send what could not be sent, and find out about requests that got no answer."""
        async with self._services.sessions() as session:
            waiting = list(
                await session.scalars(
                    select(Action)
                    .where(
                        Action.case_id == self._case.id,
                        Action.status.in_([ActionStatus.PLANNED, ActionStatus.NOT_SENT]),
                    )
                    .order_by(Action.id)
                )
            )
        for action in waiting:
            if action.status == ActionStatus.PLANNED and await self._adopt(action, now):
                continue
            await self._send(action, now)

    async def _send(self, action: Action, now: datetime) -> Action:
        request = _requests.validate_python(action.request)
        try:
            started = await self._services.city.start_action(
                self._run.city_run_id, self._case.city_case_id, request, action.idempotency_key
            )
        except CityUnavailable as error:
            await self._save(action, now, ActionStatus.NOT_SENT, error=error)
        except CityOutcomeUnknown as error:
            await self._save(action, now, ActionStatus.PLANNED, error=error)
            if not await self._adopt(action, now):
                # The city has no such action, so it did not happen.
                await self._save(action, now, ActionStatus.NOT_SENT)
        except CityError as error:
            action.result = {"status": "REFUSED_BY_CITY", "reason": error.code}
            await self._save(action, now, ActionStatus.REFUSED, error=error)
        else:
            action.city_action_id = started.action_id
            action.ready_at = started.ready_at
            await self._save(action, now, ActionStatus.RUNNING)
        return action

    async def _adopt(self, action: Action, now: datetime) -> bool:
        """After a lost answer: the city lists the actions of our case. One of the same type
        that we don't know is the lost one, because we never send two at a time."""
        state = await self._services.city.get_run(self._run.city_run_id)
        listed = next((c for c in state.cases if c.case_id == self._case.city_case_id), None)
        async with self._services.sessions() as session:
            known = set(
                await session.scalars(
                    select(Action.city_action_id).where(Action.case_id == self._case.id)
                )
            )
        for city_action_id in listed.action_ids if listed else []:
            if city_action_id in known:
                continue
            found: ActionState = await self._services.city.get_action(
                self._run.city_run_id, city_action_id
            )
            if found.type == action.type:
                action.city_action_id = city_action_id
                action.ready_at = found.ready_at
                await self._save(action, now, ActionStatus.RUNNING, note="found after no answer")
                return True
        return False

    async def _save(
        self, action: Action, now: datetime, status: ActionStatus,
        error: CityError | None = None, note: str = "",
    ) -> None:  # fmt: skip
        action.status = status
        names = {
            ActionStatus.RUNNING: "ACTION_STARTED",
            ActionStatus.NOT_SENT: "ACTION_NOT_SENT",
            ActionStatus.PLANNED: "ACTION_WITHOUT_ANSWER",
            ActionStatus.REFUSED: "ACTION_REFUSED",
        }
        summary = describe(action) + (f" ({note})" if note else "")
        if error:
            summary += f": {error.code}"
        scope = Scope(self._run.id, now, self._case.id, self._event_id)
        async with self._services.sessions.begin() as session:
            await session.merge(action)
            record_step(
                session, scope, module="actions", name=names[status], summary=summary,
                status=StepStatus.OK if status == ActionStatus.RUNNING else StepStatus.FAILED,
                detail={**action.request, "action": action.city_action_id,
                        "ready_at": action.ready_at and action.ready_at.isoformat()},
            )  # fmt: skip


def describe(action: Action) -> str:
    request = action.request
    match action.type:
        case "REQUEST_FREEZE":
            return (
                f"Ask to freeze {request['amount']} Tk in {request['account_id']} "
                f"under {request['basis']}"
            )
        case "CONFIRM_FREEZE":
            return f"Confirm freeze {request['freeze_id']} under {request['basis']}"
        case "RELEASE_FREEZE":
            return f"Release freeze {request['freeze_id']}"
        case "ESCALATE":
            return f"Ask approval to freeze {request['amount']} Tk in {request['account_id']}"
        case "ASK_CALLER":
            return f"Ask the caller for {request['info']}"
        case "WATCH_ACCOUNT":
            return f"Watch {request['account_id']} for {request['minutes']} minutes"
        case "SEND_CODE":
            return f"Send a one-time code to the phone of {request['account_id']}"
        case _:
            return "List the freeze requests of this case"
