"""Cases and freezes, cut to what the viewer may see."""

from datetime import datetime, timedelta
from decimal import Decimal
from enum import StrEnum
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Case, CaseKind, CaseLink, CaseStatus, Document
from app.portal.access import Item, Viewer, may_read_document, visible_case
from app.portal.auth import DataViewer, Db
from app.portal.case_file import LIVE, CaseFile, load_case_files
from app.portal.corrections import corrections_of
from app.rules.library import documents_of_run
from app.rules.select import BANKS

MAX_CASES = 300
ENDING_SOON = timedelta(minutes=10)  # City time
SMALL_AMOUNT = 100
FREEZING, LIFTING = {"FREEZE", "TEMPORARY_FREEZE", "CONFIRM", "CHANNEL"}, {"RELEASE"}

router = APIRouter(prefix="/api", tags=["cases"])


class Flag(StrEnum):
    """In the order of urgency."""

    ENDING_SOON = "ENDING_SOON"
    MOVING = "MOVING"
    FAILED = "FAILED"
    UNSURE = "UNSURE"


class CaseRow(BaseModel):
    id: int
    city_case_id: str
    run_id: int
    city_run_id: str
    kind: str
    status: str
    outcome: str | None
    bank: str
    opened_at: datetime
    closed_at: datetime | None
    city_now: datetime
    money: dict[str, int]
    judged_stolen: bool
    flags: list[Flag]
    next_freeze_end: datetime | None
    what_happened: list[str]


class LinkedCase(BaseModel):
    id: int
    city_case_id: str
    kind: str
    account_id: str
    status: str
    outcome: str | None


class CaseDetail(CaseRow):
    llm_cost_usd: Decimal
    accounts: list[Item]
    freezes: list[Item]
    messages: list[Item]
    decisions: list[Item]
    timeline: list[Item]
    linked: list[LinkedCase]
    report_to_bank: str | None


class MoneyMap(BaseModel):
    accounts: list[Item]
    transfers: list[Item]
    freezes: list[Item]
    cash_out: int
    lost_sight: int
    judged_stolen: bool
    assumption: str | None


class FreezeRow(BaseModel):
    case_id: int
    city_case_id: str
    city_run_id: str
    city_now: datetime
    freeze: Item


@router.get("/cases")
async def list_cases(
    viewer: DataViewer,
    sessions: Db,
    run: int | None = None,
    status: CaseStatus | None = None,
    flag: Flag | None = None,
) -> list[CaseRow]:
    """Urgent cases first, then other open ones, then closed ones."""
    async with sessions() as session:
        found = await _visible(session, viewer, run, status)
    rows = [CaseRow(**_row(viewer, file, parts)) for file, parts in found]
    return sorted(
        [row for row in rows if flag is None or flag in row.flags],
        key=lambda row: (_urgency(row), -row.opened_at.timestamp(), -row.id),
    )


@router.get("/cases/{case_id}")
async def show_case(case_id: int, viewer: DataViewer, sessions: Db) -> CaseDetail:
    async with sessions() as session:
        file, parts = await _one(session, viewer, case_id)
        linked = await _linked(session, viewer, file.case)
        corrections = await corrections_of(session, case_id)
    library = await documents_of_run(sessions, file.run.id)
    for decision in parts["decisions"]:
        decision["documents"] = _passages(viewer, library, decision)
        decision["corrections"] = corrections.get(decision["id"], [])
    sides = file.caller_banks | {account["bank"] for account in file.trail_accounts.values()}
    return CaseDetail(
        **_row(viewer, file, parts),
        llm_cost_usd=file.cost_usd,
        accounts=parts["accounts"],
        freezes=parts["freezes"],
        messages=parts["messages"],
        decisions=parts["decisions"],
        timeline=_timeline(parts),
        linked=linked,
        # The report describes every account on the trail.
        report_to_bank=file.case.report_to_bank
        if viewer.is_admin or sides <= {viewer.bank}
        else None,
    )


@router.get("/cases/{case_id}/money-map")
async def show_money_map(case_id: int, viewer: DataViewer, sessions: Db) -> MoneyMap:
    async with sessions() as session:
        file, parts = await _one(session, viewer, case_id)
    return MoneyMap(
        accounts=parts["accounts"],
        transfers=parts["transfers"],
        freezes=parts["freezes"],
        cash_out=file.trail.get("cash_out", 0),
        lost_sight=file.trail.get("lost_sight", 0),
        judged_stolen=file.judged_stolen,
        # It explains how we follow stolen money.
        assumption=file.trail.get("assumption") if file.judged_stolen else None,
    )


@router.get("/freezes")
async def list_freezes(viewer: DataViewer, sessions: Db, run: int | None = None) -> list[FreezeRow]:
    """Live freezes first, the one that ends first on top."""
    async with sessions() as session:
        found = await _visible(session, viewer, run)
    rows = [
        FreezeRow(
            case_id=file.case.id, city_case_id=file.case.city_case_id,
            city_run_id=file.run.city_run_id, city_now=file.now, freeze=freeze,
        )
        for file, parts in found
        for freeze in parts["freezes"]
    ]  # fmt: skip

    def order(row: FreezeRow) -> tuple[bool, float, float]:
        freeze = row.freeze
        ends = freeze["ends_at"].timestamp() if freeze["ends_at"] else float("inf")
        return freeze["status"] not in LIVE, ends, -freeze["starts_at"].timestamp()

    return sorted(rows, key=order)


