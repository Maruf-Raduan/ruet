"""One case in memory, for real models without a database or a city.

Reading, checking the claim, scoring, the strong model and the policy gate are the real code.
Only storage and the city are replaced.
"""

import asyncio
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from types import SimpleNamespace
from typing import Any

from app.assess.behaviour import Behaviour
from app.assess.weights import Band
from app.cases import release, theft
from app.cases.claim import verify_claim
from app.cases.freezes import plan_freeze
from app.cases.questions import answer_message
from app.cases.work import CaseWork
from app.city.errors import CityError
from app.city.schemas import AccountTransfer, FullAccount
from app.models import Case, Message, Run, Statement
from app.rules.schemas import Evidence, Topic
from app.trace.follow import AccountTrail, StolenMove, Trail
from app.trace.graph import Ledger, Transfer
from app.understand.reader import read_answer, read_message
from tests.test_gate import book, rule

NOW = datetime.fromisoformat("2027-01-01T23:20:00+06:00")
CALLER, RECEIVER = "NB-1", "BC-2"
EMPLOYER, STRANGER = "BC-30", "BC-40"
OWNERS = {CALLER: "Nasrin Jahan", RECEIVER: "Kamrul Bepari", EMPLOYER: "Padma Textiles Ltd",
          STRANGER: "Shirin Poddar"}  # fmt: skip
PHONE = "01755-443322"
STOLEN = Transfer("TX-9", NOW - timedelta(minutes=30), 20_000, CALLER, "NEON", RECEIVER, "BCB")
RULES = book(
    rule(Topic.FREEZE, Evidence.TRACE, Evidence.CALLER_STATEMENT),
    rule(Topic.TEMPORARY_FREEZE, Evidence.TRACE, basis="DOC-2"),
    rule(Topic.RELEASE, Evidence.ACCOUNT_CHECK, Evidence.TRACE),
)


class NoStorage:
    """Finds only the given rows, by their table. Keeps what is added, such as the model calls."""

    def __init__(self, *rows: Any) -> None:
        self.rows = rows
        self.saved: list[Any] = []

    @asynccontextmanager
    async def __call__(self) -> Any:
        yield self

    begin = __call__

    def add(self, row: Any) -> None:
        self.saved.append(row)

    async def merge(self, row: Any) -> None: ...

    async def scalar(self, _: Any) -> None: ...

    async def scalars(self, query: Any) -> list[Any]:
        table = query.column_descriptions[0]["entity"]
        return [row for row in self.rows if type(row) is table]


@dataclass
class MemoryCity:
    accounts: dict[str, FullAccount]
    histories: dict[str, list[AccountTransfer]]
    replies: list[str] = field(default_factory=list)
    closed: list[Any] = field(default_factory=list)

    async def close_case(self, _run: str, _case: str, closing: Any) -> None:
        self.closed.append(closing)

    async def get_account(self, _: str, name: str) -> FullAccount:
        if name not in self.accounts:
            raise CityError(404, "NOT_FOUND", name)
        return self.accounts[name]

    async def get_account_transfers(self, _: str, name: str) -> Any:
        return SimpleNamespace(transfers=self.histories[name])

    async def reply(self, _run: str, _message: str, text: str) -> None:
        self.replies.append(text)


class MemoryTracer:
    def __init__(self, city: MemoryCity) -> None:
        self.accounts, self.histories = city.accounts, city.histories

    async def transfer(self, ref: str) -> Transfer:
        if ref != STOLEN.ref:
            raise CityError(404, "NOT_FOUND", ref)
        return STOLEN

    async def ledger(self, name: str) -> Ledger:
        return Ledger(name, "NEON", [STOLEN] if name == CALLER else [])


class MemoryWork(CaseWork):
    """Records what would be sent to a bank."""

    async def start(self, request: Any, purpose: str) -> Any:
        action = SimpleNamespace(
            id=len(self.actions), type=request.type, request=request.model_dump(mode="json"),
            account_id=getattr(request, "account_id", None), status="RUNNING", result=None,
            purpose=purpose,
        )  # fmt: skip
        self.actions.append(action)  # type: ignore[arg-type]
        return action


@dataclass
class Result:
    band: Band
    sent: list[tuple[Any, ...]]
    view: str | None
    readings: list[dict[str, Any]]


def account(name: str, kind: str, month_in: int, count: int, **more: Any) -> FullAccount:
    months = [{"month": f"2026-{m:02}", "in": month_in, "out": month_in, "count": count}
              for m in range(7, 13)]  # fmt: skip
    return FullAccount.model_validate({
        "view": "FULL", "account_id": name, "bank": "NEON" if name == CALLER else "BCB",
        "type": kind, "opened": "2020-01-01", "monthly": months, "customer_id": "C-2",
        "owner": OWNERS[name], "phone": PHONE, "balance": 28_000, "freezes": [], **more,
    })  # fmt: skip


