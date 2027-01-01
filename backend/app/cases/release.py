"""Plans a request to lift a freeze. A full check comes first, and doubt keeps the freeze."""

from dataclasses import asdict
from datetime import timedelta
from statistics import median
from typing import Any

from sqlalchemy import select

from app.actions.gate import EvidencePool, check_release
from app.assess import weights as limits
from app.assess.behaviour import Behaviour, is_regular
from app.assess.signals import Signal, band_of_release, score, shifted
from app.assess.weights import WEIGHTS, Band
from app.cases import freezes as plan
from app.cases.closing import CaseResult, close_case, is_last_chance
from app.cases.judging import judge_once
from app.cases.theft import advance_theft
from app.cases.work import CaseWork
from app.city.errors import CityError
from app.city.schemas import (
    AccountTransfer,
    Freeze,
    FullAccount,
    LimitedAccount,
    ReleaseFreeze,
    SendCode,
)
from app.models import ActionStatus, Case, CaseKind
from app.trace.lookup import MoneyTracer

FROZEN = ("STARTING", "ACTIVE", "UNDER_REVIEW")
MAX_TRIES = 2
MAX_SENDERS = 5  # Earlier senders to look up when the customer names a source
Account = FullAccount | LimitedAccount


async def advance_release(work: CaseWork) -> list[int]:
    tracer = MoneyTracer(
        work.services.sessions, work.services.city, work.run.id, work.run.city_run_id
    )
    released = [a for a in work.actions if a.type == "RELEASE_FREEZE"
                and (a.result or {}).get("status") == "ACCEPTED"]  # fmt: skip
    if released:
        await close_case(work, CaseResult(
            "RELEASED", "The payment fits the account's normal use, and the freeze is lifted",
            evidence=released[-1].request["evidence"],
        ))  # fmt: skip
        return []

    account, freeze = await _find_freeze(work, tracer)
    if account is None or freeze is None:
        # Nothing to lift, so the message was about something else. Check it as a report, which
        # asks the caller and ends as REJECTED if no payment fits.
        await work.save_case(kind=CaseKind.THEFT)
        await work.step(
            "case",
            "NO_FREEZE_FOUND",
            "None of the customer's accounts has a freeze. Checked as a report",
        )
        return await advance_theft(work)
    if work.case.account_id != account.account_id:
        await work.save_case(account_id=account.account_id)

    await plan.ask(work, "SOURCE_OF_MONEY")
    is_owner = account.account_id in work.own_accounts
    if not is_owner:
        await work.start(SendCode(account_id=account.account_id), account.account_id)
        await plan.ask(work, "RECENT_ACTIVITY")
        if any(a.type == "SEND_CODE" and a.status == ActionStatus.DONE for a in work.actions):
            await plan.ask(work, "ONE_TIME_CODE")
    infos = ["SOURCE_OF_MONEY"] + ([] if is_owner else ["RECENT_ACTIVITY", "ONE_TIME_CODE"])
    is_waiting = any(work.is_waiting_for(info) for info in infos)
    if is_waiting or work.unfinished("RELEASE_FREEZE", "SEND_CODE"):
        if not is_last_chance(work):
            await work.save_case(next_check_at=work.next_check())
            return []

    behaviour = Behaviour(account, tracer.histories[account.account_id], work.now)
    identity = None if is_owner else _identity_problem(work, behaviour)
    payments = _frozen_payments(behaviour, freeze.amount)
    signals = await _signals(work, tracer, behaviour, payments)
    band, view = await _weigh(work, behaviour, freeze, payments, signals)
    reason = ". ".join(signal.reason for signal in signals) or "Nothing supports a release"
    if identity:
        band, reason = Band.LOW, identity
    await work.decide(
        account.account_id, "RELEASE" if band is Band.HIGH else "KEEP_FREEZE", reason,
        score=score(signals), band=band, signals=[asdict(s) for s in signals], model_view=view,
        evidence=[t.ref for t in payments], doubts=view["doubts"] if view else [],
        alternatives=["Keeping the freeze: it would hurt an honest customer"] if band is Band.HIGH
        else ["Lifting the freeze: the money could be gone in minutes"],
    )  # fmt: skip
    if band is Band.HIGH and await _release(work, account, freeze, payments):
        await work.save_case(next_check_at=work.next_check())
        return []
    names = {a.owner for a in tracer.accounts.values() if isinstance(a, FullAccount)}
    await close_case(work, CaseResult(
        "RELEASE_REFUSED", reason, evidence=[t.ref for t in payments],
        doubts=view["doubts"] if view else [], other_names=names, is_owner=is_owner,
        held=[freeze],
    ))  # fmt: skip
    return []


async def _find_freeze(
    work: CaseWork, tracer: MoneyTracer
) -> tuple[FullAccount | None, Freeze | None]:
    """The freeze the customer means: in their own accounts first, then in one they name."""
    named = [name for m in work.messages for name in m.understanding["accounts"]]
    amounts = {amount for m in work.messages for amount in m.understanding["amounts"]}
    found = []
    for name in dict.fromkeys([*sorted(work.own_accounts), *named]):
        try:
            await tracer.ledger(name)
        except CityError as error:
            if error.status != 404:
                raise
            continue
        account = tracer.accounts[name]
        if isinstance(account, FullAccount):
            found += [(account, f) for f in account.freezes if f.status in FROZEN]
    found.sort(key=lambda item: item[1].amount not in amounts)
    return found[0] if found else (None, None)


