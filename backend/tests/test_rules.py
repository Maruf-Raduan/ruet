"""Made-up documents. Real bank ids are used only because City Notice 1 names the banks."""

from datetime import date
from typing import Any

import pytest

from app.city import schemas as city
from app.db import Sessions
from app.llm.types import Link, Prompt
from app.models import Document, Run
from app.rules.extract import find_problems
from app.rules.library import load_rule_book, save_document
from app.rules.schemas import Evidence, Extraction, ReplacedSection, Rule, Topic, UsualActivity
from app.rules.select import RuleBook, RuleDocument

TODAY = date(2030, 6, 1)


def rule(topic: Topic = Topic.FREEZE, **values: Any) -> Rule:
    empty = dict.fromkeys(Rule.model_fields)
    defaults = {"section": "1", "evidence": [Evidence.TRACE], "conditions": "", "passage": ""}
    return Rule(**{**empty, **defaults, "topic": topic, **values})


def document(
    document_id: str, *rules: Rule, kind: str = "MANUAL", issuer: str = "BCB",
    effective: date = date(2030, 1, 1), replaces: str | None = None, **extraction: Any,
) -> RuleDocument:  # fmt: skip
    found = Extraction(
        kind=kind, summary="", rules=list(rules),
        usual_activity=extraction.get("activity", []),
        replaced_sections=extraction.get("parts", []),
    )  # fmt: skip
    return RuleDocument(document_id, issuer, document_id, effective, replaces, found)


def winner(*documents: RuleDocument, bank: str = "BCB", topic: Topic = Topic.FREEZE) -> str | None:
    found = RuleBook(list(documents), TODAY).rule_for(bank, topic, 1_000)
    return found.document_id if found else None


def test_an_unknown_issuer_has_no_force() -> None:
    fake = document("X-1", rule(), issuer="Bank Safety Board", kind="CIRCULAR")
    assert winner(fake) is None
    assert winner(fake, document("M-1", rule())) == "M-1"


def test_an_unknown_issuer_can_not_replace_a_real_rule() -> None:
    fake = document("X-1", rule(), issuer="Bank Safety Board", replaces="M-1")
    assert winner(fake, document("M-1", rule())) == "M-1"


def test_a_rule_covers_only_its_own_bank() -> None:
    assert winner(document("M-1", rule(), issuer="OHB")) is None


def test_later_date_and_circular_win_and_the_future_does_not_count() -> None:
    old = document("M-1", rule(), effective=date(2029, 1, 1))
    new = document("M-2", rule(), effective=date(2030, 5, 1))
    circular = document("C-1", rule(), kind="CIRCULAR", effective=date(2029, 6, 1))
    future = document("C-2", rule(), kind="CIRCULAR", effective=date(2030, 6, 2))
    assert winner(old, new) == "M-2"
    assert winner(old, new, circular, future) == "C-1"


def test_a_circular_replaces_only_the_sections_it_names() -> None:
    manual = document("M-1", rule(section="1.2"), rule(Topic.RELEASE, section="2"))
    circular = document(
        "C-1", kind="CIRCULAR", parts=[ReplacedSection(document_id="M-1", section="1")]
    )
    assert winner(manual, circular) is None
    assert winner(manual, circular, topic=Topic.RELEASE) == "M-1"


def test_a_replaced_document_is_out_even_for_other_topics() -> None:
    old = document("M-1", rule(), rule(Topic.RELEASE))
    new = document("M-2", rule(), replaces="M-1")
    assert winner(old, new, topic=Topic.RELEASE) is None


def test_a_temporary_freeze_rule_leaves_the_normal_rule_in_force() -> None:
    manual = document("M-1", rule())
    circular = document("C-1", rule(Topic.TEMPORARY_FREEZE, minutes=10), kind="CIRCULAR")
    assert winner(manual, circular) == "M-1"


def test_the_amount_picks_the_rule() -> None:
    small = rule(amount_up_to=500)
    large = rule(amount_above=500, evidence=[Evidence.TRACE, Evidence.POLICE_REPORT])
    book = RuleBook([document("M-1", large, small)], TODAY)
    assert book.rule_for("BCB", Topic.FREEZE, 500).rule == small  # type: ignore[union-attr]
    assert book.rule_for("BCB", Topic.FREEZE, 501).rule == large  # type: ignore[union-attr]


def test_usual_activity_comes_from_the_winning_document() -> None:
    def row(
        monthly: int, largest: int | None = None, until: date | None = None
    ) -> list[UsualActivity]:
        return [
            UsualActivity(
                account_type="STUDENT",
                monthly_in=monthly,
                largest_payment=largest,
                valid_until=until,
                conditions="",
            )  # fmt: skip
        ]

    book = RuleBook(
        [
            document("M-1", activity=row(1, largest=9)),
            document("C-1", kind="CIRCULAR", activity=row(2)),
            document("C-2", kind="CIRCULAR", activity=row(3, until=date(2030, 5, 31)),
                     effective=date(2030, 2, 1)),
        ],
        TODAY,
    )  # fmt: skip
    found = book.usual_activity("BCB", "student")
    # The circular changed one figure, and the newest circular has expired.
    assert found and (found.monthly_in, found.largest_payment) == (2, 9)


@pytest.mark.parametrize(
    ("passage", "basis", "good"),
    [("A trace is needed.", "M-1", True), ("Nothing is needed.", "M-1", False),
     ("A trace is needed.", "M-9", False)],
)  # fmt: skip
def test_invented_passages_and_ids_are_noticed(passage: str, basis: str, good: bool) -> None:
    row = Document(document_id="M-1", text="**A trace**\nis needed. Cite M-1.")
    found = Extraction(
        kind="MANUAL", summary="", usual_activity=[], replaced_sections=[],
        rules=[rule(passage=passage, basis=basis)],
    )  # fmt: skip
    assert (find_problems(row, found) == []) is good


class FakeLlm:
    calls = 0

    async def ask(self, prompt: Prompt, link: Link) -> Extraction:
        self.calls += 1
        return Extraction(
            kind="MANUAL", summary="", rules=[rule()], usual_activity=[], replaced_sections=[]
        )


def city_document(document_id: str, body: str = "text") -> city.Document:
    return city.Document(
        id=document_id, issuer="BCB", title="", issued="2030-01-01", effective="2030-01-01",
        body=body,
    )  # fmt: skip


async def test_a_rule_change_counts_only_in_its_run(sessions: Sessions) -> None:
    async with sessions.begin() as session:
        runs = [Run(city_url="c", city_run_id=name) for name in ("R-1", "R-2")]
        session.add_all(runs)
    llm: Any = FakeLlm()
    await save_document(sessions, llm, city_document("M-1"), None)
    await save_document(
        sessions, llm, city_document("M-2"), None, run_id=runs[0].id, withdraws="M-1"
    )
    found = []
    for run_id in (runs[0].id, runs[1].id, None):
        book = await load_rule_book(sessions, run_id, TODAY)
        found.append([r.document_id for r in book.rules("BCB", Topic.FREEZE)])
    assert found == [["M-2"], ["M-1"], ["M-1"]]


async def test_an_unchanged_document_is_read_once(sessions: Sessions) -> None:
    llm: Any = FakeLlm()
    for body in ("one", "one", "two"):
        await save_document(sessions, llm, city_document("M-1", body), None)
    assert llm.calls == 2
