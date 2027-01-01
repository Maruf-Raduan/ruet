"""While every model is down, the records alone never justify a lasting freeze."""

from datetime import timedelta
from typing import Any

import pytest
from sqlalchemy import select

from app.cases.advance import advance
from app.cases.theft import NOTHING_READ
from app.city.schemas import AccountTransfer, AccountTransfers
from app.db import Sessions
from app.llm.types import LlmFailure
from app.models import Case, Decision
from tests.test_cases import MULE, START, FakeCity, FakeLlm, World


class SuspiciousCity(FakeCity):
    """Most of the money was cashed out within minutes, so the records alone give HIGH."""

    def __init__(self) -> None:
        super().__init__()
        self.balance = 5_000

    async def get_account_transfers(self, run: str, name: str) -> AccountTransfers:
        found = await super().get_account_transfers(run, name)
        if name == MULE:
            found.transfers.insert(0, AccountTransfer(
                ref="TX-2", at=START + timedelta(minutes=3), dir="OUT", amount=15_000,
                other_bank="CASH",
            ))  # fmt: skip
        return found


class DeadLlm(FakeLlm):
    async def ask(self, prompt: Any, link: Any) -> Any:
        return LlmFailure("UNAVAILABLE", "wrong key")


@pytest.mark.parametrize(("is_down", "band", "freezes"), [(False, "HIGH", 1), (True, "MEDIUM", 0)])
async def test_no_lasting_freeze_while_nothing_can_be_read(
    sessions: Sessions, is_down: bool, band: str, freezes: int
) -> None:
    world = World(sessions)
    world.city = world.services.city = SuspiciousCity()  # type: ignore[assignment]
    world.services.llm = (DeadLlm if is_down else FakeLlm)(story="NOT_TOLD")  # type: ignore[assignment]
    await world.prepare()
    await world.report()
    async with sessions() as session:
        decision = await session.scalar(
            select(Decision).where(Decision.subject == MULE).order_by(Decision.id.desc())
        )
    assert decision and decision.score and decision.score >= 60
    assert decision.band == band
    assert (NOTHING_READ in decision.doubts) is is_down
    assert len(world.city.requests("REQUEST_FREEZE")) == freezes


async def test_a_dead_model_can_not_keep_a_case_open(sessions: Sessions) -> None:
    """Close to the end, no time is left to ask the judge again."""
    asked: list[str] = []

    class CountingLlm(DeadLlm):
        async def ask(self, prompt: Any, link: Any) -> Any:
            asked.append(prompt.purpose)
            return await super().ask(prompt, link)

    world = World(sessions)
    world.services.llm = CountingLlm()  # type: ignore[assignment]
    await world.prepare()
    await world.report()
    assert "judge_account" in asked
    asked.clear()
    world.clock.at = START + timedelta(minutes=57, seconds=30)
    async with sessions() as session:
        case_id = await session.scalar(select(Case.id))
    assert case_id
    await advance(world.services, case_id)
    assert world.city.closed and "judge_account" not in asked
