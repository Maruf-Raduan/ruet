"""Reads a bank's list of our freeze requests after an answer was lost. Pure code.

Sending a freeze twice takes money that isn't stolen. So only the newest list counts, and only
if we asked for it after our request and it came when it was due.
"""

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Any

from app.models import Action, ActionStatus

FREEZE_TAKES = timedelta(minutes=6)


class Answer(StrEnum):
    WAIT = "WAIT"
    ASK_AGAIN = "ASK_AGAIN"
    LACKS_IT = "LACKS_IT"
    DECIDED = "DECIDED"


@dataclass(frozen=True)
class Found:
    answer: Answer
    entry: dict[str, Any] = field(default_factory=dict)


def lists_for(action: Action, others: list[Action]) -> list[Action]:
    """The lists we asked for because of this request, the oldest first."""
    found = [a for a in others if a.purpose.startswith(f"check-{action.id}-")]
    return sorted(found, key=lambda a: int(a.purpose.rsplit("-", 1)[1]))


def sent_at(action: Action) -> datetime:
    again = (action.result or {}).get("sent_at")
    return datetime.fromisoformat(again) if again else action.planned_at


def look_up(action: Action, others: list[Action], now: datetime) -> Found:
    lists = lists_for(action, others)
    newest = lists[-1] if lists else None
    if newest and newest.status not in (ActionStatus.DONE, ActionStatus.REFUSED):
        return Found(Answer.WAIT)  # The list is on its way
    if newest is None or not _counts(newest, action):
        return Found(Answer.ASK_AGAIN)

    def same(request: dict[str, Any]) -> bool:
        return all(request.get(k) == action.request[k] for k in ("account_id", "amount", "basis"))

    listed = [entry for entry in (newest.result or {})["requests"] if same(entry)]
    # Equal requests of this case whose answer we know, or will get as an event
    answered = [
        a
        for a in others
        if a.type == "REQUEST_FREEZE"
        and a.status in (ActionStatus.RUNNING, ActionStatus.DONE)
        and same(a.request)
    ]
    if len(listed) <= len(answered):
        return Found(Answer.LACKS_IT)
    for known in (a.result for a in answered if a.status == ActionStatus.DONE and a.result):
        match = next((e for e in listed if _is_result(e, known)), None)
        if match:
            listed.remove(match)
    if any(a.status == ActionStatus.RUNNING for a in answered):
        return Found(Answer.WAIT)  # We can't tell yet which entry belongs to which request
    decided = next((e for e in listed if e["status"] != "PENDING"), None)
    if decided:
        return Found(Answer.DECIDED, decided)
    # The bank has it, so nothing is lost by waiting until the result is due.
    due = now - sent_at(action) >= FREEZE_TAKES
    return Found(Answer.ASK_AGAIN if due else Answer.WAIT)


def _counts(newest: Action, action: Action) -> bool:
    result = newest.result or {}
    if newest.status != ActionStatus.DONE or "requests" not in result or "read_at" not in result:
        return False
    if newest.ready_at is None:
        return False
    # The city may cut event times to whole minutes.
    due = newest.ready_at.replace(second=0, microsecond=0)
    came_when_due = datetime.fromisoformat(result["read_at"]) >= due
    return came_when_due and newest.planned_at >= sent_at(action)


def _is_result(entry: dict[str, Any], known: dict[str, Any]) -> bool:
    return all(entry.get(k) == known.get(k) for k in ("status", "freeze_id"))
