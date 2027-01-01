"""Does the payment really come from the source that the customer names?"""

from datetime import timedelta
from typing import Any

import pytest
from sqlalchemy import select

from app.city.schemas import AccountTransfer, AccountTransfers
from app.db import Sessions
from app.models import Decision
from app.understand.schemas import AnswerReading
from tests.test_cases import START, VICTIM, FakeLlm, World

EMPLOYER, STRANGER = "OH-10", "BC-20"
OWNERS = {VICTIM: "The Customer", EMPLOYER: "Padma Textiles Ltd", STRANGER: "Some Person"}


class ReadingLlm(FakeLlm):
    """The customer names the employer as the source."""

    async def ask(self, prompt: Any, link: Any) -> Any:
        if prompt.purpose == "understand_answer":
            return AnswerReading(
                story="NOT_TOLD", transfer_ids=[], amounts=[], number_of_payments=None,
                accounts=[], people=["Padma Textiles"], contradicts_earlier=False,
                contradiction=None, summary="Salary from Padma Textiles",
            )  # fmt: skip
        return await super().ask(prompt, link)


async def decide(sessions: Sessions, sender: str, employer_months: int) -> Decision:
    """A frozen payment from `sender`. The employer paid in `employer_months` earlier months."""
    world = World(sessions)
    world.services.llm = ReadingLlm(  # type: ignore[assignment]
        intent="RELEASE_REQUEST", story="NOT_TOLD", amounts=[9_000]
    )
    await world.prepare()
    get_account = world.city.get_account

    async def account(run: str, name: str) -> Any:
        found = (await get_account(run, name)).model_dump(by_alias=True)
        frozen = [{"freeze_id": "FZ-5", "account_id": name, "amount": 9_000,
                   "kind": "PERMANENT", "status": "ACTIVE"}]  # fmt: skip
        freezes = frozen if name == VICTIM else []
        return type(await get_account(run, name)).model_validate(
            {**found, "owner": OWNERS[name], "freezes": freezes}
        )

    def row(days: int, name: str) -> AccountTransfer:
        return AccountTransfer(ref=f"TX-{days}", at=START - timedelta(days=days), dir="IN",
                               amount=9_000, other_bank="BCB", other=name)  # fmt: skip

    async def transfers(run: str, name: str) -> AccountTransfers:
        earlier = [row(30 * n, EMPLOYER) for n in range(1, employer_months + 1)]
        rows = [row(1, sender), *earlier] if name == VICTIM else []
        return AccountTransfers(account_id=name, transfers=rows)

    world.city.get_account = account  # type: ignore[method-assign]
    world.city.get_account_transfers = transfers  # type: ignore[method-assign]
    await world.report(transfer_ref=None)
    await world.finish("ASK_CALLER", status="AVAILABLE", evidence_id="ST-1", text="salary")
    async with sessions() as session:
        found = await session.scalar(select(Decision).where(Decision.subject == VICTIM))
    assert found
    return found


@pytest.mark.parametrize(
    ("sender", "employer_months", "signal", "decision"),
    [
        (EMPLOYER, 4, "SOURCE_NAMED", "RELEASE"),
        (STRANGER, 4, "SOURCE_PAYS_FROM_ELSEWHERE", "KEEP_FREEZE"),
        (STRANGER, 0, "SOURCE_DOES_NOT_FIT", "KEEP_FREEZE"),
    ],
)
async def test_the_payment_itself_must_come_from_the_named_source(
    sessions: Sessions, sender: str, employer_months: int, signal: str, decision: str
) -> None:
    found = await decide(sessions, sender, employer_months)
    [about_source] = [s for s in found.signals if s["name"].startswith("SOURCE_")]
    assert about_source["name"] == signal and found.decision == decision
    assert "Padma" not in found.reason  # Reasons may reach another bank
