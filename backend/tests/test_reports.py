"""The report for the bank and the portal's words for a case. Needs no database."""

import os
from datetime import timedelta
from types import SimpleNamespace
from typing import Any

import pytest
from pydantic import SecretStr

from app.cases.closing import NEXT_STEPS, OUTCOME_IN_WORDS, CaseResult, _for_bank, close_case
from app.cases.theft import _result
from app.config import Settings
from app.explain.freeze_claims import FreezeState
from app.explain.privacy import problems_in
from app.explain.report import NO_MODEL, plain_report, report_problems
from app.explain.templates import CALLER
from app.explain.writer import CaseFacts, Texts, check_caller_text, write_texts
from app.llm.client import create_llm
from app.llm.types import Link
from app.models import Action, ActionStatus, Case, Message, Run
from app.portal.access import Viewer
from app.portal.case_file import CaseFile
from app.portal.cases import _row
from app.portal.models import Role
from tests.injection_world import CALLER as OWN_ACCOUNT
from tests.injection_world import NOW, NoStorage, judged_theft, together
from tests.test_injection import ObedientLlm


def action(kind: str, status: str, result: dict[str, Any] | None, **request: Any) -> Action:
    return Action(type=kind, status=status, result=result, request=request,
                  account_id=request.get("account_id"))  # fmt: skip


ACTIONS = [
    action("ASK_CALLER", ActionStatus.DONE, {"status": "AVAILABLE"}, info="HOW_IT_HAPPENED"),
    action("ASK_CALLER", ActionStatus.DONE, {"status": "NONE"}, info="POLICE_REPORT"),
    action("ASK_CALLER", ActionStatus.RUNNING, None, info="TRANSACTION_ID"),
    action("WATCH_ACCOUNT", ActionStatus.DONE, {"status": "ACTIVE"}, account_id="NB-2"),
    action("REQUEST_FREEZE", ActionStatus.DONE, {"status": "REJECTED", "reason":
           "EVIDENCE_MISSING"}, account_id="NB-2", amount=20_000, basis="NB-M03"),
    action("REQUEST_FREEZE", ActionStatus.RUNNING, None, account_id="NB-2", amount=20_000,
           basis="NB-M03"),
]  # fmt: skip


def facts(outcome: Any, band: str) -> dict[str, Any]:
    message = Message(understanding={"summary": "The customer reports 20,000 Tk stolen"})
    result = CaseResult(
        outcome, "The two accounts had 5 transfers before", stolen=20_000,
        doubts=[f"{NO_MODEL}: AuthenticationError 401", "The story changed once"],
        accounts=[{"account": "NB-2", "bank": "NEON", "band": band, "arrived": 20_000,
                   "remains": 500, "why": ["Hardly used before"]}],
    )  # fmt: skip
    return _for_bank(SimpleNamespace(messages=[message], actions=ACTIONS), result)  # type: ignore[arg-type]


def test_report_facts_are_finished_and_in_plain_words() -> None:
    found = facts("LOST", "HIGH")
    assert found["done"] == [
        "The caller answered our question about how it happened",
        "The caller could not give a police report",
        "Freeze of 20,000 Tk in NB-2 under NB-M03: rejected (evidence missing)",
    ]
    assert found["doubts"] == [
        "Freeze of 20,000 Tk in NB-2: no answer from the bank when the case was closed",
        "Unclear evidence could not be reviewed a second time",
        "The story changed once",
    ]
    text = plain_report(found)
    assert report_problems(text, "LOST") == []
    assert "{" not in text and "AVAILABLE" not in text and "401" not in text


def test_a_rejected_report_never_calls_the_money_stolen() -> None:
    found = facts("REJECTED", "LOW")
    assert found["reported_payment_taka"] == 20_000 and "stolen_taka" not in found
    assert "20,000 Tk of the reported payment arrived" in found["found"][0]
    told = plain_report({name: value for name, value in found.items() if name != "reported"})
    assert "stolen" not in told
    assert report_problems("20,000 Tk of the stolen money arrived.", "REJECTED")
    assert not report_problems("20,000 Tk of the stolen money arrived.", "LOST")


@pytest.mark.parametrize("text", [
    "Next step: ask the caller, which is available.", "NB-2 was judged HIGH.",
    "HOW_IT_HAPPENED was answered.",
])  # fmt: skip
async def test_a_report_with_leftovers_is_replaced_but_a_good_message_stays(text: str) -> None:
    class Llm:
        async def ask(self, prompt: Any, link: Any) -> Texts:
            return Texts(message_to_caller="Please visit your branch.", report_to_bank=text)

    case = CaseFacts("LOST", "ENGLISH", True, {}, facts("LOST", "HIGH"))
    message, report, problems = await write_texts(Llm(), case, Link())  # type: ignore[arg-type]
    assert message == "Please visit your branch."
    assert report == plain_report(case.for_bank) and problems