def _frozen_payments(behaviour: Behaviour, amount: int) -> list[AccountTransfer]:
    """The records don't say which payment was frozen: the latest one of that amount, or else
    the latest notable ones that add up to it."""
    arrivals = [
        t
        for t in behaviour.transfers
        if t.dir == "IN" and t.at <= behaviour.now and t.amount >= limits.NOTABLE_AMOUNT
    ]
    exact = next((t for t in arrivals if t.amount == amount), None)
    if exact:
        return [exact]
    found: list[AccountTransfer] = []
    for t in arrivals:
        if sum(one.amount for one in found) >= amount:
            break
        found.append(t)
    return found


def _identity_problem(work: CaseWork, behaviour: Behaviour) -> str | None:
    """For somebody who doesn't own the account: the code and what they know about it."""
    account = behaviour.account
    assert isinstance(account, FullAccount)
    since = behaviour.now - timedelta(days=45)
    real = {t.amount for t in behaviour.transfers if t.at > since}
    told = {
        amount
        for s in work.answers("RECENT_ACTIVITY")
        for amount in (s.reading or {}).get("amounts", [])
    }
    right = len(told & real)
    changed = account.sim_changed
    if changed and behaviour.now - changed < timedelta(hours=limits.SIM_HOURS):
        enough = right >= 2 and right == len(told)
        return None if enough else (
            "The SIM was changed in the last 72 hours, so the code proves nothing, and the "
            "caller doesn't know the account well enough"
        )  # fmt: skip
    codes = [a.result["code"] for a in work.actions if a.type == "SEND_CODE" and a.result]
    given = " ".join(s.text for s in work.answers("ONE_TIME_CODE"))
    if not codes or codes[-1] not in given:
        return "The caller doesn't own the account and didn't give the right code"
    return None if right else "The caller could not describe the account's recent activity"


async def _signals(
    work: CaseWork, tracer: MoneyTracer, behaviour: Behaviour, payments: list[AccountTransfer]
) -> list[Signal]:
    w, signals = WEIGHTS, []
    for payment in payments:
        refs = [payment.ref]
        dealings = (
            [t for t in behaviour.dealings_with(payment.other, payment.at) if t.dir == "IN"]
            if payment.other
            else []
        )
        if is_regular(dealings):
            signals.append(Signal("REGULAR_SENDER", w.regular_sender,
                f"The same sender paid {len(dealings)} times before, over more than a month",
                refs + [t.ref for t in dealings[:5]]))  # fmt: skip
        elif not dealings and not payment.dealt_before:
            signals.append(Signal("FIRST_TIME_SENDER", w.first_time_sender,
                "The sender never paid this account before", refs))  # fmt: skip
        if dealings:
            usual = median(t.amount for t in dealings)
            fits = 0.5 * usual <= payment.amount <= 1.5 * usual
            signals.append(Signal("AMOUNT_FITS" if fits else "AMOUNT_UNUSUAL",
                w.amount_fits if fits else w.amount_unusual,
                f"{payment.amount} Tk against {usual:.0f} Tk usually from this sender",
                refs))  # fmt: skip
        signals += await _sender_signals(work, tracer, behaviour, payment)
    if behaviour.quick_exit() or len(behaviour.new_senders()) > 2:
        signals.append(Signal("ACCOUNT_SUSPECT", w.account_suspect,
            "The account itself passed money on quickly or got it from several strangers",
            [behaviour.account.account_id]))  # fmt: skip
    return signals


async def _sender_signals(
    work: CaseWork, tracer: MoneyTracer, behaviour: Behaviour, payment: AccountTransfer
) -> list[Signal]:
    """One step backwards: who sent the money, and is it money somebody reported?"""
    w, signals = WEIGHTS, []
    async with work.services.sessions() as session:
        cases = list(
            await session.scalars(
                select(Case).where(Case.run_id == work.run.id, Case.kind == CaseKind.THEFT,
                                   Case.trail.is_not(None))
            )
        )  # fmt: skip
    for case in cases:
        reached = {ref for a in (case.trail or {})["accounts"].values() for ref in a["evidence"]}
        if payment.ref in reached and case.outcome != "REJECTED":
            signals.append(Signal("REPORTED_STOLEN", w.reported_stolen,
                "Another customer reported this money as stolen", case.reported_refs))  # fmt: skip
    if not payment.other:
        return signals
    await tracer.ledger(payment.other)
    sender_account = tracer.accounts[payment.other]
    sender = Behaviour(sender_account, tracer.histories[payment.other],
                       payment.at + timedelta(hours=1))  # fmt: skip
    if sender.quick_exit() and not sender.is_steady_agent or len(sender.new_senders()) > 2:
        signals.append(Signal("SENDER_SUSPECT", w.sender_suspect,
            "The sender passed on money that had just come in, or got it from several strangers",
            [payment.ref]))  # fmt: skip
    source = await _source_signal(work, behaviour, payment, sender_account)
    return [*signals, source] if source else signals


