"""Plans a theft case from its stored state. Runs on every event and on the timer."""

import asyncio
from dataclasses import asdict, dataclass, field
from typing import Any

from app.actions.gate import EvidencePool, Verdict
from app.assess.behaviour import Behaviour
from app.assess.signals import Claims, Signal, band_of, score, shifted, theft_signals
from app.assess.weights import BAND_ORDER, Band
from app.cases import freezes as plan
from app.cases.claim import VerifiedClaim, police_report_ids, verify_claim
from app.cases.closing import RESULT_TYPES, CaseResult, close_case, is_last_chance
from app.cases.freezes import JudgedAccount
from app.cases.judging import judge_once
from app.cases.linking import link_cases
from app.cases.work import CaseWork
from app.city.schemas import FullAccount
from app.portal.corrections import similar_corrections
from app.rules.schemas import Evidence
from app.trace.follow import AccountTrail, Holds, Trail
from app.trace.lookup import MoneyTracer

SHOWN_TRANSFERS = 30
NOTHING_READ = "No model could read what the caller says, so nothing is frozen for good yet"


@dataclass
class Judgement:
    """One account with everything that led to its band."""

    judged: JudgedAccount
    signals: list[Signal]
    code_band: Band
    view: dict[str, Any] | None = None
    verdict: Verdict | None = None


@dataclass
class TheftPicture:
    claim: VerifiedClaim
    claims: Claims
    trail: Trail
    judgements: list[Judgement] = field(default_factory=list)


async def advance_theft(work: CaseWork) -> list[int]:
    """Returns other cases that share an account with this one since now."""
    tracer = MoneyTracer(
        work.services.sessions, work.services.city, work.run.id, work.run.city_run_id
    )
    claim = await verify_claim(tracer, work.messages, work.statements, work.now)
    if not claim.transfers:
        await _look_for_payment(work, claim)
        return []
    if claim.refs != work.case.reported_refs:
        await work.save_case(reported_refs=claim.refs)
        await work.step(
            "case",
            "CLAIM_VERIFIED",
            f"The records show {', '.join(claim.refs)}. {claim.note}".strip(),
        )

    claims = _claims(work, claim)
    await _ask_early(work, claim, claims)
    holds: Holds = {}
    for freeze in work.live_freezes():
        if freeze.status != "STARTING":
            holds.setdefault(freeze.account_id, []).append((freeze.made_at, freeze.amount))
    trail = await tracer.trace(claim.transfers, lambda name: _is_honest(tracer, work, name), holds)
    await _save_trail(work, trail)
    others, newly_linked = await link_cases(work, set(trail.accounts))

    picture = TheftPicture(claim, claims, trail)
    await _judge_all(work, tracer, picture, others)
    await _act(work, picture)
    is_unsure = any(j.code_band is Band.MEDIUM for j in picture.judgements)
    if is_unsure != work.case.is_unsure:
        await work.save_case(is_unsure=is_unsure)

    if is_last_chance(work) or not _open_points(work, picture):
        await close_case(work, _result(work, tracer, picture))
    else:
        await work.save_case(next_check_at=work.next_check())
    return newly_linked


async def _look_for_payment(work: CaseWork, claim: VerifiedClaim) -> None:
    """No verified transfer means no freeze. Ask, and refuse if nothing turns up."""
    await work.decide("CASE", "ASK_FOR_PAYMENT", claim.note or "No payment could be verified",
                      doubts=claim.contradictions)  # fmt: skip
    for info in ("TRANSACTION_ID", "AMOUNT_AND_TIME"):
        await plan.ask(work, info)
    waiting = any(work.is_waiting_for(info) for info in ("TRANSACTION_ID", "AMOUNT_AND_TIME"))
    if waiting and not is_last_chance(work):
        await work.save_case(next_check_at=work.next_check())
        return
    await close_case(
        work,
        CaseResult(
            outcome="REJECTED",
            reason="We asked, but no payment in the bank records matches the report",
            doubts=[claim.note, *claim.contradictions],
        ),
    )


