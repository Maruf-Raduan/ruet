"""Explains and closes a case. Code decides the outcome, a model only words it."""

from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select

from app.cases.work import CaseWork
from app.city.errors import CityError
from app.city.schemas import CloseCase, Outcome
from app.explain import report
from app.explain.freeze_claims import FreezeState
from app.explain.writer import CaseFacts, fixed_text, write_texts
from app.models import CaseStatus, Freeze

MARGIN_MINUTES = 3.0
MARGIN_SECONDS = 30.0  # Real time that the texts and the request may need
LAST_SECONDS = 12.0  # Close now, whatever is still running
REQUEST_SECONDS = 4.0
RESULT_TYPES = ("REQUEST_FREEZE", "CONFIRM_FREEZE", "RELEASE_FREEZE", "ESCALATE")


@dataclass
class CaseResult:
    outcome: Outcome
    reason: str
    stolen: int = 0
    frozen: int = 0
    temporary: int = 0
    cash_out: int = 0
    evidence: list[str] = field(default_factory=list)
    documents: list[str] = field(default_factory=list)
    doubts: list[str] = field(default_factory=list)
    accounts: list[dict[str, Any]] = field(default_factory=list)
    other_names: set[str] = field(default_factory=set)
    held: list[Any] = field(default_factory=list)  # The freeze that a customer wants lifted
    is_owner: bool = True


NEXT_STEPS = {
    "RECOVERED": "Make a police report (GD), take it to your branch with your receipts, and ask "
    "there how you can get the frozen money back.",
    "PARTIAL": "Make a police report (GD) and give your bank a copy. Never share a PIN or code.",
    "LOST": "Make a police report (GD) and give your bank a copy. Never share a PIN or code.",
    "REJECTED": "If it is about goods or a service, talk to the seller. If you have new "
    "information or proof, write to us again.",
    "DUPLICATE": "You don't need to do anything more. The first report covers it.",
    "RELEASED": "You can use the money again.",
    "RELEASE_REFUSED": "Visit your bank with papers that show where the money came from.",
}
# For a caller whose police report we already have
NEXT_STEPS_WITH_REPORT = {
    "RECOVERED": "We have your police report. Take a copy and your receipts to your branch, and "
    "ask there how you can get the frozen money back.",
    "PARTIAL": "We have your police report. Ask your branch what you can do about the rest. Never "
    "share a PIN or code.",
    "LOST": "We have your police report. Ask your branch what you can do next. Never share a PIN "
    "or code.",
}


def seconds_left(work: CaseWork, at: datetime | None = None) -> float:
    """Real seconds from `at`, or from now, to the end of the run."""
    if work.run.ends_at is None:
        return float("inf")
    city_minutes = (work.run.ends_at - (at or work.now)).total_seconds() / 60
    return city_minutes * (work.run.seconds_per_minute or 9)


async def seconds_for_model(work: CaseWork, reserve: float) -> float:
    """Real seconds a model may use before `reserve` seconds are left. It reads the clock again,
    because earlier calls in the same pass took time too."""
    now = await work.services.clock.now(work.run)
    return seconds_left(work, now) - reserve


def is_last_chance(work: CaseWork) -> bool:
    """Time to close, with enough margin for the texts and the request. A result that comes in
    time is still worth waiting for: it can turn a temporary freeze into a lasting one."""
    if work.run.ends_at is None:
        return False
    margin = max(MARGIN_MINUTES, MARGIN_SECONDS / (work.run.seconds_per_minute or 9))
    if work.now < work.run.ends_at - timedelta(minutes=min(margin, 10)):
        return False
    due = [a for a in work.unfinished(*RESULT_TYPES) if a.ready_at]
    comes_in_time = any(seconds_left(work, a.ready_at) >= LAST_SECONDS for a in due)
    return not comes_in_time or seconds_left(work) < LAST_SECONDS