async def _source_signal(
    work: CaseWork, behaviour: Behaviour, payment: AccountTransfer, sender: Account
) -> Signal | None:
    """Did the source that the customer names send this very payment? That it paid the account
    at some other time proves nothing about this money (NB-M03 2.2 and 2.3, OH-M05 2.2)."""
    people = [
        name.lower()
        for s in work.answers("SOURCE_OF_MONEY")
        for name in (s.reading or {}).get("people", [])
    ]
    if not people or not isinstance(sender, FullAccount):
        return None
    if _is_named(sender, people):
        return Signal("SOURCE_NAMED", WEIGHTS.source_named,
                      "The customer named the real sender", [payment.ref])  # fmt: skip
    earlier = await _paid_by_source(work, behaviour, payment, people)
    if earlier:
        return Signal("SOURCE_PAYS_FROM_ELSEWHERE", WEIGHTS.source_does_not_fit,
            f"The source the customer named paid this account before, last on "
            f"{max(t.at for t in earlier):%d %B %Y}, but this payment came from someone else",
            [payment.ref, *[t.ref for t in earlier[:5]]])  # fmt: skip
    return Signal("SOURCE_DOES_NOT_FIT", WEIGHTS.source_does_not_fit,
                  "The records show another sender than the customer named",
                  [payment.ref])  # fmt: skip


def _is_named(account: Account, people: list[str]) -> bool:
    if not isinstance(account, FullAccount):
        return False
    words = {word for word in account.owner.lower().split() if len(word) > 3}
    return any(word in name for name in people for word in words)


async def _paid_by_source(
    work: CaseWork, behaviour: Behaviour, payment: AccountTransfer, people: list[str]
) -> list[AccountTransfer]:
    """Earlier notable payments whose sender is the source that the customer names."""
    earlier = [t for t in behaviour.transfers if t.dir == "IN" and t.at < payment.at
               and t.amount >= limits.NOTABLE_AMOUNT and t.other != payment.other]  # fmt: skip
    for name in list(dict.fromkeys(t.other for t in earlier if t.other))[:MAX_SENDERS]:
        try:
            account = await work.services.city.get_account(work.run.city_run_id, name)
        except CityError as error:
            if error.status != 404:  # Cash and closed accounts have no record
                raise
            continue
        if _is_named(account, people):
            return [t for t in earlier if t.other == name]
    return []


async def _weigh(
    work: CaseWork, behaviour: Behaviour, freeze: Freeze, payments: list[AccountTransfer],
    signals: list[Signal],
) -> tuple[Band, dict[str, Any] | None]:  # fmt: skip
    band = band_of_release(signals)
    if not work.answers("SOURCE_OF_MONEY"):
        return Band.LOW, None
    senders = {payment.other for payment in payments}
    facts = {
        "account": behaviour.account.model_dump(mode="json", include={"type", "opened", "monthly"}),
        "frozen": freeze.model_dump(mode="json"),
        "frozen_payments": [t.model_dump(mode="json") for t in payments],
        "earlier_payments_in": [
            # Anyone can send a note. Only the sender's own notes say something about this money.
            t.model_dump(
                mode="json", exclude_none=True, exclude=None if t.other in senders else {"memo"}
            )
            for t in behaviour.transfers
            if t.dir == "IN" and t.amount >= limits.NOTABLE_AMOUNT
        ][:20],
        "customer_says": [m.text for m in work.messages] + [s.text for s in work.statements],
    }
    if band is not Band.MEDIUM:
        return band, None
    question = (
        "Should this freeze be lifted? Here the effects are different. MORE: the customer's "
        "explanation fits the records, and the freeze is lifted for good. SAME or LESS: the "
        "freeze stays, and the customer can bring papers to the bank."
    )
    view = await judge_once(work, behaviour.account.account_id, question, facts, signals)
    return shifted(band, view["shift"]), view


async def _release(
    work: CaseWork, account: FullAccount, freeze: Freeze, payments: list[AccountTransfer]
) -> bool:
    """Start the release. False if the bank refused it and there is nothing better to send."""
    pool = EvidencePool(
        traces=[t.ref for t in payments],
        account_check=account.account_id,
        statements=[s.evidence_id for s in work.answers("SOURCE_OF_MONEY") if s.evidence_id],
    )
    tries = len(work.rejected("RELEASE_FREEZE", freeze.freeze_id))
    if tries >= MAX_TRIES:
        return False
    reason = "The money came from the customer's regular sender and fits the account"
    verdict = check_release(work.book, account.bank, freeze.freeze_id, freeze.amount, pool, reason)
    if verdict.release is None:
        return False
    request = verdict.release
    if tries:  # The bank wanted something else, so send everything we have
        everything = [*pool.traces, account.account_id, *pool.statements]
        request = ReleaseFreeze(freeze_id=freeze.freeze_id, reason=reason, evidence=everything)
    await work.start(request, f"{freeze.freeze_id}-{tries}")
    return True
