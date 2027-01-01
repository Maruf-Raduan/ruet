"""Admin pages: banks, activity, failures and LLM cost."""

from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import case, func, select
from sqlalchemy.orm import InstrumentedAttribute

from app.llm.types import CallStatus
from app.models import BankConnection, Case, InboxEvent, LlmCall, Run, Step, StepStatus
from app.portal.auth import Db, admin_viewer
from app.portal.models import Bank, BankStatus, User

MAX_ROWS = 200

router = APIRouter(prefix="/api/admin", tags=["admin"], dependencies=[Depends(admin_viewer)])


class OfficerOut(BaseModel):
    name: str
    email: str


class BankOut(BaseModel):
    id: int
    code: str
    status: str
    created_at: datetime
    decided_at: datetime | None
    officers: list[OfficerOut]
    connected_runs: int


class ActivityRow(BaseModel):
    id: int
    at: datetime
    city_time: datetime | None
    run_id: int
    city_run_id: str
    case_id: int | None
    city_case_id: str | None
    bank: str | None
    module: str
    name: str
    status: str
    summary: str


class FailedStep(ActivityRow):
    detail: dict[str, Any]


class FailedCall(BaseModel):
    id: int
    at: datetime
    run_id: int | None
    case_id: int | None
    city_case_id: str | None
    purpose: str
    provider: str
    model: str
    status: str


class Failures(BaseModel):
    steps: list[FailedStep]
    llm_calls: list[FailedCall]


class CostRow(BaseModel):
    name: str
    calls: int
    cost_usd: Decimal


class CaseCost(BaseModel):
    case_id: int
    city_case_id: str
    city_run_id: str
    run_id: int
    calls: int
    cost_usd: Decimal


class Costs(BaseModel):
    total_usd: Decimal
    calls: int
    failed_calls: int
    outside_cases_usd: Decimal
    by_purpose: list[CostRow]
    by_model: list[CostRow]
    by_case: list[CaseCost]


@router.get("/banks")
async def list_banks(sessions: Db) -> list[BankOut]:
    async with sessions() as session:
        banks = list(await session.scalars(select(Bank).order_by(Bank.code)))
        users = list(await session.scalars(select(User).where(User.bank_id.is_not(None))))
        runs = dict(
            (
                await session.execute(
                    select(BankConnection.bank, func.count()).group_by(BankConnection.bank)
                )
            ).all()
        )
    return [
        BankOut(
            id=bank.id,
            code=bank.code,
            status=bank.status,
            created_at=bank.created_at,
            decided_at=bank.decided_at,
            officers=[
                OfficerOut(name=user.name, email=user.email)
                for user in users
                if user.bank_id == bank.id
            ],
            connected_runs=runs.get(bank.code, 0),
        )
        for bank in banks
    ]


@router.post("/banks/{bank_id}/approve", status_code=204)
async def approve_bank(bank_id: int, sessions: Db) -> None:
    await _set_status(sessions, bank_id, BankStatus.APPROVED)


@router.post("/banks/{bank_id}/suspend", status_code=204)
async def suspend_bank(bank_id: int, sessions: Db) -> None:
    """Closes the bank's portal only. The worker never reads this status."""
    await _set_status(sessions, bank_id, BankStatus.SUSPENDED)


async def _set_status(sessions: Db, bank_id: int, status: BankStatus) -> None:
    async with sessions.begin() as session:
        bank = await session.get(Bank, bank_id)
        if bank is None:
            raise HTTPException(404, "No such bank")
        bank.status = status
        bank.decided_at = datetime.now(UTC)


@router.get("/activity")
async def list_activity(sessions: Db, run: int | None = None) -> list[ActivityRow]:
    return [ActivityRow.model_validate(row) for row in await _steps(sessions, run)]


