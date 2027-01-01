"""Checks what callers say about a stolen payment against the bank records."""

import asyncio
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from app.assess import weights as limits
from app.city.errors import CityError
from app.models import Message, Statement
from app.trace.graph import CASH, Transfer
from app.trace.lookup import MoneyTracer

REF = re.compile(r"\bTX-\d+\b")
AMOUNT_TOLERANCE = 0.05
SAME_EVENT = timedelta(hours=2)


@dataclass
class VerifiedClaim:
    """`transfers` are the stolen ones we found in the records. Empty: nothing verified yet."""

    transfers: list[Transfer] = field(default_factory=list)
    is_owner: bool = False  # Somebody who wrote owns the account the money left
    contradictions: list[str] = field(default_factory=list)
    amount_differs: str | None = None
    note: str = ""

    @property
    def refs(self) -> list[str]:
        return [transfer.ref for transfer in self.transfers]


def _claimed(messages: list[Message], statements: list[Statement], field_name: str) -> list[Any]:
    """Values the callers gave, from messages, answers and files, without repeats."""
    readings: list[dict[str, Any]] = [message.understanding for message in messages]
    readings += [statement.reading for statement in statements if statement.reading]
    for holder in [*messages, *statements]:
        readings += [file["facts"] for file in holder.files if file["facts"]]
    return list(
        dict.fromkeys(value for reading in readings for value in reading.get(field_name, []))
    )


def _payment_count(messages: list[Message], statements: list[Statement]) -> int | None:
    readings = [m.understanding for m in messages] + [s.reading or {} for s in statements]
    counts = [reading.get("number_of_payments") for reading in readings]
    return max((count for count in counts if count), default=None)


def claimed_refs(messages: list[Message], statements: list[Statement]) -> list[str]:
    chosen = [message.transfer_ref for message in messages if message.transfer_ref]
    texts = [message.text for message in messages] + [s.text for s in statements]
    written = [ref for text in texts for ref in REF.findall(text)]
    read = [ref for ref in _claimed(messages, statements, "transfer_ids") if REF.fullmatch(ref)]
    return list(dict.fromkeys(chosen + written + read))


async def verify_claim(
    tracer: MoneyTracer, messages: list[Message], statements: list[Statement], now: datetime
) -> VerifiedClaim:
    own = {name for message in messages for name in message.customer["accounts"]}
    amounts = [a for a in _claimed(messages, statements, "amounts") if a > 0]
    claims_own_money = any(m.understanding["whose_money"] == "OWN" for m in messages)
    claim = VerifiedClaim()

    for ref in claimed_refs(messages, statements):
        try:
            transfer = await tracer.transfer(ref)
        except CityError as error:
            if error.status != 404:
                raise
            claim.contradictions.append(f"The records have no transfer {ref}")
            continue
        if transfer.from_account in own:
            claim.is_owner = True
            claim.transfers.append(transfer)
        elif transfer.to_account in own:
            claim.contradictions.append(
                f"{ref} came into the caller's account, it did not leave it"
            )
        elif transfer.from_account != CASH:
            # Anyone may report a theft from someone else's account.
            if claims_own_money:
                claim.contradictions.append(f"{ref} did not leave an account of the caller")
            claim.transfers.append(transfer)

    if not claim.transfers and own:
        claim = await _search(tracer, own, amounts, _claimed(messages, statements, "accounts"),
                              claim, now)  # fmt: skip
    if claim.transfers:
        source = claim.transfers[0].from_account
        claim.transfers = [t for t in claim.transfers if t.from_account == source]
        if claim.is_owner:
            await _add_same_event(tracer, claim, amounts, _payment_count(messages, statements))
        _compare_amounts(claim, amounts)
    return claim


