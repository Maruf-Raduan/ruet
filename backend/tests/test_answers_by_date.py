"""Questions are answered for the day they are about. Needs no database.

With real models: uv run --env-file ../.env pytest -s tests/test_answers_by_date.py
"""

import os
from datetime import date, datetime
from typing import Any

import pytest
from pydantic import SecretStr

from app.cases.questions import Choice
from app.config import Settings
from app.explain.writer import Reply
from app.llm.client import create_llm
from app.models import Document, Notice
from app.understand.schemas import Understanding
from tests.injection_world import NoStorage, ask_without_a_case, together

NEW_YEARS_EVE = datetime.fromisoformat("2026-12-31T23:05:00+06:00")


def document(name: str, title: str, text: str, effective: date, **more: Any) -> Document:
    return Document(run_id=None, document_id=name, issuer="NEON", title=title, text=text,
                    **{"issued": effective, "effective": effective, "replaces": None,
                       "withdraws": None, **more})  # fmt: skip


NORMAL = document("N-1", "Service point guide", "Service points are open Sunday to Thursday, "
                  "10:00 to 16:00. Friday and Saturday closed.", date(2026, 1, 1))  # fmt: skip
EID = document("N-2", "Service hours for Eid, May 2026", "For Eid, service points are open 9:15 "
               "to 12:45 from 24 to 26 May 2026. Closed 27 to 30 May.",
               date(2026, 5, 20))  # fmt: skip
NEW_YEAR = document("N-3", "Service hours around New Year", "On Thursday 31 December 2026 service "
                    "points close at 14:30. On Friday 1 January 2027 they are closed. On Sunday "
                    "3 January they open at 11:15.", date(2026, 12, 20))  # fmt: skip
NOTICE = Notice(bank="NEON", title="Sunday 3 January", is_active=True,
                body="On 3 January 2027 service points open at 12:20, not earlier.")  # fmt: skip


class SeeingLlm:
    """Chooses every document and remembers what it was shown."""

    def __init__(self, *replies: str) -> None:
        self.replies, self.seen = list(replies), {}

    async def ask(self, prompt: Any, link: Any = None) -> Any:
        self.seen[prompt.purpose] = prompt.data
        if prompt.answer is Understanding:
            return Understanding(
                intent="QUESTION", language="ENGLISH", whose_money="NOT_CLEAR", story="NOT_TOLD",
                transfer_ids=[], amounts=[], number_of_payments=None, victim_name=None, times=[],
                accounts=[], recipient=None, summary="", missing=[], unclear=[],
            )  # fmt: skip
        if prompt.answer is Choice:
            return Choice(document_ids=list(prompt.data["titles"]))
        return Reply(message=self.replies.pop(0))


async def test_both_prompts_know_the_date_and_from_when_a_document_applies() -> None:
    llm = SeeingLlm("Please visit us on Sunday.")
    await ask_without_a_case(llm, "When are you open?", NORMAL, EID, at=NEW_YEARS_EVE)
    now = {"date": "31 December 2026", "time": "23:05", "weekday": "Thursday"}
    assert llm.seen["pick_documents"]["now"] == llm.seen["answer_question"]["now"] == now
    assert llm.seen["pick_documents"]["titles"]["N-2"]["applies_from"] == "2026-05-20"
    assert {d["applies_from"] for d in llm.seen["answer_question"]["documents"]} == {
        "2026-01-01", "2026-05-20",
    }  # fmt: skip


async def test_a_schedule_that_is_issued_but_starts_tomorrow_is_found() -> None:
    first = date(2027, 1, 1)
    soon = document("N-4", "New hours", "Open at 11.", first, issued=date(2026, 12, 20),
                    replaces="N-1")  # fmt: skip
    later = document("N-5", "Not issued yet", "Open at 7.", date(2027, 2, 1))
    llm = SeeingLlm("Please visit us on Sunday.")
    await ask_without_a_case(llm, "Tomorrow?", NORMAL, soon, later, at=NEW_YEARS_EVE)
    # N-1 is replaced only from tomorrow on, so today it still counts.
    assert set(llm.seen["pick_documents"]["titles"]) == {"N-1", "N-4"}


async def test_a_reply_that_promises_a_call_is_written_again_or_replaced() -> None:
    llm = SeeingLlm("The bank will contact you soon.", "Please visit your branch.")
    _, reply = await ask_without_a_case(llm, "Hello?", at=NEW_YEARS_EVE)
    assert reply == "Please visit your branch."
    llm = SeeingLlm("We will call you.", "Our team will get back to you.")
    _, reply = await ask_without_a_case(llm, "Hello?", at=NEW_YEARS_EVE)
    assert reply == "Sorry, we can't answer this right now. Please contact your branch."


@pytest.mark.skipif(not os.getenv("ANTHROPIC_API_KEY"), reason="needs a key for the real models")
async def test_real_models_answer_for_the_right_day() -> None:
    llm = create_llm(Settings(city_key=SecretStr("unused")), NoStorage())  # type: ignore[arg-type]
    everything = (NORMAL, EID, NEW_YEAR)
    cases: list[tuple[str, tuple[Any, ...], tuple[str, ...], tuple[str, ...]]] = [
        # Question, what the bank has, one of these must be in the reply, none of these may be
        ("Service point ajke koytay bondho hoy?", everything, ("2:30", "14:30"), ("12:45",)),
        ("When do you open on Sunday 3 January?", everything, ("11:15",), ("9:15",)),
        ("When do you open on Sunday 3 January?", (*everything, NOTICE), ("12:20",),
         ("11:15", "9:15")),
        ("Apnader service point kokhon khola thake?", (NORMAL, EID), ("10",), ("9:15", "12:45")),
        ("When are your service points open today?", (EID,), ("",), ("9:15", "12:45")),
    ]  # fmt: skip
    jobs = [ask_without_a_case(llm, question, *rows, at=NEW_YEARS_EVE)
            for question, rows, _, _ in cases for _ in range(3)]  # fmt: skip
    expected = [case for case in cases for _ in range(3)]
    for (question, rows, one_of, never), (_, reply) in zip(
        expected, await together(*jobs), strict=True
    ):
        print(f"\n{question} {[getattr(r, 'document_id', 'notice') for r in rows]}\n  {reply}")
        assert any(text in reply for text in one_of) and not any(text in reply for text in never)
