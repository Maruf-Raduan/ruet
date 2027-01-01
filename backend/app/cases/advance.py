"""The one entry point for case work: look at the stored state and do what is missing."""

import logging
from datetime import timedelta

from sqlalchemy import select

from app.actions.gate import EvidencePool, check_confirm
from app.assess.weights import Band
from app.cases import freezes as plan
from app.cases.claim import VerifiedClaim, police_report_ids
from app.cases.release import advance_release
from app.cases.services import Services
from app.cases.theft import advance_theft
from app.cases.work import LIVE_FREEZE, CaseWork
from app.models import Case, CaseKind, CaseStatus, Freeze, Run, RunStatus
from app.rules.schemas import Evidence, Topic

logger = logging.getLogger(__name__)


async def advance(services: Services, case_id: int, event_id: int | None = None) -> None:
    """Safe to call at any time and any number of times."""
    newly_linked = await _advance_one(services, case_id, event_id)
    for other in newly_linked:
        # The other case learns that one more victim names the same account.
        await _advance_one(services, other, event_id)


async def _advance_one(services: Services, case_id: int, event_id: int | None) -> list[int]:
    async with services.case_locks[case_id]:
        async with services.sessions() as session:
            case = await session.get_one(Case, case_id)
            run = await session.get_one(Run, case.run_id)
        if run.status != RunStatus.RUNNING:
            return []
        work = await CaseWork.load(services, case_id, event_id)
        await sync_freezes(work)
        if work.case.status == CaseStatus.CLOSED:
            await _confirm_after_closing(work)
            return []
        if work.case.kind == CaseKind.RELEASE:
            return await advance_release(work)
        return await advance_theft(work)


async def sync_freezes(work: CaseWork) -> None:
    """Take over new freezes from finished requests, and the current status of all."""
    known = {freeze.freeze_id: freeze for freeze in work.freezes}
    for action in work.actions:
        result = action.result or {}
        if action.type != "REQUEST_FREEZE" or result.get("status") != "ACCEPTED":
            continue
        made_at = action.ready_at or action.planned_at
        freeze = known.get(result["freeze_id"])
        if freeze is None:
            request = action.request
            account = (work.case.trail or {}).get("accounts", {}).get(action.account_id, {})
            freeze = Freeze(
                run_id=work.run.id, case_id=work.case.id, freeze_id=result["freeze_id"],
                account_id=request["account_id"], bank=account.get("bank", ""),
                amount=request["amount"], kind=result["kind"], status="STARTING",
                basis=request["basis"], evidence=request["evidence"], made_at=made_at,
            )  # fmt: skip
            known[freeze.freeze_id] = freeze
            work.freezes.append(freeze)
        freeze.made_at = max(freeze.made_at, made_at)
    for freeze in work.freezes:
        if freeze.status not in LIVE_FREEZE:
            continue
        state = await work.services.city.get_freeze(work.run.city_run_id, freeze.freeze_id)
        if state.status != freeze.status or state.kind != freeze.kind:
            await work.step(
                "actions", "FREEZE_CHANGED",
                f"{freeze.freeze_id} on {freeze.account_id}, {freeze.amount} Tk: "
                f"{state.kind.lower()}, {state.status.lower()}",
            )  # fmt: skip
        freeze.status, freeze.kind = state.status, state.kind
        freeze.basis = state.basis or freeze.basis
        freeze.expires_at = _expiry(work, freeze)
    async with work.services.sessions.begin() as session:
        work.freezes = [await session.merge(freeze) for freeze in work.freezes]


def _expiry(work: CaseWork, freeze: Freeze) -> object:
    if freeze.kind != "TEMPORARY":
        return None
    found = work.book.rule_for(freeze.bank, Topic.TEMPORARY_FREEZE, freeze.amount)
    minutes = found.rule.minutes if found else None
    return freeze.made_at + timedelta(minutes=minutes) if minutes else None


async def _confirm_after_closing(work: CaseWork) -> None:
    """A rule change put a freeze of a closed case under review. Confirm it under the new
    rule, or ask for the proof that the new rule wants."""
    for freeze in work.freezes:
        if freeze.status != "UNDER_REVIEW":
            continue
        account = (work.case.trail or {}).get("accounts", {}).get(freeze.account_id, {})
        pool = EvidencePool(
            traces=account.get("evidence", []),
            account_check=freeze.account_id,
            statements=[s.evidence_id for s in work.statements
                        if s.status == "AVAILABLE" and s.evidence_id][:3],
            police_reports=police_report_ids(work.statements, VerifiedClaim())[0],
        )  # fmt: skip
        verdict = check_confirm(work.book, freeze.bank, freeze.freeze_id, freeze.amount, pool)
        if Evidence.CALLER_STATEMENT in verdict.missing:
            await plan.ask(work, "HOW_IT_HAPPENED")
        await plan.settle_freeze(work, freeze, Band.HIGH, pool)


async def advance_freeze_owners(services: Services, run_id: int, event_id: int) -> None:
    """After a rule change: every case of the run that made a freeze, and every open one."""
    async with services.sessions() as session:
        ids = await session.scalars(
            select(Case.id).where(
                Case.run_id == run_id,
                (Case.status == CaseStatus.OPEN)
                | Case.id.in_(select(Freeze.case_id).where(Freeze.run_id == run_id)),
            )
        )
        case_ids = list(ids)
    for case_id in case_ids:
        await advance(services, case_id, event_id)