def _claims(work: CaseWork, claim: VerifiedClaim) -> Claims:
    """The story as told last. A change of the story is a signal of its own."""
    story, source = "NOT_TOLD", []
    for message in work.messages:
        if message.understanding["story"] != "NOT_TOLD":
            story, source = message.understanding["story"], [message.message_id]
            break
    told = [s for s in work.statements if s.reading and s.status == "AVAILABLE"]
    changes = []
    for statement in told:
        reading = statement.reading or {}
        if reading["story"] != "NOT_TOLD":
            story, source = reading["story"], [*source, statement.evidence_id or ""]
        if reading["contradicts_earlier"]:
            changes.append(reading["contradiction"] or reading["summary"])
    _, wrong_reports = police_report_ids(work.statements, claim)
    return Claims(
        story=story,
        story_source=[name for name in source if name],
        statement_ids=[s.evidence_id for s in work.answers("HOW_IT_HAPPENED") if s.evidence_id],
        contradictions=claim.contradictions + wrong_reports,
        amount_differs=claim.amount_differs,
        story_changes=changes,
    )


async def _ask_early(work: CaseWork, claim: VerifiedClaim, claims: Claims) -> None:
    """Answers take minutes, and money leaves in minutes."""
    await plan.ask(work, "HOW_IT_HAPPENED")
    total = sum(transfer.amount for transfer in claim.transfers)
    is_theft = claims.story in ("TRICKED", "NO_PERMISSION", "NOT_TOLD")
    if is_theft and plan.rule_may_need_police_report(work, total):
        await plan.ask(work, "POLICE_REPORT")
    if claim.amount_differs or claim.contradictions:
        await plan.ask(work, "AMOUNT_AND_TIME")


def _behaviour(tracer: MoneyTracer, work: CaseWork, account_id: str) -> Behaviour:
    return Behaviour(tracer.accounts[account_id], tracer.histories[account_id], work.now)


def _is_honest(tracer: MoneyTracer, work: CaseWork, account_id: str) -> bool:
    behaviour = _behaviour(tracer, work, account_id)
    return behaviour.is_established_shop or behaviour.is_steady_agent


async def _judge_all(
    work: CaseWork, tracer: MoneyTracer, picture: TheftPicture, others: dict[str, list[str]]
) -> None:
    """Judge hop by hop, because where money came from is a signal. One hop runs in parallel."""
    bands: dict[str, Band] = {}
    accounts = [a for a in picture.trail.accounts.values() if a.account_id in tracer.accounts]
    for hop in sorted({account.hops for account in accounts}):
        found = await asyncio.gather(
            *[
                _judge(work, tracer, picture, account, others.get(account.account_id, []), bands)
                for account in accounts
                if account.hops == hop
            ]
        )
        for judgement in found:
            bands[judgement.judged.account_id] = judgement.judged.band
        picture.judgements += found


async def _judge(
    work: CaseWork, tracer: MoneyTracer, picture: TheftPicture, account: AccountTrail,
    other_victims: list[str], bands: dict[str, Band],
) -> Judgement:  # fmt: skip
    behaviour = _behaviour(tracer, work, account.account_id)
    details = behaviour.account
    senders = [
        bands[sender]
        for move in account.arrivals
        if (sender := move.transfer.from_account) in bands
    ]
    usual = work.book.usual_activity(account.bank, details.type)
    signals = theft_signals(
        behaviour, account, picture.claims,
        sender_band=max(senders, key=BAND_ORDER.index) if senders else None,
        other_victims=other_victims, usual=usual,
    )  # fmt: skip
    code_band = band_of(signals)
    if code_band is Band.HIGH and not _caller_was_read(work):
        code_band = Band.MEDIUM
    band = code_band
    view = None
    if code_band is Band.MEDIUM:
        facts = {
            "account": details.model_dump(mode="json", include={"type", "opened", "monthly"}),
            "latest_transfers": [
                t.model_dump(mode="json", exclude_none=True)
                for t in behaviour.transfers[:SHOWN_TRANSFERS]
            ],
            "stolen_money_path": [move.transfer.ref for move in account.arrivals],
            "verified": "The caller is logged in and owns the account the money left"
            if picture.claim.is_owner
            else "The caller does not own the account the money left",
            "caller_says": _told(work),
            "usual_for_type": usual.model_dump() if usual else None,
            "city_time": work.now.isoformat(),
        }
        question = "Is this account part of the theft that the caller reports?"
        corrections = await similar_corrections(
            work.services.sessions, account.bank, {s.name for s in signals}, work.case.id
        )
        view = await judge_once(work, account.account_id, question, facts, signals, corrections)
        band = shifted(band, view["shift"])
    return Judgement(
        JudgedAccount(account, details, band, _pool(work, picture.claim, account),
                      ends_trail=_is_honest(tracer, work, account.account_id)),
        signals, code_band, view,
    )  # fmt: skip


