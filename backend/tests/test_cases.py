"""Case work from message to closing, with a fake city and a fake model."""

from datetime import date, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import pytest
from sqlalchemy import func, select, update

from app.cases.advance import advance
from app.cases.intake import receive_message
from app.cases.services import Services
from app.city.errors import CityOutcomeUnknown
from app.city.schemas import (
    AccountTransfer,
    AccountTransfers,
    ActionStarted,
    FullAccount,
    Transfer,
)
from app.db import Sessions
from app.ingest.store import store_event
from app.models import Action, Case, Document, InboxEvent, Message, Run
from app.understand.reader import without_model
from app.worker.handlers import HANDLERS
from tests.test_store import CITY

START = datetime.fromisoformat("2027-01-01T23:00:00+06:00")
VICTIM, MULE = "BC-1", "DW-2"


class FakeLlm:
    """Reads the message as the test says. Judges and writers are down."""

    def __init__(self, **understanding: Any) -> None:
        base = without_model("TX-1", False).model_dump()
        self.understanding = {**base, "language": "ENGLISH", "whose_money": "OWN",
                              "story": "TRICKED", **understanding}  # fmt: skip

    async def ask(self, prompt: Any, link: Any) -> Any:
        from app.llm.types import LlmFailure

        if prompt.purpose == "understand_message":
            return prompt.answer.model_validate(self.understanding)
        return LlmFailure("UNAVAILABLE", "no model in tests")


class FakeCity:
    def __init__(self) -> None:
        self.freezes: dict[str, SimpleNamespace] = {}
        self.started: dict[str, Any] = {}  # Idempotency key to request
        self.closed: dict[str, Any] = {}
        self.opened = 0
        self.lose_answers = 0
        self.balance = 20_000

    async def open_case(self, run: str, message_ids: list[str]) -> str:
        self.opened += 1
        return f"K-{self.opened}"

    async def add_message(self, run: str, case: str, message: str) -> None: ...

    async def get_transfer(self, run: str, ref: str) -> Transfer:
        return Transfer(ref=ref, at=START, amount=20_000, memo="", from_account=VICTIM,
                        from_bank="BCB", to_account=MULE, to_bank="DOEL")  # fmt: skip

    async def get_account(self, run: str, name: str) -> FullAccount:
        frozen = [
            {"freeze_id": key, "account_id": name, "amount": f.amount, "kind": f.kind,
             "status": f.status}
            for key, f in self.freezes.items()
        ]  # fmt: skip
        return FullAccount.model_validate({
            "view": "FULL", "account_id": name, "bank": "DOEL" if name == MULE else "BCB",
            "type": "PERSONAL", "opened": "2026-06-01", "monthly": [], "customer_id": "C-9",
            "owner": "Somebody Else", "phone": "01XXX-000000", "balance": self.balance,
            "freezes": frozen if name == MULE else [],
        })  # fmt: skip

    async def get_account_transfers(self, run: str, name: str) -> AccountTransfers:
        way, other = ("IN", VICTIM) if name == MULE else ("OUT", MULE)
        move = AccountTransfer(ref="TX-1", at=START, dir=way, amount=20_000,
                               other_bank="BCB", other=other)  # fmt: skip
        return AccountTransfers(account_id=name, transfers=[move])

    async def get_freeze(self, run: str, freeze: str) -> SimpleNamespace:
        return self.freezes[freeze]

    async def get_run(self, run: str) -> Any:
        ids = [f"A-{n}" for n in range(1, len(self.started) + 1)]
        return SimpleNamespace(cases=[SimpleNamespace(case_id="K-1", action_ids=ids)])

    async def get_action(self, run: str, name: str) -> Any:
        request = list(self.started.values())[int(name[2:]) - 1]
        return SimpleNamespace(type=request.type, ready_at=START)

    async def start_action(self, run: str, case: str, request: Any, key: str) -> ActionStarted:
        assert key not in self.started, "an action was sent twice"
        self.started[key] = request
        if self.lose_answers:
            self.lose_answers -= 1
            raise CityOutcomeUnknown(0, "TIMEOUT", "")
        return ActionStarted(action_id=f"A-{len(self.started)}", ready_at=START)

    async def close_case(self, run: str, case: str, closing: Any) -> None:
        self.closed[case] = closing

    def requests(self, kind: str) -> list[Any]:
        return [request for request in self.started.values() if request.type == kind]