# Loading


Found = tuple[CaseFile, dict[str, list[Item]]]


async def _visible(
    session: AsyncSession, viewer: Viewer, run: int | None, status: CaseStatus | None = None
) -> list[Found]:
    query = select(Case).order_by(Case.id.desc()).limit(MAX_CASES)
    if run is not None:
        query = query.where(Case.run_id == run)
    if status is not None:
        query = query.where(Case.status == status)
    files = await load_case_files(session, await session.scalars(query))
    found = [(file, visible_case(viewer, file.parts())) for file in files]
    return [(file, parts) for file, parts in found if parts is not None]


async def _one(session: AsyncSession, viewer: Viewer, case_id: int) -> Found:
    """A case of other banks gives the same answer as one that doesn't exist."""
    case = await session.get(Case, case_id)
    if case is not None:
        [file] = await load_case_files(session, [case])
        parts = visible_case(viewer, file.parts())
        if parts is not None:
            return file, parts
    raise HTTPException(404, "No such case")


async def _linked(session: AsyncSession, viewer: Viewer, case: Case) -> list[LinkedCase]:
    """Cases about the same account. Only those the viewer may open too."""
    stored = await session.scalars(select(CaseLink).where(CaseLink.case_id == case.id))
    shared = {(link.other_case_id, link.account_id) for link in stored}
    others = {
        other.id: other
        for other in await session.scalars(
            select(Case).where(Case.run_id == case.run_id, Case.id != case.id).order_by(Case.id)
        )
    }
    # The case logic links thefts only. A request to lift a freeze belongs to the theft that
    # froze the account, so we find that pair here.
    for other in others.values():
        if CaseKind.RELEASE in (case.kind, other.kind):
            shared |= {(other.id, name) for name in _accounts_of(case) & _accounts_of(other)}
    files = await load_case_files(session, [others[number] for number in {n for n, _ in shared}])
    may_open = {file.case.id for file in files if visible_case(viewer, file.parts()) is not None}
    return [
        LinkedCase(
            id=number, city_case_id=others[number].city_case_id, kind=others[number].kind,
            account_id=account_id, status=others[number].status, outcome=others[number].outcome,
        )
        for number, account_id in sorted(shared)
        if number in may_open
    ]  # fmt: skip


def _accounts_of(case: Case) -> set[str]:
    return set((case.trail or {}).get("accounts", {})) | ({case.account_id} - {None})


# Shaping


def _row(viewer: Viewer, file: CaseFile, parts: dict[str, list[Item]]) -> dict[str, Any]:
    case, money = file.case, file.money()
    ends = [f["ends_at"] for f in parts["freezes"] if f["ends_at"] and f["kind"] == "TEMPORARY"]
    return {
        "id": case.id, "city_case_id": case.city_case_id, "run_id": case.run_id,
        "city_run_id": file.run.city_run_id, "kind": case.kind, "status": case.status,
        "outcome": case.outcome, "bank": case.bank, "opened_at": case.opened_at,
        "closed_at": case.closed_at, "city_now": file.now, "money": money,
        "judged_stolen": file.judged_stolen,
        "flags": _flags(file, parts, money), "next_freeze_end": min(ends, default=None),
        "what_happened": _what_happened(viewer, file, money),
    }  # fmt: skip


def _flags(file: CaseFile, parts: dict[str, list[Item]], money: dict[str, int]) -> list[Flag]:
    """From what the viewer may see, so that a flag gives nothing away."""
    flags = []
    if any(
        freeze["ends_at"] and timedelta(0) <= freeze["ends_at"] - file.now <= ENDING_SOON
        for freeze in parts["freezes"]
        if freeze["kind"] == "TEMPORARY"
    ):
        flags.append(Flag.ENDING_SOON)
    if file.is_open and money["loose"] >= SMALL_AMOUNT:
        flags.append(Flag.MOVING)
    # Only the last try counts: a request that worked the second time isn't a failure.
    last_tries = {
        (step["type"], step["account_id"] or step["text"]): step
        for step in parts["steps"]
        if step["kind"] == "ACTION"
    }
    if any(step["failed"] for step in last_tries.values()):
        flags.append(Flag.FAILED)
    latest = {decision["subject"]: decision for decision in parts["decisions"]}
    # `case.is_unsure` covers every bank's accounts, so it could tell too much.
    if any(decision["unsure"] for decision in latest.values()):
        flags.append(Flag.UNSURE)
    return flags


def _urgency(row: CaseRow) -> int:
    if row.status == CaseStatus.OPEN:
        return 0 if Flag.ENDING_SOON in row.flags else 1 if Flag.MOVING in row.flags else 2
    return 3 if Flag.ENDING_SOON in row.flags else 4


