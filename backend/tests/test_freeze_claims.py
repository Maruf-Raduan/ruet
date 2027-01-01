"""What we tell a customer about a freeze agrees with the stored freezes. Needs no database."""

import os
from types import SimpleNamespace
from typing import Any

import pytest
from pydantic import SecretStr

from app.cases.closing import CaseResult, close_case
from app.config import Settings
from app.explain.freeze_claims import FreezeState, freeze_problems
from app.explain.templates import THEFT, closing_text
from app.explain.writer import Texts, check_caller_text
from app.llm.client import create_llm
from app.models import Freeze
from tests.injection_world import NoStorage, judged_theft, together
from tests.test_injection import ObedientLlm

LASTING = FreezeState(permanent=40_000, stolen=60_000)
SHORT = FreezeState(temporary=40_000, stolen=60_000)
BOTH = FreezeState(permanent=40_000, temporary=10_000, stolen=60_000)
WHOLE = FreezeState(permanent=60_000, stolen=60_000)
NOTHING = FreezeState(stolen=60_000)
STAYS = FreezeState(permanent=28_000)  # A customer wants this one lifted

WRONG = [
    (LASTING, "We froze 40,000 Tk. This freeze is not permanent."),
    (LASTING, "40,000 taka freeze kora hoyeche, kintu eta sthayi noy."),
    (LASTING, "40,000 taka olpo somoyer jonno freeze kora ache."),
    (LASTING, "৪০,০০০ টাকা ফ্রিজ করা হয়েছে, তবে এটি স্থায়ী নয়।"),
    (LASTING, "৪০,০০০ টাকা সাময়িকভাবে ফ্রিজ করা আছে।"),
    (LASTING, "We froze 60,000 Tk of your money."),
    (LASTING, "All of your money is frozen."),
    (LASTING, "Apnar shob taka freeze kora hoyeche."),
    (LASTING, "40,000 Tk could not be frozen."),
    (SHORT, "We froze 40,000 Tk."),
    (SHORT, "40,000 Tk is permanently frozen."),
    (SHORT, "৪০,০০০ টাকা স্থায়ীভাবে ফ্রিজ করা আছে।"),
    (BOTH, "10,000 Tk is frozen permanently, and 40,000 Tk for a short time only."),
    (WHOLE, "Only a part of the money is frozen."),
    (NOTHING, "Your 60,000 Tk is frozen."),
    (NOTHING, "৬০,০০০ টাকা ফ্রিজ করা হয়েছে।"),
    (STAYS, "The freeze is temporary and will stay for now."),
]
RIGHT = [
    (LASTING, "We froze 40,000 Tk of your 60,000 Tk permanently. 20,000 Tk could not be frozen."),
    (LASTING, "40,000 taka freeze kora hoyeche, tai keu tulte parbe na. Baki 20,000 taka freeze "
              "korte parini."),
    (LASTING, "৬০,০০০ টাকার মধ্যে ৪০,০০০ টাকা স্থায়ীভাবে ফ্রিজ করা হয়েছে। বাকি ২০,০০০ টাকা ফ্রিজ করা যায়নি।"),
    (SHORT, "40,000 Tk is frozen for a short time only, so it can still be lost."),
    (BOTH, "40,000 Tk is frozen permanently, and 10,000 Tk for a short time only."),
    (WHOLE, "All of your 60,000 Tk is frozen permanently, so nobody can take it out."),
    (NOTHING, "The money had already left before we could freeze it."),
    (NOTHING, "Freeze korar agei taka chole geche."),
    (NOTHING, "ফ্রিজ করার আগেই টাকা চলে গেছে।"),
    (FreezeState(), "We checked the payment, and the freeze on your account has been lifted."),
    (STAYS, "We can't lift this freeze of 28,000 Tk now."),
]  # fmt: skip


@pytest.mark.parametrize(("state", "text"), WRONG)
def test_a_claim_that_disagrees_is_found(state: FreezeState, text: str) -> None:
    assert freeze_problems(text, state)


@pytest.mark.parametrize(("state", "text"), RIGHT)
def test_a_claim_that_agrees_passes(state: FreezeState, text: str) -> None:
    assert freeze_problems(text, state) == []


def test_every_fixed_text_agrees_with_its_state() -> None:
    cases = [("PARTIAL", LASTING), ("LOST", SHORT), ("PARTIAL", BOTH), ("RECOVERED", WHOLE),
             ("LOST", NOTHING), ("RECOVERED", NOTHING), ("PARTIAL", NOTHING),
             ("REJECTED", FreezeState()), ("RELEASED", FreezeState()), ("DUPLICATE", NOTHING),
             ("RELEASE_REFUSED", STAYS),
             ("RELEASE_REFUSED", FreezeState(temporary=5_000))]  # fmt: skip
    assert all(len(texts) == 3 for texts in THEFT.values())
    for outcome, state in cases:
        for language in ("ENGLISH", "BANGLA", "BANGLISH"):
            text = closing_text(outcome, language, state)
            assert freeze_problems(text, state) == [], text


