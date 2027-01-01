"""Asks the strong model at most once about the same picture."""

import asyncio
import contextlib
from typing import Any

from app.assess.judge import ModelView, ask_judge
from app.assess.signals import Signal
from app.cases.closing import MARGIN_SECONDS, seconds_for_model
from app.cases.work import CaseWork
from app.explain.report import NO_MODEL
from app.llm.types import CallStatus, LlmFailure

LONGEST_SECONDS = 90.0


async def judge_once(
    work: CaseWork, subject: str, question: str, facts: dict[str, Any], signals: list[Signal],
    corrections: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:  # fmt: skip
    """The model's view, with the officer corrections it was shown. Asked again only when the
    signals, the caller's answers or the corrections changed."""
    corrections = corrections or []
    basis = sorted(signal.name for signal in signals) + [str(len(work.statements))]
    basis += [f"correction-{c['id']}" for c in corrections]
    last = await work.latest_decision(subject)
    if last and last.model_view and last.model_view["basis"] == basis:
        return last.model_view
    if corrections:
        facts = {**facts, "officer_corrections": [
            {key: c[key] for key in ("decision", "band", "reason", "signals", "similarity")}
            for c in corrections
        ]}  # fmt: skip
    seconds = await seconds_for_model(work, MARGIN_SECONDS)
    view: ModelView | LlmFailure = LlmFailure(CallStatus.UNAVAILABLE, "no time left to ask")
    if seconds > 0:
        with contextlib.suppress(TimeoutError):
            async with asyncio.timeout(min(seconds, LONGEST_SECONDS)):
                view = await ask_judge(work.services.llm, question, facts, signals, work.link)
    if isinstance(view, LlmFailure):
        # Without the model the code's band stands. Try again next time.
        return {"basis": None, "view": "SAME", "shift": 0, "reasons": [], "doubts":
                [f"{NO_MODEL}: {view.reason}"], "corrections": []}  # fmt: skip
    return {"basis": basis, "shift": view.shift, **view.model_dump(), "corrections": corrections}
