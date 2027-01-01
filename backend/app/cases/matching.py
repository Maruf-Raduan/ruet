"""Finds the case that a new report belongs to: the same theft, told again."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Case, CaseKind, Message


async def find_same_theft(session: AsyncSession, message: Message) -> Case | None:
    """The newest case about the same transfer, or the same victim with a fitting amount."""
    rows = (
        await session.execute(
            select(Case, Message)
            .join(Message, Message.case_id == Case.id)
            .where(Case.run_id == message.run_id, Case.kind == CaseKind.THEFT,
                   Message.id != message.id, Case.outcome.is_distinct_from("DUPLICATE"))
            .order_by(Case.id.desc(), Message.id)
        )
    ).all()  # fmt: skip
    refs = _refs(message)
    for case, earlier in rows:
        if refs & (_refs(earlier) | set(case.reported_refs)):
            return case
    for case, earlier in rows:
        # Two different payments of the same victim can be two different thefts.
        different_payment = refs and (_refs(earlier) or case.reported_refs)
        if not different_payment and _same_victim(message, earlier) and _amounts_fit(
            message, earlier, case
        ):  # fmt: skip
            return case
    return None


def _refs(message: Message) -> set[str]:
    chosen = [message.transfer_ref] if message.transfer_ref else []
    return {*chosen, *message.understanding["transfer_ids"]}


def _same_victim(new: Message, earlier: Message) -> bool:
    shared = set(_victim_accounts(new)) & set(_victim_accounts(earlier))
    names = {_victim_name(new), _victim_name(earlier)}
    return bool(shared) or len(names) == 1


def _victim_accounts(message: Message) -> list[str]:
    told = message.understanding
    names_a_victim = told["victim_name"] or told["accounts"]
    if told["whose_money"] == "SOMEONE_ELSE" and names_a_victim:
        return told["accounts"]
    return message.customer["accounts"]


def _victim_name(message: Message) -> str:
    """Names tell only when somebody else reports. Each message without one stays unique."""
    understanding = message.understanding
    if understanding["whose_money"] == "SOMEONE_ELSE":
        return (understanding["victim_name"] or message.message_id).strip().lower()
    return message.customer["name"].strip().lower()


def _amounts_fit(new: Message, earlier: Message, case: Case) -> bool:
    known = set(earlier.understanding["amounts"])
    if case.trail:
        known.add(case.trail["stolen"])
    claimed = new.understanding["amounts"]
    if not known or not claimed:
        return True
    return any(abs(a - b) <= 0.05 * max(a, b) for a in claimed for b in known)