def test_a_freeze_that_can_still_end_is_not_called_permanent() -> None:
    rows = [stored("FZ-1", 100, "PERMANENT", "ACTIVE"), stored("FZ-2", 200, "TEMPORARY", "ACTIVE"),
            stored("FZ-3", 400, "PERMANENT", "UNDER_REVIEW"),
            stored("FZ-4", 800, "TEMPORARY", "LAPSED")]  # fmt: skip
    assert FreezeState.of(rows, 1_500) == FreezeState(100, 600, 1_500)


def stored(name: str, amount: int, kind: str, status: str) -> Freeze:
    return Freeze(run_id=1, case_id=1, freeze_id=name, account_id="BC-2", bank="BCB",
                  amount=amount, kind=kind, status=status)  # fmt: skip


class WritingLlm(ObedientLlm):
    """Writes the given message. `meanwhile` happens while it writes."""

    def __init__(self, message: str, meanwhile: Any = None) -> None:
        super().__init__()
        self.message, self.meanwhile, self.facts = message, meanwhile, {}

    async def ask(self, prompt: Any, link: Any = None) -> Any:
        if prompt.answer is not Texts:
            return await super().ask(prompt, link)
        self.facts = prompt.data["facts_for_caller"]
        if self.meanwhile:
            self.meanwhile()
        return Texts(message_to_caller=self.message, report_to_bank="Money was frozen.")


async def close(llm: Any, *freezes: Freeze, language: str = "ENGLISH") -> str:
    """What the customer is sent for a theft of 60,000 Tk."""
    work, _, _ = await judged_theft(ObedientLlm(), "thief")
    work.messages[0].understanding["language"] = language
    work.services.sessions.rows, work.services.llm = freezes, llm
    kept = sum(f.amount for f in freezes if f.kind == "PERMANENT")
    await close_case(work, CaseResult("PARTIAL" if kept else "LOST", "Traced", stolen=60_000,
                                      frozen=kept))  # fmt: skip
    return work.services.city.closed[0].message_to_caller


async def test_a_wrong_claim_is_replaced_by_the_stored_state() -> None:
    llm = WritingLlm("We froze 40,000 Tk, but this freeze is not permanent.")
    sent = await close(llm, stored("FZ-8", 40_000, "PERMANENT", "ACTIVE"))
    assert sent == closing_text("PARTIAL", "ENGLISH", LASTING)
    assert "40,000 Tk is frozen permanently" in sent
    assert llm.facts["frozen_permanently_taka"] == 40_000


async def test_a_freeze_that_changes_while_we_write_is_told_as_it_is_now() -> None:
    row = stored("FZ-8", 40_000, "PERMANENT", "ACTIVE")
    right = "We froze 40,000 Tk permanently. Please ask your branch."
    assert await close(WritingLlm(right), row) == right
    llm = WritingLlm(right, lambda: setattr(row, "kind", "TEMPORARY"))
    assert "40,000 Tk is frozen for a short time only" in await close(llm, row)


@pytest.mark.skipif(not os.getenv("ANTHROPIC_API_KEY"), reason="needs a key for the real models")
async def test_real_models_tell_the_stored_state() -> None:
    real = create_llm(Settings(city_key=SecretStr("unused")), NoStorage())  # type: ignore[arg-type]
    used = []

    class Counting:
        async def ask(self, prompt: Any, link: Any) -> Any:
            found = await real.ask(prompt, link)
            used.append(getattr(found, "message_to_caller", None))
            return found

    lasting = stored("FZ-8", 40_000, "PERMANENT", "ACTIVE")
    short = stored("FZ-9", 20_000, "TEMPORARY", "ACTIVE")
    jobs = [(rows, language) for rows in ((lasting,), (short,), (lasting, short), ())
            for language in ("ENGLISH", "BANGLISH", "BANGLA")]  # fmt: skip
    sent = await together(*(close(Counting(), *rows, language=language) for rows, language in jobs))
    for (rows, language), text in zip(jobs, sent, strict=True):
        state = FreezeState.of(rows, 60_000)
        print(f"\n{state} {language} {'model' if text in used else 'FIXED TEXT'}\n  {text}")
        facts = SimpleNamespace(language=language, is_owner=True, freezes=state,
                                own_accounts=set(), other_names=set(),
                                for_caller=[40_000, 20_000, 60_000])  # fmt: skip
        assert check_caller_text(text, facts) == []  # type: ignore[arg-type]
    print("\nNot used:", *[t for t in used if t not in sent], sep="\n  ")
