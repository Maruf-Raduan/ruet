"""Picks the rule in force, following City Notice 1. Plain code, no LLM.

1. Only the five banks and the City Banking Office can issue rules.
2. A bank's rules cover only its own accounts.
3. A circular wins over a manual, then the later effective date wins.
4. Nothing applies before its effective date.
"""

from dataclasses import dataclass
from datetime import date

from app.rules.schemas import Extraction, Rule, Topic, UsualActivity

BANKS = frozenset({"BCB", "DOEL", "NEON", "OHB", "SKY"})
CITY_OFFICE = "CITY"


@dataclass(frozen=True)
class RuleDocument:
    document_id: str
    issuer: str
    title: str
    effective: date
    replaces: str | None
    extraction: Extraction


@dataclass(frozen=True)
class RuleInForce:
    document_id: str
    rule: Rule

    @property
    def basis(self) -> str:
        return self.rule.basis or self.document_id


class RuleBook:
    """The documents of one run on one day."""

    def __init__(self, documents: list[RuleDocument], today: date) -> None:
        self._today = today
        valid = [
            document
            for document in documents
            if document.issuer in BANKS | {CITY_OFFICE} and document.effective <= today
        ]
        # Only a document of the same issuer can replace another.
        replaced = {(document.issuer, document.replaces) for document in valid}
        self._documents = [
            document
            for document in valid
            if (document.issuer, document.document_id) not in replaced
        ]
        self._replaced_sections = {
            (document.issuer, part.document_id, part.section)
            for document in self._documents
            for part in document.extraction.replaced_sections
        }

    def rules(self, bank: str, topic: Topic) -> list[RuleInForce]:
        """Every rule on a topic from the one document that wins, in the order of amounts."""
        candidates = [
            (document, rules)
            for document in self._documents
            if document.issuer == bank and (rules := self._live_rules(document, topic))
        ]
        if not candidates:
            return []
        document, rules = max(candidates, key=lambda item: _rank(item[0]))
        rules.sort(key=lambda rule: rule.amount_above or 0)
        return [RuleInForce(document.document_id, rule) for rule in rules]

    def rule_for(self, bank: str, topic: Topic, amount: int) -> RuleInForce | None:
        for found in self.rules(bank, topic):
            above, up_to = found.rule.amount_above, found.rule.amount_up_to
            if (above is None or amount > above) and (up_to is None or amount <= up_to):
                return found
        return None

    def usual_activity(self, bank: str, account_type: str) -> UsualActivity | None:
        """The figures in force. A newer document may change only one of them."""
        candidates = [
            (document, row)
            for document in self._documents
            if document.issuer == bank
            for row in document.extraction.usual_activity
            if row.account_type.upper() == account_type.upper() and self._is_valid(row)
        ]
        if not candidates:
            return None
        rows = [row for _, row in sorted(candidates, key=lambda item: _rank(item[0]), reverse=True)]
        return UsualActivity(
            account_type=rows[0].account_type,
            monthly_in=next((row.monthly_in for row in rows if row.monthly_in), None),
            largest_payment=next(
                (row.largest_payment for row in rows if row.largest_payment), None
            ),
            valid_until=rows[0].valid_until,
            conditions=rows[0].conditions,
        )

    def _is_valid(self, item: Rule | UsualActivity) -> bool:
        return item.valid_until is None or item.valid_until >= self._today

    def _live_rules(self, document: RuleDocument, topic: Topic) -> list[Rule]:
        return [
            rule
            for rule in document.extraction.rules
            if rule.topic is topic
            and self._is_valid(rule)
            and not any(
                (document.issuer, document.document_id, part) in self._replaced_sections
                for part in _section_and_parents(rule.section)
            )
        ]


def _rank(document: RuleDocument) -> tuple[bool, date]:
    return document.extraction.kind == "CIRCULAR", document.effective


def _section_and_parents(section: str) -> list[str]:
    """1.2.3 is also a part of 1.2 and of 1."""
    parts = section.strip().strip(".").split(".")
    return [".".join(parts[:length]) for length in range(1, len(parts) + 1)]
