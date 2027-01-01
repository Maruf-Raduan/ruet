"""Asks the strong model at most once about the same picture."""

from typing import Any

from app.assess.judge import ask_judge
from app.assess.signals import Signal
from app.cases.work import CaseWork
from app.llm.types import LlmFailure


async def judge_once(
    work: CaseWork, subject: str, question: str, facts: dict[str, Any], signals: list[Signal]
) -> dict[str, Any]:
    """The model's view. Asked again only when the signals or the caller's answers changed."""
    basis = sorted(signal.name for signal in signals) + [str(len(work.statements))]
    last = await work.latest_decision(subject)
    if last and last.model_view and last.model_view["basis"] == basis:
        return last.model_view
    view = await ask_judge(work.services.llm, question, facts, signals, work.link)
    if isinstance(view, LlmFailure):
        # Without the model the code's band stands. Try again next time.
        return {"basis": None, "view": "SAME", "shift": 0, "reasons": [], "doubts":
                [f"The strong model gave no answer: {view.reason}"]}  # fmt: skip
    return {"basis": basis, "shift": view.shift, **view.model_dump()}