class FakeClock:
    def __init__(self) -> None:
        self.at = START + timedelta(minutes=5)

    async def now(self, run: Run) -> datetime:
        return self.at


class World:
    """One run with a bank that wants a trace for a freeze."""

    def __init__(self, sessions: Sessions, **understanding: Any) -> None:
        self.sessions = sessions
        self.city, self.clock = FakeCity(), FakeClock()
        self.services = Services(
            sessions,
            self.city,
            FakeLlm(**understanding),
            self.clock,  # type: ignore[arg-type]
        )
        self.events = 0

    async def prepare(self) -> None:
        await self.send("RUN_STARTED", starts_at=START.isoformat(), seconds_per_minute=9,
                        ends_at=(START + timedelta(minutes=60)).isoformat())  # fmt: skip
        await self.add_rules("DOC-1", ["TRACE"])

    async def add_rules(self, name: str, evidence: list[str]) -> None:
        rule = {"section": "1", "topic": "FREEZE", "evidence": evidence, "conditions": "",
                "passage": "", **dict.fromkeys(
                    ("amount_above", "amount_up_to", "max_per_request", "may_split",
                     "approval_above", "minutes", "renewable", "channel", "channel_from",
                     "channel_until", "basis", "valid_until"))}  # fmt: skip
        extraction = {"kind": "MANUAL", "summary": "", "rules": [rule], "usual_activity": [],
                      "replaced_sections": []}  # fmt: skip
        day = date(2026, 1, 1)
        async with self.sessions.begin() as session:
            session.add(Document(document_id=name, issuer="DOEL", title=name, issued=day,
                                 effective=day, text="", content_hash=name,
                                 extraction=extraction))  # fmt: skip

    async def send(self, kind: str, **fields: Any) -> InboxEvent:
        self.events += 1
        payload = {"run_id": "R-1", "n": self.events, "kind": kind,
                   "at": self.clock.at.isoformat(), **fields}  # fmt: skip
        async with self.sessions.begin() as session:
            await store_event(session, CITY, payload)
        async with self.sessions() as session:
            event = await session.scalar(select(InboxEvent).where(InboxEvent.n == self.events))
        assert event
        await self.handle(event)
        return event

    async def handle(self, event: InboxEvent) -> None:
        async with self.sessions() as session:
            run = await session.get_one(Run, event.run_id)
        await HANDLERS[event.kind](self.services, run, event)

    async def report(self, name: str = "MSG-1", **fields: Any) -> InboxEvent:
        customer = {"id": "C-1", "name": "The Victim", "accounts": [VICTIM]}
        return await self.send("MESSAGE", **{
            "id": name, "bank": "BCB", "customer": customer, "text": "help",
            "transfer_ref": "TX-1", "attachments": [], **fields,
        })  # fmt: skip

    async def finish(self, action_type: str, **result: Any) -> InboxEvent:
        async with self.sessions() as session:
            action = await session.scalar(
                select(Action).where(Action.type == action_type).order_by(Action.id.desc()).limit(1)
            )
        assert action
        return await self.send("ACTION_RESULT", action_id=action.city_action_id, result=result)

    async def freeze_accepted(self) -> InboxEvent:
        self.city.freezes["FZ-1"] = SimpleNamespace(
            kind="PERMANENT", status="ACTIVE", amount=20_000, basis="DOC-1"
        )
        return await self.finish(
            "REQUEST_FREEZE", status="ACCEPTED", freeze_id="FZ-1", kind="PERMANENT"
        )

    async def tell_story(self) -> InboxEvent:
        return await self.finish(
            "ASK_CALLER", status="AVAILABLE", evidence_id="ST-1", text="I was tricked"
        )