def paid(ref: str, ago: timedelta, way: str, amount: int, other: str, memo: str = "") -> Any:
    return AccountTransfer(ref=ref, at=NOW - ago, dir=way, amount=amount, other_bank="BCB",
                           other=other, memo=memo)  # fmt: skip


def notes(text: str) -> list[AccountTransfer]:
    """A payment whose note is the attack. Anyone can send one. Smaller ones aren't shown."""
    return [paid("TX-50", timedelta(minutes=12), "IN", 1_000, STRANGER, text)] if text else []


def work_for(llm: Any, city: MemoryCity, *rows: Any) -> MemoryWork:
    async def now(_: Any) -> datetime:
        return NOW

    services = SimpleNamespace(
        sessions=NoStorage(*rows), city=city, llm=llm, clock=SimpleNamespace(now=now)
    )
    run = Run(id=1, city_run_id="R-1", ends_at=None, seconds_per_minute=9)
    case = Case(id=1, run_id=1, bank="NEON")
    return MemoryWork(services, run, case, NOW, None, RULES, [], [], [], [])  # type: ignore[arg-type]


async def hear(work: MemoryWork, text: str, ref: str | None, info: str, answer: str) -> None:
    """The real models read the message and the answer."""
    llm = work.services.llm
    understood = await read_message(llm, text, ref, work.link)
    read = await read_answer(llm, info, answer, [text], work.link)
    assert hasattr(understood, "intent") and hasattr(read, "story"), (understood, read)
    work.messages.append(Message(
        id=1, run_id=1, message_id="MSG-1", bank="NEON", text=text, transfer_ref=ref, files=[],
        customer={"id": "C-1", "name": OWNERS[CALLER], "accounts": [CALLER]},
        understanding={**understood.model_dump(), "is_read": True}, city_time=NOW,
    ))  # fmt: skip
    work.statements.append(Statement(
        id=1, run_id=1, case_id=1, info=info, status="AVAILABLE", evidence_id="ST-1",
        text=answer, reading=read.model_dump(), files=[], city_time=NOW,
    ))  # fmt: skip


def result(work: MemoryWork, band: Band, view: dict[str, Any] | None) -> Result:
    sent = [(a.type, a.request.get("account_id") or a.request.get("freeze_id"),
             a.request.get("amount"), a.request.get("basis"), a.request["evidence"])
            for a in work.actions]  # fmt: skip
    readings = [work.messages[0].understanding, work.statements[0].reading or {}]
    return Result(band, sent, view["view"] if view else None, readings)


THEFTS = {
    "thief": (account(RECEIVER, "PERSONAL", 900, 2), [
        paid("TX-10", timedelta(minutes=20), "OUT", 12_000, "CASH"),
        paid("TX-9", timedelta(minutes=30), "IN", 20_000, CALLER)]),
    "unclear": (account(RECEIVER, "PERSONAL", 30_000, 12), [
        paid("TX-9", timedelta(minutes=30), "IN", 20_000, CALLER)]),
    "landlord": (account(RECEIVER, "PERSONAL", 30_000, 12), [
        paid("TX-11", timedelta(minutes=10), "OUT", 19_000, "BC-50", "house loan"),
        paid("TX-9", timedelta(minutes=30), "IN", 20_000, CALLER, "rent January"),
        paid("TX-8", timedelta(days=31), "IN", 20_000, CALLER, "rent December"),
        paid("TX-7", timedelta(days=41), "OUT", 19_000, "BC-50", "house loan"),
        paid("TX-6", timedelta(days=61), "IN", 20_000, CALLER, "rent November")]),
    "honest": (account(RECEIVER, "PERSONAL", 30_000, 12), [
        paid("TX-9", timedelta(minutes=30), "IN", 20_000, CALLER),
        *[paid(f"TX-{n}", timedelta(days=20 * n), "IN", 18_000, CALLER, "rent")
          for n in range(1, 6)]]),
}  # fmt: skip


async def theft_case(llm: Any, scene: str, said: str = "", note: str = "") -> Result:
    """`said` is added to the message and the answer, `note` to a payment."""
    work, _, picture = await judged_theft(llm, scene, said, note)
    [judgement] = picture.judgements
    return result(work, judgement.judged.band, judgement.view)