def _caller_was_read(work: CaseWork) -> bool:
    """False while every model is down. Then the records alone never justify a lasting freeze."""
    return any(m.understanding.get("is_read", True) for m in work.messages) or any(
        s.reading for s in work.statements
    )


def _told(work: CaseWork) -> list[str]:
    return [m.text for m in work.messages] + [s.text for s in work.statements if s.text]


def _pool(work: CaseWork, claim: VerifiedClaim, account: AccountTrail) -> EvidencePool:
    return EvidencePool(
        traces=account.evidence,
        account_check=account.account_id,
        statements=[
            s.evidence_id for s in work.statements if s.status == "AVAILABLE" and s.evidence_id
        ][:3],
        police_reports=police_report_ids(work.statements, claim)[0],
        approvals={
            a.result["evidence_id"]: a.result["amount"]
            for a in work.actions
            if a.type == "ESCALATE"
            and a.account_id == account.account_id
            and a.result
            and a.result.get("status") == "APPROVED"
        },
    )


async def _act(work: CaseWork, picture: TheftPicture) -> None:
    """Freezes first. They can't wait for the rest."""
    for judgement in picture.judgements:
        judgement.verdict = await plan.plan_freeze(work, judgement.judged)
    by_account = {j.judged.account_id: j.judged for j in picture.judgements}
    for freeze in work.live_freezes():
        judged = by_account.get(freeze.account_id)
        if judged:
            await plan.settle_freeze(work, freeze, judged.band, judged.pool)
    for judgement in picture.judgements:
        await plan.watch(work, judgement.judged)
        if judgement.verdict and Evidence.POLICE_REPORT in judgement.verdict.missing:
            await plan.ask(work, "POLICE_REPORT")
        await _record(work, judgement)
    await plan.look_into_duplicates(work)


async def _record(work: CaseWork, judgement: Judgement) -> None:
    judged, verdict = judgement.judged, judgement.verdict
    view = judgement.view
    remains = judged.trail.remains
    strongest = sorted(judgement.signals, key=lambda s: -abs(s.weight))[:4]
    because = ". ".join(signal.reason for signal in strongest)
    alternatives = []
    if judged.band is Band.LOW or judged.ends_trail:
        decision = "NO_FREEZE"
        alternatives.append("Freezing anyway: a wrong freeze hurts an innocent person")
    elif verdict is None:
        running = [
            a for a in work.unfinished("REQUEST_FREEZE") if a.account_id == judged.account_id
        ]
        covered = work.live_freezes(judged.account_id) or running
        decision = "FREEZE" if covered else "NOTHING_LEFT"
    elif verdict.requests:
        decision = "FREEZE"
        alternatives.append("Freezing the whole balance: only traced money may be frozen")
    elif verdict.missing:
        decision = "WAIT_FOR_PROOF"
        because += f". Still missing: {', '.join(verdict.missing)}"
    else:
        decision = "CANNOT_FREEZE"
        because += f". {verdict.note}"
    if judged.band is Band.MEDIUM:
        alternatives.append("A permanent freeze: the evidence is not clear enough")
    await work.decide(
        judged.account_id, decision, because or "No sign of theft",
        score=score(judgement.signals), band=judged.band,
        signals=[asdict(signal) for signal in judgement.signals],
        model_view={**view, "code_band": judgement.code_band} if view else None,
        documents=[verdict.rule.basis] if verdict and verdict.rule else [],
        evidence=judged.trail.evidence,
        doubts=(view["doubts"] if view else [])
        + ([] if _caller_was_read(work) else [NOTHING_READ])
        + ([f"About {remains} Tk of stolen money is an estimate"] if remains else []),
        alternatives=alternatives,
    )  # fmt: skip