async def _search(
    tracer: MoneyTracer, own: set[str], amounts: list[int], accounts: list[str],
    claim: VerifiedClaim, now: datetime,
) -> VerifiedClaim:  # fmt: skip
    """Look for the payment in the caller's own accounts. Use it only if one clearly fits."""
    ledgers = await asyncio.gather(*[tracer.ledger(name) for name in sorted(own)])
    recent = [
        (ledger, t)
        for ledger in ledgers
        for t in ledger.transfers
        if t.from_account == ledger.account_id
        and t.to_account not in own | {CASH}
        and t.at > now - timedelta(hours=limits.RECENT_HOURS)
    ]
    named = [t for _, t in recent if t.to_account in accounts]
    fitting = named or [t for _, t in recent if any(_close(t.amount, a) for a in amounts)]
    if not fitting and not amounts:
        fitting = [
            t
            for ledger, t in recent
            if t.amount >= limits.NOTABLE_AMOUNT
            and not any(
                t.to_account in (old.to_account, old.from_account)
                for old in ledger.transfers
                if old.at < t.at
            )
        ]
    if len(fitting) == 1:
        claim.transfers, claim.is_owner = fitting, True
        claim.note = f"Found {fitting[0].ref} as the only payment that fits"
    else:
        claim.note = f"{len(fitting)} payments in the caller's accounts fit the story"
    return claim


async def _add_same_event(
    tracer: MoneyTracer, claim: VerifiedClaim, amounts: list[int], count: int | None
) -> None:
    """A thief often takes money in several payments. Add the others that came close together,
    if the caller's number of payments or total fits the group and not the one payment."""
    first = claim.transfers[0]
    known = [t.amount for t in claim.transfers]
    fits = any(_close(found, a) for found in [*known, sum(known)] for a in amounts)
    if fits and (count is None or count <= len(known)):
        return
    assert first.from_account is not None
    ledger = await tracer.ledger(first.from_account)
    earlier = {
        name
        for t in ledger.transfers
        if t.at < first.at - SAME_EVENT
        for name in (t.from_account, t.to_account)
    }
    close_by = [
        t
        for t in ledger.transfers
        if t.from_account == first.from_account
        and t.to_account != CASH
        and t.amount >= limits.NOTABLE_AMOUNT
        and abs(t.at - first.at) <= SAME_EVENT
        and (t.to_account == first.to_account or t.to_account not in earlier)
    ]
    same_receiver = [t for t in close_by if t.to_account == first.to_account]
    for group in (same_receiver, close_by):
        total = sum(t.amount for t in group)
        if len(group) > len(known) and (
            len(group) == count or any(_close(total, a) for a in amounts)
        ):
            claim.transfers = group
            claim.note = f"{len(group)} payments close together fit the caller's story"
            return


def _compare_amounts(claim: VerifiedClaim, amounts: list[int]) -> None:
    total = sum(t.amount for t in claim.transfers)
    possible = [total, *[t.amount for t in claim.transfers]]
    if amounts and not any(_close(found, a) for found in possible for a in amounts):
        claim.amount_differs = f"The caller says {amounts[0]} Tk, the record shows {total} Tk"


def _close(found: int, claimed: int) -> bool:
    return abs(found - claimed) <= AMOUNT_TOLERANCE * max(found, claimed)


def police_report_ids(
    statements: list[Statement], claim: VerifiedClaim
) -> tuple[list[str], list[str]]:
    """Ids of police reports that match the records, and what is wrong with the others."""
    good, wrong = [], []
    for statement in statements:
        for file in statement.files:
            facts = file["facts"]
            if facts is None or facts["kind"] != "POLICE_REPORT":
                continue
            refs = [ref for ref in facts["transfer_ids"] if REF.fullmatch(ref)]
            total = sum(t.amount for t in claim.transfers)
            right_ref = not refs or any(ref in claim.refs for ref in refs)
            possible = [total, *[t.amount for t in claim.transfers]]
            right_amount = not facts["amounts"] or any(a in possible for a in facts["amounts"])
            if (refs or facts["amounts"]) and right_ref and right_amount:
                good.append(file["id"])
            else:
                wrong.append(f"The police report {file['id']} does not match the transfer records")
    return good, wrong