def _what_happened(viewer: Viewer, file: CaseFile, money: dict[str, int]) -> list[str]:
    """Two sentences. The first repeats the caller only to the caller's own bank."""
    case = file.case
    own = [m for m in file.messages if viewer.is_admin or m.bank == viewer.bank]
    told = own[0].understanding.get("summary") if own else None
    if case.kind == CaseKind.RELEASE:
        about = f" on {case.account_id}" if case.account_id else ""
        first = f"A customer of {case.bank} asked to lift a freeze{about}."
        second = {
            "RELEASED": "The freeze was lifted.",
            "RELEASE_REFUSED": "The freeze stays.",
        }.get(case.outcome or "", "We are checking where the money came from.")
        return [_sentence(told) or first, second]
    if not file.trail:
        first = f"A customer of {case.bank} reported a theft."
        second = (
            "We have not found the payment in the bank records yet."
            if file.is_open
            else "The case was closed without a trace."
        )
        return [_sentence(told) or first, second]
    first = f"A customer of {case.bank} reported {money['stolen']:,} Tk stolen."
    if not file.judged_stolen:
        return [_sentence(told) or first, "We did not judge the money stolen. Nothing is frozen."]
    count = len(file.trail_accounts)
    banks = sorted({account["bank"] for account in file.trail_accounts.values()})
    where = f"{count} account{'' if count == 1 else 's'} at {_listed(banks)}" if count else "cash"
    parts = [
        f"{money['frozen']:,} Tk is frozen" if money["frozen"] else "",
        f"{money['temporary']:,} Tk is frozen for a short time" if money["temporary"] else "",
        f"{money['lost']:,} Tk is gone" if money["lost"] else "",
        f"{money['returned']:,} Tk came back" if money["returned"] else "",
        f"{money['loose']:,} Tk is not frozen" if money["loose"] else "",
    ]
    now = _listed([part for part in parts if part])
    return [_sentence(told) or first, f"The money went to {where}: {now}."]


def _sentence(text: str | None) -> str | None:
    text = (text or "").strip()
    return text if not text or text[-1] in ".!?।" else f"{text}."


def _listed(words: list[str]) -> str:
    return " and ".join([", ".join(words[:-1]), words[-1]]) if len(words) > 1 else "".join(words)


def _timeline(parts: dict[str, list[Item]]) -> list[Item]:
    """Built from parts that are already cut, in the order things happened."""
    items = list(parts["steps"])
    for message in parts["messages"]:
        asked = message.get("asked", "").replace("_", " ").lower()
        texts = {
            "MESSAGE": "A customer wrote",
            "ANSWER": f"The caller's answer: {asked}",
            "REPLY": "We told the caller the result",
        }
        has_nothing = message["kind"] == "ANSWER" and not message["text"]
        items.append(
            {"at": message["at"], "bank": message["bank"], "kind": "MESSAGE", "own": True,
             "text": texts[message["kind"]], "failed": False, "is_empty": has_nothing,
             "is_reply": message["kind"] == "REPLY",
             "result": message.get("summary") or message["text"] or "Nothing to give"}
        )  # fmt: skip
    for decision in parts["decisions"]:
        items.append(
            {"at": decision["at"], "bank": decision["bank"], "kind": "DECISION", "own": True,
             "text": decision["decision"], "subject": decision["subject"],
             "decision_id": decision["id"], "result": None, "failed": False}
        )  # fmt: skip
    for freeze in parts["freezes"]:
        if not freeze["own"]:  # Our own requests are in the steps already
            items.append(
                {"at": freeze["starts_at"], "bank": freeze["bank"], "kind": "FREEZE", "own": False,
                 "text": f"{freeze['amount']:,} Tk frozen in {freeze['account_id']}",
                 "result": freeze["status"], "failed": False}
            )  # fmt: skip
    order = ["CASE", "MESSAGE", "TRACE", "DECISION", "ACTION", "FREEZE"]

    def place(item: Item) -> tuple[datetime, int, int]:
        """Within one minute a case ends with its decision, then our reply, then the closing."""
        ending = 2 if item["text"] == "Case closed" else 1 if item.get("is_reply") else 0
        return item["at"], ending, order.index(item["kind"])

    return sorted(items, key=place)


def _passages(viewer: Viewer, library: list[Document], decision: Item) -> list[Item]:
    """The rules behind a decision, word for word. A rule can name another document as basis."""
    topics = LIFTING if "RELEASE" in decision["decision"] else FREEZING
    found = []
    for basis in decision.get("documents", []):
        for document in library:
            rules = [
                rule
                for rule in (document.extraction or {}).get("rules", [])
                if basis in (rule.get("basis"), document.document_id) and rule["topic"] in topics
            ]
            if not may_read_document(viewer, document.issuer, BANKS):
                continue
            if rules or document.document_id == basis:
                found.append(
                    {"id": document.id, "document_id": document.document_id,
                     "title": document.title, "passages": [rule["passage"] for rule in rules]}
                )  # fmt: skip
    return found
