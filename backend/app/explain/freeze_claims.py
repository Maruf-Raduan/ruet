"""What a customer may be told about a freeze: its kind and amount, as stored."""

import re
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from app.explain.privacy import SMALL_NUMBER, numbers_in, plain_digits

LIVE = ("STARTING", "ACTIVE", "UNDER_REVIEW")


@dataclass(frozen=True)
class FreezeState:
    """In Taka. A lasting freeze that hasn't started or is under review can still end, so it
    counts as temporary. `stolen` is 0 if the case is not about a theft."""

    permanent: int = 0
    temporary: int = 0
    stolen: int = 0

    @classmethod
    def of(cls, freezes: Iterable[Any], stolen: int = 0) -> "FreezeState":
        live = [f for f in freezes if f.status in LIVE]
        lasting = sum(f.amount for f in live if f.kind == "PERMANENT" and f.status == "ACTIVE")
        return cls(lasting, sum(f.amount for f in live) - lasting, stolen)

    @property
    def total(self) -> int:
        return self.permanent + self.temporary


def _one_spelling(text: str) -> str:
    """Some Bangla letters can be stored in two ways."""
    return unicodedata.normalize("NFC", text)


def _pattern(text: str) -> re.Pattern[str]:
    return re.compile(_one_spelling(text), re.IGNORECASE)


_END = r"(?![\u0980-\u09ff\w])"
_BN = r"(?<![\u0980-\u09ff])"
_FREEZE = _pattern(r"freez|froze|\bheld\b|\bon hold\b|\bat(?:ke|ka)|ফ্রিজ|আটক|আটকা|জমা রাখা")
_LIFTED = _pattern(r"lift|remov|unfr[eo]|releas|\btul|\bto[lr]a\b|তুল|তোলা")
_BEFORE = _pattern(
    r"before\b.{0,40}(?:freez|froze)|freez\w*.{0,20}\bage\w*|ফ্রিজ.{0,25}আগে|আটক.{0,25}আগে"
)
_NOT = _pattern(
    r"\b(?:no|not|nothing|none|never|cannot|unable|na|nai|ni|noy)\b|n['’]t\b"
    r"|\b(?:par|ho[iy]?|jay|kor[ae]?|gel|hoy)\w*ni\b"
    r"|না" + _END + r"|নি" + _END + r"|নয়" + _END + r"|নেই"
)
_TEMPORARY = _pattern(
    r"temporar|short time|short while|limited time"
    r"|\b(?:not|n['’]t)\b(?: \w+){0,2} (?:permanent|lasting|for good)"
    r"|\b(?:olpo|alpo|kichu|kisu)\s?(?:kichu )?(?:shomoy|somoy|shomoi|somoi|din)"
    r"|\b(?:sh|s)[ao]m[ao]yik|\b[ao]st?hay?i"
    r"|\b(?:permanent|st?hay?i)\w*(?: \w+){0,2} (?:na|noy|nai|hoyni|ni)\b"
    r"|সাময়িক|অস্থায়ী|(?:অল্প|কিছু) (?:কিছু )?(?:সময়|দিন)"
    r"|স্থায়ী(?:ভাবে)?(?: [\u0980-\u09ff]+){0,2} (?:নয়|না|নি|হয়নি)" + _END
)
_PERMANENT = _pattern(r"permanent|\blasting|for good|indefinite|\bst?hay?i|" + _BN + r"স্থায়ী")
_ALL = _pattern(
    r"\b(?:all|entire|whole|full|fully|sh?ob|sh?omosto|shompurno|sompurno|puro|purota)\b"
    r"|" + _BN + r"(?:সব|সমস্ত|সম্পূর্ণ|পুরো)"
)
_PART = _pattern(r"\b(?:part|partly|some|ongsho|kichu ta|kichuta)\b|অংশ|কিছুটা")
_CLAUSES = _pattern(
    r"(?<=[.!?।;:])\s+|\n|,\s+"
    r"|\s(?:and|but|so|because|while|ebong|kintu|ar|tai|jate|jeno|এবং|কিন্তু|আর|তাই|যাতে|যেন)\s"
)


def freeze_problems(text: str, state: FreezeState) -> list[str]:
    """Compares each claim about a freeze with the stored state. A claim we misread costs only
    the model's wording: the fixed text is used instead."""
    plain = _one_spelling(plain_digits(text))
    problems = set()
    says_temporary = bool(_TEMPORARY.search(plain))
    if says_temporary and not state.temporary:
        problems.add("calls the freeze temporary or not permanent, but no freeze is temporary")
    if state.stolen and state.temporary and not says_temporary:
        problems.add("doesn't say that the freeze is for a short time only")
    for clause in _CLAUSES.split(plain):
        problems |= _problems_of_clause(clause, state)
    return sorted(problems)


def _problems_of_clause(clause: str, state: FreezeState) -> set[str]:
    rest = _TEMPORARY.sub(" ", clause)
    temporary, permanent = rest != clause, bool(_PERMANENT.search(rest))
    if not _FREEZE.search(clause) or _LIFTED.search(clause) or _BEFORE.search(clause):
        # "It is permanent" is about the freeze too. "Gone for good" is not.
        alone = permanent and "for good" not in clause.lower()
        return {"calls a freeze permanent, but none is"} if alone and not state.permanent else set()
    numbers = {n for n in numbers_in(re.sub(r"\b[A-Z]{1,3}-[\w-]+", "", clause))
               if n >= SMALL_NUMBER}  # fmt: skip
    if _NOT.search(rest):
        gone = state.stolen - state.total
        wrong = numbers & ({state.permanent, state.temporary, state.total} - {0, gone})
        return {"says that frozen money is not frozen"} if wrong else set()
    if not state.total:
        return {"says that money is frozen, but nothing is"}
    problems = set()
    if permanent and not state.permanent:
        problems.add("calls a freeze permanent, but none is")
    right = {state.permanent, state.temporary, state.total}
    if temporary != permanent:
        right = {state.temporary} if temporary else {state.permanent}
    if numbers and not numbers & right:
        problems.add("gives a wrong amount for the freeze")
    if state.stolen:
        if _ALL.search(clause) and state.total < state.stolen:
            problems.add("says that all money is frozen, but only a part is")
        if _PART.search(clause) and state.permanent >= state.stolen:
            problems.add("says that only a part is frozen, but all is")
    return problems