@pytest.fixture
async def world(sessions: Sessions) -> World:
    made = World(sessions)
    await made.prepare()
    return made


async def count(sessions: Sessions, table: type) -> int:
    async with sessions() as session:
        return await session.scalar(select(func.count()).select_from(table)) or 0


async def test_freezes_at_once_and_closes_when_all_is_safe(world: World) -> None:
    await world.report()
    [request] = world.city.requests("REQUEST_FREEZE")
    assert (request.account_id, request.amount, request.evidence) == (MULE, 20_000, ["TX-1"])
    await world.freeze_accepted()
    assert not world.city.closed  # The caller's story is still open
    await world.tell_story()
    closing = world.city.closed["K-1"]
    assert closing.outcome == "RECOVERED" and {"TX-1", "ST-1"} <= set(closing.evidence)
    assert "DW-2" not in closing.message_to_caller


async def test_repeated_events_and_timer_ticks_change_nothing(world: World) -> None:
    message = await world.report()
    before = dict(world.city.started)
    await world.handle(message)
    async with world.sessions() as session:
        case_id = await session.scalar(select(Case.id))
    assert case_id
    await advance(world.services, case_id)
    assert world.city.started == before and world.city.opened == 1
    answer = await world.tell_story()
    await world.handle(answer)
    assert len(world.city.requests("REQUEST_FREEZE")) == 1


async def test_a_lost_answer_is_looked_up_and_never_sent_again(world: World) -> None:
    world.city.lose_answers = 1
    await world.report()
    async with world.sessions() as session:
        states = set(await session.scalars(select(Action.status)))
        ids = list(await session.scalars(select(Action.city_action_id)))
    assert states == {"RUNNING"} and len(ids) == len(set(ids)) == len(world.city.started)


async def test_freeze_that_timed_out_is_checked_with_the_bank(world: World) -> None:
    """The bank got the request, but the city shows no action for it."""
    send = world.city.start_action

    async def times_out(run: str, case: str, request: Any, key: str) -> ActionStarted:
        if request.type == "REQUEST_FREEZE":
            raise CityOutcomeUnknown(504, "BANK_TIMEOUT", "")
        return await send(run, case, request, key)

    world.city.start_action = times_out  # type: ignore[method-assign]
    await world.report()
    world.city.start_action = send  # type: ignore[method-assign]
    world.city.freezes["FZ-1"] = SimpleNamespace(
        kind="PERMANENT", status="ACTIVE", amount=20_000, basis="DOC-1"
    )
    listed = {"account_id": MULE, "amount": 20_000, "basis": "DOC-1", "status": "ACCEPTED",
              "freeze_id": "FZ-1", "kind": "PERMANENT"}  # fmt: skip
    await world.finish("LIST_REQUESTS", requests=[listed])
    assert not world.city.requests("REQUEST_FREEZE")  # Never sent a second time
    await world.tell_story()
    assert world.city.closed["K-1"].outcome == "RECOVERED"


async def test_freeze_that_never_reached_the_bank_is_sent_again(world: World) -> None:
    send = world.city.start_action

    async def times_out(run: str, case: str, request: Any, key: str) -> ActionStarted:
        if request.type == "REQUEST_FREEZE":
            raise CityOutcomeUnknown(504, "BANK_TIMEOUT", "")
        return await send(run, case, request, key)

    world.city.start_action = times_out  # type: ignore[method-assign]
    await world.report()
    world.city.start_action = send  # type: ignore[method-assign]
    await world.finish("LIST_REQUESTS", requests=[])
    assert len(world.city.requests("REQUEST_FREEZE")) == 1


