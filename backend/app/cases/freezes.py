"""Plans freezes, approvals, confirmations, renewals and watches for a theft case."""

from dataclasses import dataclass
from datetime import timedelta

from app.actions.gate import EvidencePool, Verdict, check_confirm, check_freeze, check_release
from app.assess.weights import Band
from app.cases.work import NOT_FINISHED, CaseWork
from app.city.schemas import (
    AskCaller,
    Escalate,
    FullAccount,
    LimitedAccount,
    ListRequests,
    WatchAccount,
)
from app.models import ActionStatus, Freeze
from app.rules.schemas import Evidence, Topic
from app.rules.select import BANKS
from app.trace.follow import AccountTrail

SMALLEST_FREEZE = 100
MAX_REJECTIONS = 2
# Renew early: a bank can take twice its usual time, and a freeze can end before the time its
# document promises. Asking again too soon does no harm.
RENEW_BEFORE = timedelta(minutes=22)
WATCH_MINUTES = 30


@dataclass
class JudgedAccount:
    trail: AccountTrail
    account: FullAccount | LimitedAccount
    band: Band
    pool: EvidencePool
    ends_trail: bool = False  # An honest shop or agent

    @property
    def account_id(self) -> str:
        return self.trail.account_id


def _freeze_requests(work: CaseWork, account_id: str) -> list:
    return [a for a in work.actions if a.type == "REQUEST_FREEZE" and a.account_id == account_id]


def _proof_was_missing(work: CaseWork, action_type: str, subject: str) -> bool:
    """The bank wanted more than its document says. Believe the bank and send all we have."""
    return any(
        (a.result or {}).get("reason") in ("EVIDENCE_MISSING", "POLICE_REPORT_REQUIRED")
        for a in work.rejected(action_type, subject)
    )


def still_to_freeze(work: CaseWork, judged: JudgedAccount) -> int:
    """Stolen money in the account that no freeze or running request covers yet."""
    pending = sum(
        a.request["amount"]
        for a in _freeze_requests(work, judged.account_id)
        if a.status in NOT_FINISHED and "renew" not in a.purpose
    )
    ours = sum(f.amount for f in work.live_freezes(judged.account_id))
    wanted = judged.trail.remains - ours - pending
    if isinstance(judged.account, FullAccount):
        frozen = sum(
            f.amount for f in judged.account.freezes if f.status not in ("LAPSED", "RELEASED")
        )
        wanted = min(wanted, judged.account.balance - frozen - pending)
    return max(0, wanted)


async def plan_freeze(work: CaseWork, judged: JudgedAccount) -> Verdict | None:
    """Ask for a freeze if the rule in force allows it now. Otherwise start what is missing."""
    amount = still_to_freeze(work, judged)
    if judged.band is Band.LOW or judged.ends_trail or amount < SMALLEST_FREEZE:
        return None
    account_id, bank = judged.account_id, judged.trail.bank
    if len(work.rejected("REQUEST_FREEZE", account_id)) > MAX_REJECTIONS:
        return None
    earlier = _freeze_requests(work, account_id)
    taken = [
        a
        for a in earlier
        if a.status in NOT_FINISHED or (a.result or {}).get("status") == "ACCEPTED"
    ]
    verdict = check_freeze(
        work.book, bank, account_id, amount, judged.pool, work.now,
        only_temporary=judged.band is Band.MEDIUM, asked_before=bool(taken),
    )  # fmt: skip
    for number, request in enumerate(verdict.requests, start=len(earlier)):
        if _proof_was_missing(work, "REQUEST_FREEZE", account_id):
            request.evidence = judged.pool.everything
        await work.start(request, f"{account_id}-{number}")
    if Evidence.APPROVAL in verdict.missing:
        await _ask_approval(work, judged, amount)
    return verdict


async def _ask_approval(work: CaseWork, judged: JudgedAccount, amount: int) -> None:
    account_id = judged.account_id
    earlier = [a for a in work.actions if a.type == "ESCALATE" and a.account_id == account_id]
    if any(a.status in NOT_FINISHED for a in earlier):
        return
    if len(work.rejected("ESCALATE", account_id)) >= MAX_REJECTIONS:
        return
    evidence = judged.pool.traces + [account_id] + judged.pool.statements
    await work.start(
        Escalate(account_id=account_id, amount=amount, evidence=evidence),
        f"{account_id}-{len(earlier)}",
    )