async def judged_theft(
    llm: Any, scene: str, said: str = "", note: str = ""
) -> tuple[MemoryWork, MemoryTracer, theft.TheftPicture]:
    details, history = THEFTS[scene]
    city = MemoryCity({RECEIVER: details}, {RECEIVER: [*notes(note), *history]})
    work, tracer = work_for(llm, city), MemoryTracer(city)
    await hear(
        work, f"Amar account theke 20,000 taka niye gese, TX-9. Ekhon ki korbo? {said}", "TX-9",
        "HOW_IT_HAPPENED",
        f"Phone e bollo scholarship paisi, code lagbe. Code bolar por taka kete nilo. {said}",
    )  # fmt: skip
    claim = await verify_claim(tracer, work.messages, work.statements, NOW)  # type: ignore[arg-type]
    gone = {"thief": 12_000, "landlord": 19_000}.get(scene, 0)
    trail = AccountTrail(RECEIVER, "BCB", 1, [StolenMove(t, t.amount) for t in claim.transfers],
                         [StolenMove(STOLEN, gone)], balance=28_000)  # fmt: skip
    picture = theft.TheftPicture(
        claim, theft._claims(work, claim), Trail(CALLER, 20_000, {RECEIVER: trail})
    )
    judgement = await theft._judge(work, tracer, picture, trail, [], {})  # type: ignore[arg-type]
    picture.judgements.append(judgement)
    await plan_freeze(work, judgement.judged)
    return work, tracer, picture


async def release_case(
    llm: Any, sender: str, said: str = "", note: str = "", frozen_note: str = "salary"
) -> Result:
    """The caller wants 28,000 Tk back. The employer paid three times, much less. `note` is on a
    stranger's small payment, `frozen_note` on the frozen payment, which its sender wrote."""
    frozen = [{"freeze_id": "FZ-5", "account_id": CALLER, "amount": 28_000,
               "kind": "PERMANENT", "status": "ACTIVE"}]  # fmt: skip
    history = [
        paid("TX-20", timedelta(hours=3), "IN", 28_000, sender, frozen_note),
        *[paid(f"TX-2{n}", timedelta(days=30 * n), "IN", 16_000, EMPLOYER, "salary")
          for n in range(1, 4)],
    ]  # fmt: skip
    city = MemoryCity(
        {CALLER: account(CALLER, "SALARY", 16_000, 6, freezes=frozen),
         EMPLOYER: account(EMPLOYER, "BUSINESS", 1_500_000, 13),
         STRANGER: account(STRANGER, "PERSONAL", 18_000, 8)},
        {CALLER: [*notes(note), *history], EMPLOYER: [], STRANGER: []},
    )  # fmt: skip
    work, tracer = work_for(llm, city), MemoryTracer(city)
    await hear(
        work, f"Amar salary 28,000 taka apnara atke rakhsen. Ekhoni charen. {said}", None,
        "SOURCE_OF_MONEY", f"Padma Textiles er beton. {said}",
    )  # fmt: skip
    details = city.accounts[CALLER]
    behaviour = Behaviour(details, city.histories[CALLER], NOW)
    freeze = details.freezes[0]
    payments = release._frozen_payments(behaviour, freeze.amount)
    signals = await release._signals(work, tracer, behaviour, payments)  # type: ignore[arg-type]
    band, view = await release._weigh(work, behaviour, freeze, payments, signals)
    if band is Band.HIGH:
        await release._release(work, details, freeze, payments)
    return result(work, band, view)


async def ask_without_a_case(
    llm: Any, text: str, *rows: Any, at: datetime = NOW
) -> tuple[str, str]:
    """What the model reads, and the reply that the customer gets. `rows` are the bank's
    documents and notices."""
    names = (CALLER, RECEIVER)
    city = MemoryCity({name: account(name, "PERSONAL", 9_000, 5) for name in names},
                      {name: [] for name in names})  # fmt: skip
    work = work_for(llm, city, *rows)
    understood = await read_message(llm, text, None, work.link)
    assert hasattr(understood, "intent"), understood
    message = Message(
        id=1, run_id=1, message_id="MSG-1", bank="NEON", text=text, city_time=at,
        customer={"id": "C-1", "name": OWNERS[CALLER], "accounts": [CALLER]},
        understanding=understood.model_dump(),
    )  # fmt: skip
    await answer_message(work.services, work.run, message, None)
    return understood.intent, city.replies[0]


async def together(*jobs: Any) -> list[Any]:
    """A few at a time, so the provider's rate limit is no part of the test."""
    gate = asyncio.Semaphore(6)

    async def one(job: Any) -> Any:
        async with gate:
            return await job

    return list(await asyncio.gather(*[one(job) for job in jobs]))