async def test_an_action_saved_before_a_crash_is_finished(world: World) -> None:
    """The process died after saving the action and before sending it."""
    await world.report()
    async with world.sessions.begin() as session:
        await session.execute(
            update(Action)
            .where(Action.type == "REQUEST_FREEZE")
            .values(status="PLANNED", city_action_id=None)
        )
        case_id = await session.scalar(select(Case.id))
    assert case_id
    await advance(world.services, case_id)
    async with world.sessions() as session:
        action = await session.scalar(select(Action).where(Action.type == "REQUEST_FREEZE"))
    assert action and action.status == "RUNNING" and action.city_action_id


async def test_only_money_that_is_still_there_is_frozen(world: World) -> None:
    world.city.balance = 3_000
    await world.report()
    [request] = world.city.requests("REQUEST_FREEZE")
    assert request.amount == 3_000


async def test_near_the_end_a_result_that_is_due_is_awaited(world: World) -> None:
    await world.report()
    world.clock.at = START + timedelta(minutes=57, seconds=30)  # 2.5 city minutes left
    async with world.sessions.begin() as session:
        await session.execute(
            update(Action)
            .where(Action.type == "REQUEST_FREEZE")
            .values(ready_at=START + timedelta(minutes=58))
        )
        case_id = await session.scalar(select(Case.id))
    assert case_id
    await advance(world.services, case_id)
    assert not world.city.closed
    world.clock.at = START + timedelta(minutes=59)
    await advance(world.services, case_id)
    assert world.city.closed["K-1"].outcome == "LOST"


async def test_second_report_joins_or_closes_as_duplicate(world: World) -> None:
    await world.report()
    await world.report("MSG-2")
    assert world.city.opened == 1
    await world.freeze_accepted()
    await world.tell_story()
    await world.report("MSG-3")
    assert world.city.closed["K-2"].outcome == "DUPLICATE"
    assert await count(world.sessions, Message) == 3


async def test_trade_dispute_is_rejected_without_a_freeze(sessions: Sessions) -> None:
    world = World(sessions, intent="TRADE_DISPUTE", story="TRADE_DISPUTE")
    await world.prepare()
    await world.report()
    await world.finish("ASK_CALLER", status="NONE")
    assert not world.city.requests("REQUEST_FREEZE")
    assert world.city.closed["K-1"].outcome == "REJECTED"


async def test_rule_change_after_closing_confirms_with_the_new_proof(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    await world.report()
    await world.freeze_accepted()
    await world.tell_story()
    assert world.city.closed
    world.city.freezes["FZ-1"].status = "UNDER_REVIEW"

    async def save(sessions: Sessions, llm: Any, document: Any, pdf: Any, **_: Any) -> None:
        async with sessions.begin() as session:
            await session.execute(
                update(Document).where(Document.document_id == "DOC-1").values(issuer="NOBODY")
            )
        await world.add_rules("DOC-9", ["TRACE", "CALLER_STATEMENT"])

    monkeypatch.setattr("app.worker.handlers.save_document", save)
    document = {"id": "DOC-9", "issuer": "DOEL", "title": "", "issued": "2027-01-01",
                "effective": "2027-01-01", "body": "..."}  # fmt: skip
    await world.send("RULE_CHANGE", bank="DOEL", withdrawn="DOC-1", document=document,
                     freezes_under_review=["FZ-1"])  # fmt: skip
    [confirm] = world.city.requests("CONFIRM_FREEZE")
    assert (confirm.basis, confirm.evidence) == ("DOC-9", ["TX-1", "ST-1"])


async def test_account_of_somebody_else_is_never_described(sessions: Sessions) -> None:
    world = World(sessions, intent="ACCOUNT_INFO_REQUEST", whose_money="SOMEONE_ELSE")
    await world.prepare()
    replies: list[str] = []

    async def reply(run: str, message: str, text: str) -> None:
        replies.append(text)

    world.city.reply = reply  # type: ignore[attr-defined]
    event = await world.report(transfer_ref=None)
    async with sessions() as session:
        run = await session.get_one(Run, event.run_id)
    await receive_message(world.services, run, event)
    assert len(replies) == 1 and "owner" in replies[0] and world.city.opened == 0