PROMISES = [
    "The bank will contact you soon.", "We'll let you know.", "You will be contacted.",
    "Bank apnar sathe jogajog korbe.", "Amra apnake janabo.",
    "ব্যাংক আপনার সঙ্গে যোগাযোগ করবে।", "আমরা আপনাকে জানাবো।",
]  # fmt: skip
ADVICE = [
    "Please contact your branch.", "Apni branch e jogajog korben.", "Branch e jogajog korun.",
    "আপনার শাখায় যোগাযোগ করুন।", "আপনি শাখায় যোগাযোগ করবেন।",
    "You will need your receipts at the branch.",
]  # fmt: skip


def test_promises_are_caught_and_advice_is_not() -> None:
    def found(text: str) -> list[str]:
        return problems_in(text, own_accounts=set(), other_names=set(), allowed_numbers=set())

    assert [text for text in PROMISES if not found(text)] == []
    ours = [text for texts in CALLER.values() for text in texts.values()]
    assert [text for text in [*ADVICE, *NEXT_STEPS.values(), *ours] if found(text)] == []


@pytest.mark.parametrize(("outcome", "judged_stolen"), [("REJECTED", False), ("LOST", True)])
def test_the_portal_knows_when_money_was_not_judged_stolen(
    outcome: str, judged_stolen: bool
) -> None:
    case = Case(
        id=1, run_id=1, city_case_id="K-1", kind="THEFT", status="CLOSED", outcome=outcome,
        bank="NEON", opened_at=NOW - timedelta(minutes=9), closed_at=NOW, account_id=None,
        trail={"source": OWN_ACCOUNT, "stolen": 18_500, "cash_out": 0, "accounts": {
            "BC-2": {"bank": "BCB", "arrived": 18_500, "left": 0, "remains": 18_500,
                     "evidence": ["TX-9"]}}},
    )  # fmt: skip
    file = CaseFile(case=case, run=Run(id=1, city_run_id="R-1"), now=NOW, connected={"NEON"})
    viewer = Viewer(1, "a@x", "A", Role.ADMIN)
    row = _row(viewer, file, file.parts())
    assert row["judged_stolen"] is judged_stolen
    assert ("did not judge the money stolen" in row["what_happened"][1]) is not judged_stolen


@pytest.mark.skipif(not os.getenv("ANTHROPIC_API_KEY"), reason="needs a key for the real models")
async def test_real_models_write_finished_reports_and_give_a_next_step() -> None:
    llm = create_llm(Settings(city_key=SecretStr("unused")), NoStorage())  # type: ignore[arg-type]
    cases = [
        CaseFacts(
            outcome, language, True,
            {"outcome": OUTCOME_IN_WORDS[outcome], "your_payment_taka": 20_000,
             "next_step": NEXT_STEPS[outcome]},
            facts(outcome, band),
            freezes=FreezeState(permanent=20_000 if outcome == "RECOVERED" else 0, stolen=20_000),
        )
        for outcome, band in (("REJECTED", "LOW"), ("LOST", "HIGH"), ("RECOVERED", "HIGH"))
        for language in ("ENGLISH", "BANGLISH", "BANGLA")
    ]  # fmt: skip
    written = await together(*(write_texts(llm, case, Link()) for case in cases))
    for case, (message, report, problems) in zip(cases, written, strict=True):
        print(f"\n{case.outcome} {case.language} {problems}\n  {message}\n  {report}")
        assert report_problems(report, case.outcome) == []
        assert check_caller_text(message, case) == []


class CarelessLlm(ObedientLlm):
    """Calls the money stolen, whatever was decided."""

    async def ask(self, prompt: Any, link: Any = None) -> Any:
        if prompt.answer is Texts:
            return Texts(
                message_to_caller="The bank will contact you soon.",
                report_to_bank="20,000 Tk of the stolen money arrived in BC-2.",
            )
        return await super().ask(prompt, link)


async def test_closing_an_honest_payment_reports_no_theft_even_with_a_careless_model() -> None:
    work, tracer, picture = await judged_theft(CarelessLlm(), "honest")
    await close_case(work, _result(work, tracer, picture))  # type: ignore[arg-type]
    [closing] = work.services.city.closed
    assert closing.outcome == "REJECTED"
    assert (
        "stolen" not in closing.report_to_bank and "will contact" not in closing.message_to_caller
    )
    assert "20,000 Tk of the reported payment arrived" in closing.report_to_bank
    assert report_problems(closing.report_to_bank, "REJECTED") == []
