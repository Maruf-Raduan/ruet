"""Requests to lift a freeze, and matching of reports, with the fakes of test_cases."""

from datetime import timedelta
from types import SimpleNamespace
from typing import Any

from sqlalchemy import select

from app.cases.matching import find_same_theft
from app.city.schemas import AccountTransfer, AccountTransfers
from app.db import Sessions
from app.models import Case, Message
from tests.test_cases import START, VICTIM, World

SENDER = "NB-7"


async def ask_for_release(sessions: Sessions, months_paid: int) -> World:
    """The customer's account has a frozen payment from a sender who paid before or not."""
    world = World(sessions, intent="RELEASE_REQUEST", story="NOT_TOLD", amounts=[8_000])
    await world.prepare()
    async with sessions.begin() as session:
        from app.models import Document

        document = await session.scalar(select(Document))
        assert document and document.extraction
        rules = [{**document.extraction["rules"][0], "topic": "RELEASE",
                  "evidence": ["ACCOUNT_CHECK", "TRACE"]}]  # fmt: skip
        document.issuer = "BCB"
        document.extraction = {**document.extraction, "rules": rules}

    async def transfers(run: str, name: str) -> AccountTransfers:
        way, other = ("IN", SENDER) if name == VICTIM else ("OUT", VICTIM)
        days = [1, *[30 * n for n in range(1, months_paid + 1)]]
        rows = [
            AccountTransfer(ref=f"TX-{day}", at=START - timedelta(days=day), dir=way,
                            amount=8_000, other_bank="NEON", other=other)
            for day in days
        ]  # fmt: skip
        return AccountTransfers(account_id=name, transfers=rows)

    get_account = world.city.get_account

    async def account(run: str, name: str) -> Any:
        found = await get_account(run, name)
        frozen = [{"freeze_id": "FZ-5", "account_id": name, "amount": 8_000,
                   "kind": "PERMANENT", "status": "ACTIVE"}]  # fmt: skip
        return type(found).model_validate(
            {**found.model_dump(by_alias=True), "freezes": frozen if name == VICTIM else []}
        )

    world.city.get_account_transfers = transfers  # type: ignore[method-assign]
    world.city.get_account = account  # type: ignore[method-assign]
    await world.report(transfer_ref=None)
    await world.finish("ASK_CALLER", status="AVAILABLE", evidence_id="ST-1", text="tuition")
    return world


async def test_regular_sender_releases_with_the_proof_of_the_rule(sessions: Sessions) -> None:
    world = await ask_for_release(sessions, months_paid=5)
    [request] = world.city.requests("RELEASE_FREEZE")
    assert (request.freeze_id, request.evidence) == ("FZ-5", [VICTIM, "TX-1"])
    await world.finish("RELEASE_FREEZE", status="ACCEPTED")
    assert world.city.closed["K-1"].outcome == "RELEASED"


async def test_money_from_a_stranger_stays_frozen(sessions: Sessions) -> None:
    world = await ask_for_release(sessions, months_paid=0)
    assert not world.city.requests("RELEASE_FREEZE")
    assert world.city.closed["K-1"].outcome == "RELEASE_REFUSED"


async def test_a_misread_report_is_still_handled_as_a_theft(sessions: Sessions) -> None:
    world = World(sessions, intent="RELEASE_REQUEST")
    await world.prepare()
    await world.report()
    assert len(world.city.requests("REQUEST_FREEZE")) == 1


async def test_release_without_any_freeze_is_checked_as_a_report(sessions: Sessions) -> None:
    world = World(sessions, intent="RELEASE_REQUEST", amounts=[20_000])
    await world.prepare()
    await world.report(transfer_ref=None)
    await world.finish("ASK_CALLER", status="AVAILABLE", evidence_id="ST-1", text="TX-1")
    async with sessions() as session:
        case = await session.scalar(select(Case))
    assert case and case.kind == "THEFT"


def message(name: str, accounts: list[str], ref: str | None = None, **told: Any) -> Message:
    understanding = {"transfer_ids": [], "amounts": [], "accounts": [], "victim_name": None,
                     "whose_money": "OWN", **told}  # fmt: skip
    return Message(run_id=1, message_id=name, transfer_ref=ref, understanding=understanding,
                   customer={"id": name, "name": name, "accounts": accounts})  # fmt: skip


async def match(new: Message, earlier: Message) -> bool:
    new.id, earlier.id = 2, 1
    case = Case(id=1, reported_refs=[], trail=None)

    class Session:
        async def execute(self, _: Any) -> Any:
            return SimpleNamespace(all=lambda: [(case, earlier)])

    return await find_same_theft(Session(), new) is case  # type: ignore[arg-type]


async def test_which_reports_are_the_same_theft() -> None:
    first = message("Rahima Khatun", ["BC-1"], "TX-1", amounts=[85_000])
    relative = {"whose_money": "SOMEONE_ELSE", "victim_name": "rahima khatun"}
    assert await match(message("Tanvir", ["DW-3"], amounts=[85_000], **relative), first)
    assert await match(message("Tanvir", ["DW-3"], "TX-1"), first)
    assert await match(message("Rahima Khatun", ["BC-1"]), first)
    assert not await match(message("Tanvir", ["DW-3"], amounts=[9_000], **relative), first)
    assert not await match(message("Rahima Khatun", ["BC-1"], "TX-2"), first)
    assert not await match(message("Somebody", ["BC-9"], amounts=[85_000]), first)