@router.get("/failures")
async def list_failures(sessions: Db, run: int | None = None) -> Failures:
    steps = await _steps(sessions, run, StepStatus.FAILED)
    query = (
        select(LlmCall, Case.city_case_id)
        .outerjoin(Case, Case.id == LlmCall.case_id)
        .where(LlmCall.status != CallStatus.OK)
        .order_by(LlmCall.id.desc())
        .limit(MAX_ROWS)
    )
    if run is not None:
        query = query.where(LlmCall.run_id == run)
    async with sessions() as session:
        calls = (await session.execute(query)).all()
    return Failures(
        steps=[FailedStep.model_validate(row) for row in steps],
        llm_calls=[
            FailedCall(
                id=call.id, at=call.created_at, run_id=call.run_id, case_id=call.case_id,
                city_case_id=city_case_id, purpose=call.purpose, provider=call.provider,
                model=call.model, status=call.status,
            )
            for call, city_case_id in calls
        ],
    )  # fmt: skip


@router.get("/costs")
async def show_costs(sessions: Db, run: int | None = None) -> Costs:
    cost = func.coalesce(func.sum(LlmCall.cost_usd), 0)
    wanted = [] if run is None else [LlmCall.run_id == run]

    async with sessions() as session:

        async def grouped(column: InstrumentedAttribute[str]) -> list[CostRow]:
            rows = await session.execute(
                select(column, func.count(), cost)
                .where(*wanted)
                .group_by(column)
                .order_by(cost.desc())
            )
            return [CostRow(name=name, calls=calls, cost_usd=usd) for name, calls, usd in rows]

        total, calls, failed, outside = (
            await session.execute(
                select(
                    cost,
                    func.count(),
                    func.count(case((LlmCall.status != CallStatus.OK, 1))),
                    func.coalesce(func.sum(LlmCall.cost_usd).filter(LlmCall.case_id.is_(None)), 0),
                ).where(*wanted)
            )
        ).one()
        by_case = await session.execute(
            select(Case.id, Case.city_case_id, Run.city_run_id, Run.id, func.count(), cost)
            .join(Case, Case.id == LlmCall.case_id)
            .join(Run, Run.id == Case.run_id)
            .where(*wanted)
            .group_by(Case.id, Run.id)
            .order_by(cost.desc())
            .limit(MAX_ROWS)
        )
        return Costs(
            total_usd=total,
            calls=calls,
            failed_calls=failed,
            outside_cases_usd=outside,
            by_purpose=await grouped(LlmCall.purpose),
            by_model=await grouped(LlmCall.model),
            by_case=[
                CaseCost(
                    case_id=case_id, city_case_id=city_case_id, city_run_id=city_run_id,
                    run_id=run_id, calls=count, cost_usd=usd,
                )
                for case_id, city_case_id, city_run_id, run_id, count, usd in by_case
            ],
        )  # fmt: skip


async def _steps(
    sessions: Db, run: int | None, status: StepStatus | None = None
) -> list[dict[str, Any]]:
    """The newest steps, with the bank that the step or its event names."""
    query = (
        select(Step, Run.city_run_id, Case.city_case_id, InboxEvent.payload["bank"].astext)
        .join(Run, Run.id == Step.run_id)
        .outerjoin(Case, Case.id == Step.case_id)
        .outerjoin(InboxEvent, InboxEvent.id == Step.event_id)
        .order_by(Step.id.desc())
        .limit(MAX_ROWS)
    )
    if run is not None:
        query = query.where(Step.run_id == run)
    if status is not None:
        query = query.where(Step.status == status)
    async with sessions() as session:
        rows = (await session.execute(query)).all()
    return [
        {
            "id": step.id, "at": step.created_at, "city_time": step.city_time,
            "run_id": step.run_id, "city_run_id": city_run_id,
            "case_id": step.case_id, "city_case_id": city_case_id,
            "bank": step.detail.get("bank") or event_bank,
            "module": step.module, "name": step.name, "status": step.status,
            "summary": step.summary, "detail": step.detail,
        }
        for step, city_run_id, city_case_id, event_bank in rows
    ]  # fmt: skip
