"""What a customer hears when a case closes. Needs no database and no model."""

from types import SimpleNamespace

import pytest

from app.cases.closing import CaseResult, _for_caller, has_police_report
from app.explain.freeze_claims import FreezeState
from app.explain.privacy import says_no_return
from app.explain.templates import closing_text
from app.explain.writer import CaseFacts, check_caller_text, writing_tier
from app.llm.types import Tier

ALL_SAFE = FreezeState(permanent=85_000, stolen=85_000)


def holder(kind: str | None) -> SimpleNamespace:
    return SimpleNamespace(files=[{"id": "F-1", "facts": {"kind": kind} if kind else None}])


@pytest.mark.parametrize(("kind", "expected"), [("POLICE_REPORT", True), ("SMS", False),
                                                (None, False)])  # fmt: skip
def test_knows_if_the_police_report_arrived(kind: str | None, expected: bool) -> None:
    assert has_police_report(SimpleNamespace(messages=[], statements=[holder(kind)])) is expected


@pytest.mark.parametrize("outcome", ["RECOVERED", "PARTIAL", "LOST"])
def test_asks_for_a_police_report_only_if_we_have_none(outcome: str) -> None:
    result = CaseResult(outcome, "", stolen=85_000)
    without = _for_caller(result, ALL_SAFE, has_report=False)["next_step"]
    with_it = _for_caller(result, ALL_SAFE, has_report=True)["next_step"]
    assert "Make a police report" in without
    assert "Make a police report" not in with_it and "We have your police report" in with_it


@pytest.mark.parametrize("language", ["ENGLISH", "BANGLA", "BANGLISH"])
def test_fixed_text_follows_the_police_report_and_passes_the_checks(language: str) -> None:
    for has_report in (False, True):
        facts = CaseFacts(
            outcome="RECOVERED", language=language, is_owner=True,
            for_caller={"frozen_permanently_taka": 85_000}, for_bank={}, freezes=ALL_SAFE,
            has_police_report=has_report,
        )  # fmt: skip
        text = closing_text("RECOVERED", language, ALL_SAFE, has_report)
        assert check_caller_text(text, facts) == []
    assert closing_text("RECOVERED", language, ALL_SAFE, True) != closing_text(
        "RECOVERED", language, ALL_SAFE, False
    )


@pytest.mark.parametrize("text", [
    "We are sorry, this money can't be returned to you.",
    "We cannot give it back, because it is permanently frozen.",
    "We could not get your money back.",
    "Dukhito, ei taka apnar ferot ana holo na, karon ta ekhon permanently frozen.",
    "Taka ferot dewa jabe na.",
    "এই টাকা ফেরত দেওয়া যাবে না।",
    "টাকা ফেরত আনা সম্ভব নয়।",
])  # fmt: skip
def test_finds_the_claim_that_safe_money_is_gone(text: str) -> None:
    assert says_no_return(text)


@pytest.mark.parametrize("text", [
    "Nobody can take it out. Ask your branch how you can get the frozen money back.",
    "We could not freeze the rest. Ask your branch how to get the money back.",
    "Keu taka tulte parbe na. Branch e jiggesh korun kivabe ferot paoa jay.",
    "কেউ টাকা তুলতে পারবে না। কীভাবে টাকা ফেরত পাবেন তা শাখায় জেনে নিন।",
])  # fmt: skip
def test_asking_how_to_get_it_back_is_fine(text: str) -> None:
    assert not says_no_return(text)


def test_strong_model_writes_bangla_only() -> None:
    assert writing_tier("ENGLISH") is Tier.SMALL
    assert writing_tier("BANGLA") is writing_tier("BANGLISH") is Tier.STRONG
