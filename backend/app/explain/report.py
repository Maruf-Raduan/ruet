"""What a bank's report may say about a finished case: facts only, in plain words."""

import re
from typing import Any

from app.models import Action, ActionStatus

REJECTED = "REJECTED"
NO_MODEL = "The strong model gave no answer"  # How a doubt starts when the judge was unavailable

OUTCOMES = {
    "RECOVERED": "All of the stolen money is frozen for good",
    "PARTIAL": "Part of the stolen money is frozen",
    "LOST": "The stolen money had left before it could be frozen",
    REJECTED: "Not judged as a theft. Nothing is frozen",
    "DUPLICATE": "An earlier case already covers this report",
    "RELEASED": "The freeze was lifted",
    "RELEASE_REFUSED": "The freeze stays",
}
JUDGEMENTS = {
    "HIGH": "judged part of the theft",
    "MEDIUM": "the evidence about it is unclear",
    "LOW": "not judged part of a theft",
}
ASKED = {
    "TRANSACTION_ID": "the transfer id", "AMOUNT_AND_TIME": "the amount and time",
    "RECIPIENT": "the receiver", "PAYMENT_PROOF": "a proof of payment",
    "RECENT_ACTIVITY": "the account's recent activity", "POLICE_REPORT": "a police report",
    "HOW_IT_HAPPENED": "how it happened", "SOURCE_OF_MONEY": "where the money came from",
}  # fmt: skip
REQUESTS = {
    "REQUEST_FREEZE": "Freeze of {amount:,} Tk in {about}",
    "CONFIRM_FREEZE": "Lasting freeze for {about}",
    "RELEASE_FREEZE": "Lifting of {about}",
    "ESCALATE": "Approval for {amount:,} Tk in {about}",
}
FINISHED = (ActionStatus.DONE, ActionStatus.REFUSED)


def finished_actions(actions: list[Action]) -> list[str]:
    """Requests to banks with their answer, and what the caller could tell."""
    found = []
    for action in actions:
        result = action.result or {}
        if action.status not in FINISHED:
            continue
        if action.type == "ASK_CALLER":
            asked = ASKED.get(action.request.get("info", ""))
            told = {
                "AVAILABLE": "The caller answered our question about",
                "NONE": "The caller could not give",
            }
            if asked and result.get("status") in told:
                found.append(f"{told[result['status']]} {asked}")
        elif action.type in REQUESTS:
            answer = str(result.get("status") or "REFUSED").lower()
            why = result.get("reason")
            because = f" ({why.replace('_', ' ').lower()})" if why else ""
            basis = action.request.get("basis")
            found.append(f"{_request(action)}{f' under {basis}' if basis else ''}: "
                         f"{answer}{because}")  # fmt: skip
    return list(dict.fromkeys(found))


def unanswered(actions: list[Action]) -> list[str]:
    """Requests that had no result when the case ended are a real doubt."""
    return [
        f"{_request(action)}: no answer from the bank when the case was closed"
        for action in actions
        if action.type in REQUESTS and action.status not in FINISHED
    ]


def _request(action: Action) -> str:
    request = action.request
    about = request.get("account_id") or request.get("freeze_id")
    return REQUESTS[action.type].format(amount=request.get("amount") or 0, about=about)


def account_findings(accounts: list[dict[str, Any]], outcome: str) -> list[str]:
    money = "the reported payment" if outcome == REJECTED else "the stolen money"
    return [
        f"{a['account']} ({a['bank']}): {JUDGEMENTS[a['band']]}. {a['arrived']:,} Tk of {money} "
        f"arrived, about {a['remains']:,} Tk of it was still there. {'. '.join(a['why'])}"
        for a in accounts
    ]


def amounts(
    outcome: str, *, reported: int, frozen: int, temporary: int, cash_out: int
) -> dict[str, int]:
    """Only amounts that say something. Money that wasn't judged stolen is only "reported"."""
    if outcome == REJECTED:
        found = {"reported_payment_taka": reported}
    else:
        found = {"stolen_taka": reported, "frozen_for_good_taka": frozen,
                 "frozen_for_a_short_time_taka": temporary,
                 "taken_out_as_cash_taka": cash_out}  # fmt: skip
    return {name: amount for name, amount in found.items() if amount}


def real_doubts(doubts: list[str]) -> list[str]:
    """Without technical messages, which only our own logs need."""
    plain = ["Unclear evidence could not be reviewed a second time" if doubt.startswith(NO_MODEL)
             else doubt for doubt in doubts if doubt]  # fmt: skip
    return list(dict.fromkeys(plain))[:5]


_INTERNAL = re.compile(r"\b(HIGH|MEDIUM|LOW|MORE|SAME|LESS)\b|\b[A-Z]+(?:_[A-Z]+)+\b")
_UNFINISHED = re.compile(r"\bnext steps?\b|\bto[- ]do\b|\bask the (caller|customer)\b", re.I)
_CALLED_STOLEN = re.compile(r"\b(the|of|this) stolen (money|funds|amount|payment)\b", re.I)


def report_problems(report: str, outcome: str) -> list[str]:
    problems = []
    if _INTERNAL.search(report):
        problems.append("the report uses an internal rating or code")
    if _UNFINISHED.search(report):
        problems.append("the report lists open steps, but the case is finished")
    if outcome == REJECTED and _CALLED_STOLEN.search(report):
        problems.append("the report calls the money stolen, but it was not judged stolen")
    return problems


def plain_report(facts: dict[str, Any]) -> str:
    """The same facts without a model."""
    lines = []
    for name, value in facts.items():
        if value:
            text = "; ".join(value) if isinstance(value, list) else value
            lines.append(f"{name.replace('_', ' ').capitalize()}: {text}")
    return "\n".join(lines)
