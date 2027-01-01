"""The stored state of one case, loaded fresh for each `advance`."""

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select

from app.actions.executor import Executor
from app.cases.services import Services
from app.llm.types import Link
from app.models import (
    Action,
    ActionStatus,
    Case,
    Decision,
    Freeze,
    Message,
    Run,
    Statement,
    StepStatus,
)
from app.records.recorder import Scope, record_step
from app.rules.library import load_rule_book
from app.rules.select import RuleBook

LIVE_FREEZE = ("STARTING", "ACTIVE", "UNDER_REVIEW")
CHECK_EVERY = timedelta(minutes=2)
SEND_AGAIN_AFTER = timedelta(seconds=20)
NOT_FINISHED = (ActionStatus.PLANNED, ActionStatus.NOT_SENT, ActionStatus.RUNNING)


@dataclass
class CaseWork:
    services: Services
    run: Run
    case: Case
    now: datetime
    event_id: int | None
    book: RuleBook
    messages: list[Message]
    statements: list[Statement]
    actions: list[Action]
    freezes: list[Freeze]
    executor: Executor = field(init=False)

    def __post_init__(self) -> None:
        self.executor = Executor(self.services, self.run, self.case, self.event_id)

    @classmethod
    async def load(cls, services: Services, case_id: int, event_id: int | None) -> "CaseWork":
        async with services.sessions() as session:
            case = await session.get_one(Case, case_id)
            run = await session.get_one(Run, case.run_id)
        now = await services.clock.now(run)
        await Executor(services, run, case, event_id).finish_sending(now)
        book = await load_rule_book(services.sessions, run.id, now.date())

        async with services.sessions() as session:

            async def rows(table: Any) -> list[Any]:
                found = await session.scalars(
                    select(table).where(table.case_id == case_id).order_by(table.id)
                )
                return list(found)

            return cls(
                services, run, case, now, event_id, book,
                messages=await rows(Message), statements=await rows(Statement),
                actions=await rows(Action), freezes=await rows(Freeze),
            )  # fmt: skip

    # Looking things up

    @property
    def own_accounts(self) -> set[str]:
        """The accounts of everybody who wrote in this case."""
        return {name for message in self.messages for name in message.customer["accounts"]}

    @property
    def link(self) -> Link:
        return Link(run_id=self.run.id, case_id=self.case.id)

    def asked(self, info: str) -> list[Action]:
        return [a for a in self.actions if a.type == "ASK_CALLER" and a.request["info"] == info]

    def answers(self, info: str) -> list[Statement]:
        return [s for s in self.statements if s.info == info and s.status == "AVAILABLE"]

    def is_waiting_for(self, info: str) -> bool:
        """Asked and not answered yet, or promised for later."""
        if any(a.status in NOT_FINISHED for a in self.asked(info)):
            return True
        found = [s for s in self.statements if s.info == info]
        return bool(found) and found[-1].status == "LATER"

    def live_freezes(self, account_id: str | None = None) -> list[Freeze]:
        return [
            f
            for f in self.freezes
            if f.status in LIVE_FREEZE and account_id in (None, f.account_id)
        ]

    def unfinished(self, *types: str) -> list[Action]:
        return [a for a in self.actions if a.type in types and a.status in NOT_FINISHED]

    def rejected(self, action_type: str, subject: str) -> list[Action]:
        """Requests about an account or a freeze that the bank or the city turned down."""
        return [
            a
            for a in self.actions
            if a.type == action_type
            and subject in (a.account_id, a.request.get("freeze_id"))
            and (a.status == ActionStatus.REFUSED
                 or (a.result or {}).get("status") in ("REJECTED", "REFUSED"))
        ]  # fmt: skip

    def next_check(self) -> datetime:
        """When to look again if no event comes: soon if something could not be sent."""
        waits = any(a.status == ActionStatus.NOT_SENT for a in self.actions)
        return self.now + (SEND_AGAIN_AFTER if waits else CHECK_EVERY)

    # Doing things

    async def start(self, request: Any, purpose: str) -> Action:
        action = await self.executor.start(request, purpose, self.now)
        if all(known.id != action.id for known in self.actions):
            self.actions.append(action)
        return action

    def scope(self) -> Scope:
        return Scope(self.run.id, self.now, self.case.id, self.event_id)

    async def step(
        self, module: str, name: str, summary: str, *, ok: bool = True, **detail: Any
    ) -> None:
        async with self.services.sessions.begin() as session:
            record_step(
                session, self.scope(), module=module, name=name, summary=summary,
                status=StepStatus.OK if ok else StepStatus.FAILED, detail=detail,
            )  # fmt: skip

    async def save_case(self, **changes: Any) -> None:
        for name, value in changes.items():
            setattr(self.case, name, value)
        async with self.services.sessions.begin() as session:
            await session.merge(self.case)

    async def latest_decision(self, subject: str) -> Decision | None:
        async with self.services.sessions() as session:
            return await session.scalar(
                select(Decision)
                .where(Decision.case_id == self.case.id, Decision.subject == subject)
                .order_by(Decision.id.desc())
                .limit(1)
            )

    async def decide(self, subject: str, decision: str, reason: str, **details: Any) -> None:
        """Save a decision with its reasons, unless nothing changed since the last one."""
        last = await self.latest_decision(subject)
        names = sorted(signal["name"] for signal in details.get("signals", []))
        if last and last.decision == decision and last.band == details.get("band"):
            same_signals = sorted(signal["name"] for signal in last.signals) == names
            if same_signals and last.reason == reason:
                return
        async with self.services.sessions.begin() as session:
            session.add(
                Decision(
                    run_id=self.run.id,
                    case_id=self.case.id,
                    subject=subject,
                    decision=decision,
                    reason=reason,
                    city_time=self.now,
                    **details,
                )  # fmt: skip
            )
            record_step(
                session, self.scope(), module="decision", name=decision,
                summary=f"{subject}: {reason}",
                detail={k: v for k, v in details.items() if k in ("score", "band", "doubts")},
            )  # fmt: skip
