"""Who may see what. Every route uses this module, so the rules live in one place.

A bank sees a case if one of its customers or accounts is in it. It sees its own side in
full. Of the other banks' side it sees only the fields in SHARED_FIELDS. This is an allow
list: a new field stays hidden until someone adds it here.

Some texts mix the sides: the reason for a freeze at one bank may repeat what a customer of
another bank said. Such an item names every bank it `rests_on`, and a viewer who isn't all of
them gets it without the free text.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from app.portal.models import Role

Item = dict[str, Any]

EVERYONE = "*"  # The bank of an item that holds nothing private

# What another bank may see of an item that isn't its own. A kind with no fields is left out.
SHARED_FIELDS: dict[str, frozenset[str]] = {
    "accounts": frozenset({"account_id", "bank", "role", "connected", "arrived"}),
    "transfers": frozenset(
        {"ref", "at", "amount", "from_account", "from_bank", "to_account", "to_bank"}
    ),
    "freezes": frozenset(
        {"account_id", "bank", "amount", "kind", "status", "starts_at", "ends_at"}
    ),
    "messages": frozenset(),
    "decisions": frozenset(),
    "steps": frozenset(),
}
# What stays of an own item whose text rests on another bank's side too: ids, numbers and
# fixed texts. Reasons, doubts and the model's view are free text.
WITHOUT_TEXT = frozenset(
    {"id", "bank", "at", "subject", "decision", "score", "band", "signals", "alternatives",
     "documents", "evidence", "unsure"}
)  # fmt: skip
CUT_REASON = "Part of the reason comes from another bank's side and isn't shown here"


@dataclass(frozen=True)
class Viewer:
    user_id: int
    email: str
    name: str
    role: str
    bank_id: int | None = None
    bank: str | None = None
    bank_status: str | None = None

    @property
    def is_admin(self) -> bool:
        return self.role == Role.ADMIN


def is_own(viewer: Viewer, item: Item) -> bool:
    """An item belongs to the bank in `bank`. A transfer belongs to both of its banks."""
    if viewer.is_admin:
        return True
    banks = {item.get("bank"), item.get("from_bank"), item.get("to_bank")}
    return viewer.bank is not None and viewer.bank in banks


def visible_items(viewer: Viewer, kind: str, items: Iterable[Item]) -> list[Item]:
    shared = SHARED_FIELDS[kind]
    visible = []
    for item in items:
        if is_own(viewer, item):
            visible.append({**_without_others_text(viewer, item), "own": True})
        elif item.get("bank") == EVERYONE:
            visible.append({**item, "own": False})
        elif shared:
            visible.append({**{key: item[key] for key in shared if key in item}, "own": False})
    return visible


def visible_case(viewer: Viewer, parts: dict[str, list[Item]]) -> dict[str, list[Item]] | None:
    """The parts of a case this viewer may see, or None if the case isn't theirs to see."""
    involved = any(is_own(viewer, item) for items in parts.values() for item in items)
    if not involved and not viewer.is_admin:
        return None
    return {kind: visible_items(viewer, kind, items) for kind, items in parts.items()}


def may_read_document(viewer: Viewer, issuer: str, all_banks: frozenset[str]) -> bool:
    """A bank reads its own and public documents, not the internal ones of another bank."""
    return viewer.is_admin or issuer == viewer.bank or issuer not in all_banks


def _without_others_text(viewer: Viewer, item: Item) -> Item:
    """`rests_on` never leaves the server. Each signal has a bank of its own."""
    rests_on = item.get("rests_on")
    item = {key: value for key, value in item.items() if key != "rests_on"}
    if viewer.is_admin or rests_on is None:
        return item
    all_signals = item.get("signals", [])
    signals = [signal for signal in all_signals if signal["bank"] == viewer.bank]
    if set(rests_on) <= {viewer.bank} and len(signals) == len(all_signals):
        return item
    cut = {key: value for key, value in item.items() if key in WITHOUT_TEXT}
    reasons = [signal["reason"] for signal in signals]
    return {**cut, "signals": signals, "reason": ". ".join([*reasons, CUT_REASON]), "is_cut": True}