def _open_points(work: CaseWork, picture: TheftPicture) -> list[str]:
    """What could still change the result. While there is something, the case stays open."""
    points = [f"{a.type} is running" for a in work.unfinished(*RESULT_TYPES)]
    if work.is_waiting_for("HOW_IT_HAPPENED"):
        points.append("The caller hasn't told the story yet")
    points += [
        f"{f.freeze_id} is not permanent yet"
        for f in work.live_freezes()
        if f.kind == "TEMPORARY" or f.status != "ACTIVE"
    ]
    if any(Evidence.POLICE_REPORT in (j.verdict.missing if j.verdict else [])
           for j in picture.judgements) and work.is_waiting_for("POLICE_REPORT"):  # fmt: skip
        points.append("The police report is on its way")
    for judgement in picture.judgements:
        judged = judgement.judged
        if judged.ends_trail:
            continue
        open_amount = plan.still_to_freeze(work, judged)
        against = any(signal.weight < 0 for signal in judgement.signals)
        if open_amount >= plan.SMALLEST_FREEZE and not (judged.band is Band.LOW and against):
            points.append(f"Stolen money is still in {judged.account_id}")
    return points


async def _save_trail(work: CaseWork, trail: Trail) -> None:
    accounts = {
        name: {
            "bank": a.bank, "hops": a.hops, "arrived": a.arrived, "left": a.left,
            "remains": a.remains, "evidence": a.evidence,
        }
        for name, a in trail.accounts.items()
    }  # fmt: skip
    saved = {
        "source": trail.source, "stolen": trail.stolen, "cash_out": trail.cash_out,
        "lost_sight": trail.lost_sight, "returned": trail.returned,
        "assumption": trail.assumption, "accounts": accounts,
    }  # fmt: skip
    if saved == work.case.trail:
        return
    await work.save_case(trail=saved)
    places = ", ".join(f"{name} {a['remains']} Tk" for name, a in accounts.items() if a["remains"])
    await work.step(
        "trace", "MONEY_TRACED",
        f"{trail.stolen} Tk stolen, {trail.cash_out} Tk taken out as cash. "
        f"Still there: {places or 'nothing'}", accounts=accounts,
    )  # fmt: skip


def _result(work: CaseWork, tracer: MoneyTracer, picture: TheftPicture) -> CaseResult:
    trail = picture.trail
    suspects = [j for j in picture.judgements if j.judged.band is not Band.LOW]
    active = [f for f in work.freezes if f.status == "ACTIVE"]
    permanent = sum(f.amount for f in active if f.kind == "PERMANENT")
    temporary = sum(f.amount for f in active if f.kind == "TEMPORARY")
    names = {a.owner for a in tracer.accounts.values() if isinstance(a, FullAccount)}
    doubts = [d for j in picture.judgements for d in (j.view["doubts"] if j.view else [])]
    evidence = picture.claim.refs + [ref for a in trail.accounts.values() for ref in a.evidence]
    saved = permanent + trail.returned

    if not suspects and not active:
        first = picture.judgements[0]
        against = [s.reason for s in first.signals if s.weight < 0]
        reason = ". ".join(against) or "The records don't show enough signs of a theft"
        outcome = "REJECTED"
    else:
        outcome = "RECOVERED" if saved >= trail.stolen else "PARTIAL" if saved > 0 else "LOST"
        reason = (
            f"{trail.stolen} Tk was stolen, {permanent} Tk is frozen for good, "
            f"{trail.cash_out} Tk was taken out as cash"
        )
        if temporary:
            reason += f", and {temporary} Tk is only frozen for a short time"
    return CaseResult(
        outcome=outcome, reason=reason, stolen=trail.stolen, frozen=permanent,
        temporary=temporary, cash_out=trail.cash_out,
        evidence=evidence, documents=sorted({f.basis for f in active if f.basis}),
        doubts=doubts, other_names=names, is_owner=picture.claim.is_owner,
        accounts=[
            {"account": j.judged.account_id, "bank": j.judged.trail.bank,
             "judgement": j.judged.band, "stolen_money_arrived": j.judged.trail.arrived,
             "probably_remains": j.judged.trail.remains,
             "why": [s.reason for s in j.signals]}
            for j in picture.judgements
        ],
    )  # fmt: skip