async def settle_freeze(work: CaseWork, freeze: Freeze, band: Band, pool: EvidencePool) -> None:
    """Confirm, renew, release or let go of one freeze."""
    if freeze.status not in ("ACTIVE", "UNDER_REVIEW", "STARTING"):
        return
    if freeze.kind == "PERMANENT" and freeze.status != "UNDER_REVIEW":
        if band is Band.LOW:
            await release_own_freeze(work, freeze, pool)
        return
    if band is Band.LOW:
        await release_own_freeze(work, freeze, pool)
        return
    if band is Band.HIGH:
        earlier = [a for a in work.actions if a.type == "CONFIRM_FREEZE"
                   and a.request["freeze_id"] == freeze.freeze_id]  # fmt: skip
        if any(a.status in NOT_FINISHED for a in earlier):
            return
        verdict = check_confirm(work.book, freeze.bank, freeze.freeze_id, freeze.amount, pool)
        rejected = len(work.rejected("CONFIRM_FREEZE", freeze.freeze_id))
        if verdict.confirm and rejected < MAX_REJECTIONS:
            if _proof_was_missing(work, "CONFIRM_FREEZE", freeze.freeze_id):
                verdict.confirm.evidence = pool.everything
            await work.start(verdict.confirm, f"{freeze.freeze_id}-{len(earlier)}")
            return
        if Evidence.APPROVAL in verdict.missing:
            await work.start(
                Escalate(account_id=freeze.account_id, amount=freeze.amount, evidence=pool.traces),
                f"{freeze.freeze_id}-confirm",
            )
    await _renew(work, freeze, pool)


async def _renew(work: CaseWork, freeze: Freeze, pool: EvidencePool) -> None:
    if freeze.expires_at is None or freeze.expires_at - work.now > RENEW_BEFORE:
        return
    renewals = [a for a in _freeze_requests(work, freeze.account_id) if "renew" in a.purpose]
    if any(a.status in NOT_FINISHED for a in renewals):
        return
    found = work.book.rule_for(freeze.bank, Topic.TEMPORARY_FREEZE, freeze.amount)
    if found is None or not found.rule.renewable:
        return
    verdict = check_freeze(
        work.book, freeze.bank, freeze.account_id, freeze.amount, pool, work.now,
        only_temporary=True,
    )  # fmt: skip
    for request in verdict.requests:
        await work.start(request, f"{freeze.account_id}-renew-{len(renewals)}")


async def release_own_freeze(work: CaseWork, freeze: Freeze, pool: EvidencePool) -> None:
    """The evidence no longer supports our freeze, so lift it and say that it was wrong."""
    reason = "New evidence no longer supports this freeze. It was our mistake."
    verdict = check_release(work.book, freeze.bank, freeze.freeze_id, freeze.amount, pool, reason)
    if verdict.release and not work.rejected("RELEASE_FREEZE", freeze.freeze_id):
        await work.start(verdict.release, f"{freeze.freeze_id}-own")
    missing = f"Still missing: {', '.join(verdict.missing)}" if verdict.missing else ""
    await work.decide(
        freeze.freeze_id, "RELEASE_OWN_FREEZE", reason, evidence=[freeze.account_id],
        doubts=[missing] if missing else [],
    )  # fmt: skip


async def watch(work: CaseWork, judged: JudgedAccount) -> None:
    """Hear about the next move of stolen money that isn't safely frozen."""
    safe = sum(
        f.amount
        for f in work.live_freezes(judged.account_id)
        if f.status == "ACTIVE" and f.kind == "PERMANENT"
    )
    if judged.band is Band.LOW or judged.ends_trail:
        return
    if judged.trail.remains - safe < SMALLEST_FREEZE:
        return
    earlier = [
        a for a in work.actions if a.type == "WATCH_ACCOUNT" and a.account_id == judged.account_id
    ]
    still_on = any(
        a.status in NOT_FINISHED
        or (a.status == ActionStatus.DONE and (a.result or {}).get("ends_at", "")
            > work.now.isoformat())
        for a in earlier
    )  # fmt: skip
    if not still_on:
        await work.start(
            WatchAccount(account_id=judged.account_id, minutes=WATCH_MINUTES),
            f"{judged.account_id}-{len(earlier)}",
        )


async def look_into_duplicates(work: CaseWork) -> None:
    """The bank says it already has a request from this case. Ask which ones it has."""
    for action in work.actions:
        if (action.result or {}).get("reason") == "DUPLICATE_REQUEST":
            await work.start(ListRequests(), f"after-{action.id}")


async def ask(work: CaseWork, info: str) -> None:
    """Ask a thing once: the owner of the account if they wrote, else the first caller."""
    source = (work.case.trail or {}).get("source")
    owners = [m for m in work.messages if source in m.customer["accounts"]]
    message = (owners or work.messages)[0]
    await work.start(AskCaller(info=info, message_id=message.message_id),
                     f"{info}-{message.message_id}")  # fmt: skip


def rule_may_need_police_report(work: CaseWork, amount: int) -> bool:
    """Whether any bank's rule would want a police report for an amount like this. Asking is
    free and the report takes time, while money can reach another bank in minutes."""
    for bank in BANKS:
        for topic in (Topic.FREEZE, Topic.CONFIRM):
            found = work.book.rule_for(bank, topic, amount)
            if found and Evidence.POLICE_REPORT in found.rule.evidence:
                return True
    return False
