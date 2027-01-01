"""An officer's correction reaches the judge for a similar account, and the gate still decides."""

from datetime import timedelta
from typing import Any

from sqlalchemy import select

from app.assess.judge import ModelView
from app.db import Sessions
from app.models import Decision, Document
from app.portal.models import Correction, User
from tests.test_cases import MULE, START, FakeLlm, World

REASON = "The seller showed us the delivery papers"


class JudgingLlm(FakeLlm):
    def __init__(self, view: str, **understanding: Any) -> None:
        super().__init__(**understanding)
        self.view, self.asked = view, []

    async def ask(self, prompt: Any, link: Any) -> Any:
        if prompt.purpose == "judge_account":
            self.asked.append(prompt.data)
            return ModelView(view=self.view, reasons=["TX-1"], doubts=[])  # type: ignore[arg-type]
        return await super().ask(prompt, link)


async def unclear_world(
    sessions: Sessions, view: str, evidence: tuple[str, ...] = ("TRACE",)
) -> World:
    """A run in which code alone finds the account unclear."""
    world = World(sessions)
    world.services.llm = JudgingLlm(view, story="NOT_TOLD")  # type: ignore[assignment]
    await world.prepare()
    async with sessions.begin() as session:
        document = await session.scalar(select(Document))
        assert document
        [rule] = document.extraction["rules"]
        document.extraction = {**document.extraction, "rules": [{**rule, "evidence": evidence}]}
    return world


async def decisions(sessions: Sessions) -> list[Decision]:
    async with sessions() as session:
        return list(
            await session.scalars(
                select(Decision).where(Decision.subject == MULE).order_by(Decision.id)
            )
        )


async def correct(sessions: Sessions, decision: Decision, bank: str) -> None:
    async with sessions.begin() as session:
        user = User(email=f"{bank}@example.com", name="Officer", password_hash="-", role="OFFICER")
        session.add(user)
        await session.flush()
        session.add(Correction(
            run_id=decision.run_id, case_id=decision.case_id, decision_id=decision.id, bank=bank,
            user_id=user.id, decision=decision.decision, band=decision.band, reason=REASON,
            signals=sorted({s["name"] for s in decision.signals}),
        ))  # fmt: skip


async def similar_case(world: World) -> Decision:
    """A later run, where money reached an account with the same signals."""
    world.services.llm.asked.clear()  # type: ignore[attr-defined]
    world.city.started.clear()
    await world.send("RUN_STARTED", run_id="R-2", starts_at=START.isoformat(),
                     seconds_per_minute=9,
                     ends_at=(START + timedelta(minutes=60)).isoformat())  # fmt: skip
    await world.report("MSG-2", run_id="R-2")
    return (await decisions(world.sessions))[-1]


async def test_correction_is_shown_to_the_judge_and_saved(sessions: Sessions) -> None:
    world = await unclear_world(sessions, "LESS")
    await world.report()
    first = (await decisions(sessions))[-1]
    assert first.model_view and first.model_view["code_band"] == "MEDIUM"
    assert first.model_view["corrections"] == []
    await correct(sessions, first, "DOEL")

    later = await similar_case(world)
    [facts] = world.services.llm.asked  # type: ignore[attr-defined]
    [shown] = facts["officer_corrections"]
    assert shown["reason"] == REASON and "id" not in shown
    assert later.run_id != first.run_id and later.model_view
    assert [c["reason"] for c in later.model_view["corrections"]] == [REASON]


async def test_correction_of_another_bank_is_not_used(sessions: Sessions) -> None:
    world = await unclear_world(sessions, "SAME")
    await world.report()
    await correct(sessions, (await decisions(sessions))[-1], "NEON")
    later = await similar_case(world)
    [facts] = world.services.llm.asked  # type: ignore[attr-defined]
    assert "officer_corrections" not in facts
    assert later.model_view and later.model_view["corrections"] == []


async def test_correction_never_skips_the_policy_gate(sessions: Sessions) -> None:
    """The judge is sure after reading the correction, but the bank's proof is missing."""
    world = await unclear_world(sessions, "MORE", ("TRACE", "POLICE_REPORT"))
    await world.report()
    await correct(sessions, (await decisions(sessions))[-1], "DOEL")
    later = await similar_case(world)
    assert later.model_view and later.model_view["corrections"]
    assert (later.band, later.decision) == ("HIGH", "WAIT_FOR_PROOF")
    assert not world.city.requests("REQUEST_FREEZE")
