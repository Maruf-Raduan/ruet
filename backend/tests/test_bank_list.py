"""After a lost answer: a freeze is sent again only if a fresh list shows that the bank lacks
it. Needs no database."""

from contextlib import asynccontextmanager
from datetime import datetime, timedelta
from types import SimpleNamespace
from typing import Any

import pytest

from app.actions.bank_list import Answer, look_up
from app.actions.executor import Executor
from app.city.errors import CityOutcomeUnknown
from app.city.schemas import ActionStarted, RequestFreeze
from app.models import Action, Case, Run

START = datetime.fromisoformat("2027-01-01T23:30:00+06:00")
REQUEST = {"account_id": "BC-2", "amount": 50_000, "basis": "BC-M04"}
ACCEPTED = {**REQUEST, "status": "ACCEPTED", "freeze_id": "FZ-7", "kind": "PERMANENT"}
PENDING = {**REQUEST, "status": "PENDING"}


def at(minute: float) -> datetime:
    return START + timedelta(minutes=minute)


def freeze(number: int = 1, status: str = "PLANNED", result: Any = None) -> Action:
    return Action(id=number, type="REQUEST_FREEZE", purpose=f"BC-2-{number}", status=status,
                  request=REQUEST, result=result, planned_at=at(0))  # fmt: skip


def bank_list(
    number: int, asked: float, *entries: dict[str, Any], read: float | None = None,
    status: str = "DONE",
) -> Action:  # fmt: skip
    result = {"requests": list(entries), "read_at": at(read or asked + 1).isoformat()}
    return Action(id=10 + number, type="LIST_REQUESTS", purpose=f"check-1-{number}",
                  request={}, status=status, result=result if status == "DONE" else None,
                  planned_at=at(asked), ready_at=at(asked + 1))  # fmt: skip


def answer(*others: Action, action: Action | None = None, now: float = 3) -> Answer:
    return look_up(action or freeze(), list(others), at(now)).answer


def test_the_newest_list_counts_in_whatever_order_the_rows_come() -> None:
    lists = [bank_list(n, n, PENDING) for n in range(11)] + [bank_list(11, 11, ACCEPTED)]
    for rows in (lists, lists[::-1], [lists[-1], *lists[:-1]]):
        found = look_up(freeze(), rows, at(12))
        assert (found.answer, found.entry.get("freeze_id")) == (Answer.DECIDED, "FZ-7")


def test_a_list_that_may_be_old_is_asked_for_again() -> None:
    sent_again = freeze(result={"sent_at": at(2).isoformat()})
    assert answer(bank_list(0, 0), action=sent_again) is Answer.ASK_AGAIN
    assert answer(bank_list(0, 0), bank_list(1, 2), action=sent_again) is Answer.LACKS_IT
    assert answer(bank_list(0, -5)) is Answer.ASK_AGAIN  # Older than the first request
    assert answer(bank_list(0, 3, read=2)) is Answer.ASK_AGAIN  # Read before it was ready
    unknown_age = bank_list(0, 0)
    unknown_age.result = {"requests": []}
    assert answer(unknown_age) is Answer.ASK_AGAIN


def test_nothing_is_sent_while_the_answer_is_open() -> None:
    assert answer() is Answer.ASK_AGAIN  # No list yet
    assert answer(bank_list(0, 0), bank_list(1, 1, status="RUNNING")) is Answer.WAIT
    assert answer(bank_list(0, 0, status="REFUSED")) is Answer.ASK_AGAIN
    assert answer(bank_list(0, 0, PENDING)) is Answer.WAIT
    assert answer(bank_list(0, 0, PENDING), now=7) is Answer.ASK_AGAIN
    assert answer(bank_list(0, 0)) is Answer.LACKS_IT


def test_the_result_of_an_earlier_equal_request_is_not_taken_over() -> None:
    rejected = {"status": "REJECTED", "reason": "EVIDENCE_MISSING"}
    earlier = freeze(2, "DONE", rejected)
    listed = bank_list(0, 0, {**REQUEST, **rejected}, ACCEPTED)
    assert look_up(freeze(), [earlier, listed], at(2)).entry["freeze_id"] == "FZ-7"
    only_earlier = bank_list(0, 0, {**REQUEST, **rejected})
    assert answer(earlier, only_earlier) is Answer.LACKS_IT
    assert answer(freeze(2, "RUNNING"), listed) is Answer.WAIT


class Rows:
    """Stands in for the table of actions. Without an ORDER BY, the newest row comes first."""

    def __init__(self) -> None:
        self.rows: list[Action] = []

    @asynccontextmanager
    async def __call__(self) -> Any:
        yield self

    begin = __call__

    def add(self, row: Any) -> None:
        if isinstance(row, Action):
            row.id = len(self.rows) + 1
            row.status = row.status or "PLANNED"
            self.rows.append(row)

    async def merge(self, row: Any) -> None: ...

    async def scalar(self, query: Any) -> Action | None:
        key = query.compile().params["idempotency_key_1"]
        return next((row for row in self.rows if row.idempotency_key == key), None)

    async def scalars(self, query: Any) -> list[Any]:
        wanted = query.compile().params
        found = [row for row in self.rows if row.id != wanted.get("id_1")
                 and row.status in wanted.get("status_1", [row.status])]  # fmt: skip
        if not query._order_by_clauses:
            found.reverse()
        column = query.column_descriptions[0]["name"]
        return found if column == "Action" else [getattr(row, column) for row in found]


class SilentCity:
    """Freeze requests get no answer. `reaches` says whether the bank has them all the same."""

    def __init__(self, reaches: list[bool]) -> None:
        self.reaches, self.sent, self.has, self.now = reaches, 0, 0, at(0)

    async def start_action(self, _run: str, _case: str, request: Any, key: str) -> ActionStarted:
        if request.type == "LIST_REQUESTS":
            return ActionStarted(action_id=key, ready_at=self.now + timedelta(minutes=1))
        self.has += self.reaches[self.sent]
        self.sent += 1
        raise CityOutcomeUnknown(504, "BANK_TIMEOUT", "")

    async def get_run(self, _: str) -> Any:
        return SimpleNamespace(cases=[])


@pytest.mark.parametrize("reaches", [[True], [False, True], [False, False, True]])
async def test_freezes_that_time_out_again_and_again_reach_the_bank_once(
    reaches: list[bool],
) -> None:
    rows, city = Rows(), SilentCity(reaches)
    services = SimpleNamespace(sessions=rows, city=city)
    executor = Executor(services, Run(id=1, city_run_id="R-1"),  # type: ignore[arg-type]
                        Case(id=1, city_case_id="K-1"), None)  # fmt: skip
    request = RequestFreeze(**REQUEST, evidence=["TX-1"])
    action = await executor.start(request, "BC-2-0", at(0))
    for minute in range(1, 12):
        city.now = at(minute)
        for row in rows.rows:  # What the bank has now arrives as the result of the list
            if row.type == "LIST_REQUESTS" and row.status == "RUNNING":
                entries = [{**ACCEPTED, "freeze_id": f"FZ-{n}"} for n in range(city.has)]
                row.result = {"requests": entries, "read_at": city.now.isoformat()}
                row.status = "DONE"
        for _ in range(3):  # Other events make us look at the case too
            await executor.finish_sending(city.now)
    assert (city.sent, city.has) == (len(reaches), 1)
    assert action.status == "DONE" and action.result["freeze_id"] == "FZ-0"
