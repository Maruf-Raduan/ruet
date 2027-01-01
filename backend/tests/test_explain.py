from dataclasses import replace

from app.explain.freeze_claims import FreezeState
from app.explain.privacy import problems_in
from app.explain.templates import CALLER
from app.explain.writer import CaseFacts, check_caller_text

FACTS = CaseFacts(
    outcome="PARTIAL", language="ENGLISH", is_owner=True,
    for_caller={"your_payment_taka": 85000, "frozen_taka": 50000}, for_bank={},
    own_accounts={"BC-1029"}, other_names={"Sumon Ali"},
    freezes=FreezeState(permanent=50_000, stolen=85_000),
)  # fmt: skip


def test_own_facts_may_be_told_also_in_bangla_digits() -> None:
    assert check_caller_text("We froze 50,000 Tk of your 85000 Tk from BC-1029.", FACTS) == []
    bangla = replace(FACTS, language="BANGLA")
    assert check_caller_text("৮৫,০০০ টাকার মধ্যে ৫০,০০০ টাকা ফ্রিজ হয়েছে।", bangla) == []


def test_scripts_are_not_mixed() -> None:
    assert check_caller_text(
        "Bank sh\u09c0ghroi jogajog korbe.", replace(FACTS, language="BANGLISH")
    )
    assert check_caller_text("Taka bair\u00e9 geche.", replace(FACTS, language="BANGLISH"))
    assert check_caller_text("The money is safe.", replace(FACTS, language="BANGLA"))


def test_nothing_about_others_and_no_invented_number_passes() -> None:
    for text in (
        "The money went to NB-4471.", "Call 01XXX-220871.", "sumon ali took it.",
        "৯৯,০০০ টাকা পাবেন।",
    ):  # fmt: skip
        assert check_caller_text(text, FACTS), text


def test_every_fixed_text_is_safe_in_every_language() -> None:
    for texts in CALLER.values():
        for language in ("ENGLISH", "BANGLA", "BANGLISH"):
            found = problems_in(
                texts[language], own_accounts=set(), other_names=set(), allowed_numbers=set()
            )
            assert found == []
