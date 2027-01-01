"""Who may see what. Every route uses this module, so the rules live in one place.

A bank sees a case if one of its customers or accounts is in it. It sees its own side in
full. Of the other banks' side it sees only the fields in SHARED_FIELDS. This is an allow
list: a new field stays hidden until someone adds it here.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from app.portal.models import Role

Item = dict[str, Any]

# What another bank may see of an item that isn't its own. A kind with no fields is left out.
SHARED_FIELDS: dict[str, frozenset[str]] = {
    "accounts": frozenset({"account_id", "bank"}),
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
            visible.append({**item, "own": True})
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