async def close_case(work: CaseWork, result: CaseResult) -> None:
    first = work.messages[0]
    state = await stored_freezes(work, result)
    has_report = has_police_report(work)
    facts = CaseFacts(
        outcome=result.outcome,
        language=first.understanding["language"],
        is_owner=result.is_owner,
        for_caller=_for_caller(result, state, has_report),
        for_bank=_for_bank(work, result),
        own_accounts=work.own_accounts if result.is_owner else set(),
        other_names=result.other_names - {first.customer["name"]},
        freezes=state,
        has_police_report=has_report,
    )  # fmt: skip
    message, bank_report, problems = await write_texts(
        work.services.llm,
        facts,
        work.link,
        max(2.0, await seconds_for_model(work, REQUEST_SECONDS)),
    )
    latest = await stored_freezes(work, result)
    if latest != state:  # Writing takes time, and a freeze can change meanwhile
        message = fixed_text(replace(facts, freezes=latest))
        problems = [*problems, "the freezes changed while it was written"]
    statements = [s.evidence_id for s in work.statements if s.evidence_id]
    files = [f["id"] for holder in [*work.messages, *work.statements] for f in holder.files]
    evidence = list(dict.fromkeys(result.evidence + statements + files))
    closing = CloseCase(
        outcome=result.outcome, message_to_caller=message, report_to_bank=bank_report,
        evidence=evidence,
    )  # fmt: skip
    try:
        await work.services.city.close_case(work.run.city_run_id, work.case.city_case_id, closing)
    except CityError as error:
        # After a lost answer the case may be closed already.
        state = await work.services.city.get_run(work.run.city_run_id)
        case = next((c for c in state.cases if c.case_id == work.case.city_case_id), None)
        if case is None or case.closed_at is None:
            raise error
    await work.save_case(
        status=CaseStatus.CLOSED, outcome=result.outcome, closed_at=work.now,
        message_to_caller=message, report_to_bank=bank_report, next_check_at=None,
    )  # fmt: skip
    await work.decide(
        "CASE", result.outcome, result.reason, documents=result.documents, evidence=evidence,
        doubts=result.doubts
        + [f"A text of the model was not used: {problem}" for problem in problems],
    )  # fmt: skip


async def stored_freezes(work: CaseWork, result: CaseResult) -> FreezeState:
    """Read again each time, so that the customer hears what is stored at this moment."""
    if result.held:
        return FreezeState.of(result.held)
    async with work.services.sessions() as session:
        freezes = list(await session.scalars(select(Freeze).where(Freeze.case_id == work.case.id)))
    return FreezeState.of(freezes, 0 if result.outcome == "REJECTED" else result.stolen)


def _for_bank(work: CaseWork, result: CaseResult) -> dict[str, Any]:
    facts = {
        "reported": work.messages[0].understanding["summary"],
        "found": report.account_findings(result.accounts, result.outcome),
        "done": report.finished_actions(work.actions),
        "decided": report.OUTCOMES[result.outcome],
        "because": result.reason,
        **report.amounts(result.outcome, reported=result.stolen, frozen=result.frozen,
                         temporary=result.temporary, cash_out=result.cash_out),
        "documents": result.documents,
        "doubts": report.real_doubts([*report.unanswered(work.actions), *result.doubts]),
    }  # fmt: skip
    # A writer would turn an empty list into a remark of its own.
    return {name: value for name, value in facts.items() if value}


def has_police_report(work: CaseWork) -> bool:
    return any(
        (file.get("facts") or {}).get("kind") == "POLICE_REPORT"
        for holder in [*work.messages, *work.statements]
        for file in holder.files
    )


def next_step(outcome: str, has_report: bool) -> str:
    return (NEXT_STEPS_WITH_REPORT if has_report else {}).get(outcome, NEXT_STEPS[outcome])


def _for_caller(result: CaseResult, state: FreezeState, has_report: bool = False) -> dict[str, Any]:
    if not result.is_owner:
        return {
            "what_happened": "We received the report and are acting on it. We can't share "
            "details, because the account belongs to somebody else.",
            "next_step": "The account owner should contact their own bank and make a police "
            "report (GD).",
        }
    facts: dict[str, Any] = {"outcome": OUTCOME_IN_WORDS[result.outcome],
                             "next_step": next_step(result.outcome, has_report)}  # fmt: skip
    if state.permanent:
        facts["frozen_permanently_taka"] = state.permanent
    if state.temporary:
        facts["frozen_for_a_short_time_only_taka"] = state.temporary
    if not state.stolen:
        return facts
    facts["your_payment_taka"] = state.stolen
    if state.total or result.outcome == "LOST":
        facts["not_frozen_taka"] = max(0, state.stolen - state.total)
    else:
        facts["outcome"] = "Nothing is frozen, because money came back to your account"
        facts["next_step"] = next_step("PARTIAL", has_report)
    if state.temporary:
        facts["outcome"] = (
            "Part or all of the money is held for a short time only, because the proof for a "
            "lasting freeze is missing. It can still be lost"
        )
    return facts


OUTCOME_IN_WORDS = {
    "RECOVERED": "All of the stolen money is frozen permanently, so nobody can take it out",
    "PARTIAL": "Part of the stolen money is frozen permanently. The rest could not be frozen",
    "LOST": "The money had left before it could be frozen",
    "REJECTED": "The bank records don't show a theft that we can act on. Nothing was frozen",
    "DUPLICATE": "The same matter was already reported and handled",
    "RELEASED": "The payment was checked and the freeze is lifted",
    "RELEASE_REFUSED": "The freeze stays. What you told us doesn't match the bank records well "
    "enough",
}
