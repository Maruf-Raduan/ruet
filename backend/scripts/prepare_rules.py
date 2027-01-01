"""Read all bank documents into the database, then compare the rules with a reading by hand.

docker compose exec app python -m scripts.prepare_rules
Add document ids to read those again, for example after a change of the prompt.
"""

import asyncio
import sys
from datetime import date
from typing import Any

from sqlalchemy import func, select

from app.city.client import CityClient
from app.config import Settings
from app.db import create_engine, create_sessions, create_tables
from app.llm.client import create_llm
from app.models import LlmCall
from app.rules.extract import find_problems
from app.rules.library import documents_of_run, load_rule_book, prepare_library
from app.rules.schemas import Extraction, Topic

CITY_DATE = date(2027, 1, 1)
TRACE, CHECK, STATEMENT, POLICE = "TRACE", "ACCOUNT_CHECK", "CALLER_STATEMENT", "POLICE_REPORT"

# The tables of docs/CITY_NOTES.md. Used only for this comparison, never by the service.
BY_HAND: dict[tuple[str, Topic], list[dict[str, Any]]] = {
    ("BCB", Topic.FREEZE): [
        {"basis": "BC-M04", "evidence": {TRACE}, "approval_above": 100_000, "may_split": False}
    ],
    ("DOEL", Topic.FREEZE): [
        {"basis": "DW-C11", "evidence": {TRACE}, "max_per_request": 50_000, "may_split": True}
    ],
    ("NEON", Topic.FREEZE): [
        {"basis": "NB-M03", "evidence": {TRACE}, "amount_up_to": 25_000},
        {"basis": "NB-M03", "evidence": {TRACE, POLICE}, "amount_above": 25_000},
    ],
    ("NEON", Topic.TEMPORARY_FREEZE): [
        {"basis": "NB-C14", "evidence": {TRACE, STATEMENT}, "minutes": 30, "renewable": True}
    ],
    ("NEON", Topic.CONFIRM): [
        {"basis": "NB-C14", "evidence": {TRACE}, "amount_up_to": 25_000},
        {"basis": "NB-C14", "evidence": {TRACE, POLICE}, "amount_above": 25_000},
    ],
    ("OHB", Topic.FREEZE): [{"basis": "OH-M05", "evidence": {TRACE, CHECK}}],
    ("OHB", Topic.CHANNEL): [
        {"channel": "NIGHT", "channel_from": "23:30", "channel_until": "06:00"}
    ],
    ("SKY", Topic.FREEZE): [{"basis": "SK-M01", "evidence": {TRACE, STATEMENT}}],
    ("BCB", Topic.RELEASE): [{"evidence": {CHECK, TRACE}}],
    ("DOEL", Topic.RELEASE): [{"evidence": {CHECK, STATEMENT}}],
    ("NEON", Topic.RELEASE): [{"evidence": {CHECK, STATEMENT}}],
    ("OHB", Topic.RELEASE): [{"evidence": {CHECK, TRACE}}],
    ("SKY", Topic.RELEASE): [{"evidence": {CHECK, STATEMENT}}],
}
COMPARED = ["evidence", "amount_above", "amount_up_to", "max_per_request", "may_split",
            "approval_above", "minutes", "renewable", "channel", "channel_from",
            "channel_until"]  # fmt: skip


async def main() -> None:
    settings = Settings()
    engine = create_engine(settings.database_url)
    await create_tables(engine)
    sessions = create_sessions(engine)
    city = CityClient(settings.city_url, settings.city_key.get_secret_value())
    llm = create_llm(settings, sessions)
    failed = await prepare_library(sessions, city, llm, frozenset(sys.argv[1:]))
    print("Could not be read:", failed or "none")

    rows = await documents_of_run(sessions, None)
    print(f"{len(rows)} documents stored")
    for row in sorted(rows, key=lambda row: row.document_id):
        extraction = Extraction.model_validate(row.extraction)
        if extraction.rules or extraction.usual_activity or extraction.replaced_sections:
            topics = [f"{rule.topic}:{rule.section}" for rule in extraction.rules]
            parts = [f"{p.document_id} s{p.section}" for p in extraction.replaced_sections]
            activity = len(extraction.usual_activity)
            print(f"  {row.document_id} ({row.issuer}, {extraction.kind}) {topics} "
                  f"activity rows {activity} replaces parts {parts}")  # fmt: skip
        for problem in find_problems(row, extraction):
            print("  PROBLEM", problem)

    book = await load_rule_book(sessions, None, CITY_DATE)
    differences = 0
    for bank in ("BCB", "DOEL", "NEON", "OHB", "SKY"):
        for topic in Topic:
            found = book.rules(bank, topic)
            expected = BY_HAND.get((bank, topic), [])
            if len(found) != len(expected):
                differences += 1
                print(f"DIFFERENT {bank} {topic}: {len(found)} rules, by hand {len(expected)}")
            for rule, wanted in zip(found, expected, strict=False):
                values: dict[str, Any] = rule.rule.model_dump(mode="json")
                values["evidence"] = set(values["evidence"])
                if "basis" in wanted and rule.basis != wanted["basis"]:
                    differences += 1
                    print(
                        f"DIFFERENT {bank} {topic} basis: {rule.basis}, by hand {wanted['basis']}"
                    )
                for field in COMPARED:
                    default = set() if field == "evidence" else None
                    if values[field] != wanted.get(field, default):
                        differences += 1
                        print(f"DIFFERENT {bank} {topic} {field}: {values[field]}, "
                              f"by hand {wanted.get(field, default)}")  # fmt: skip
    print("Differences from the reading by hand:", differences)
    print("FC-02 issuer accepted:", any(d.document_id == "FC-02" for d in book._documents))

    async with sessions() as session:
        cost = await session.scalar(
            select(func.sum(LlmCall.cost_usd)).where(LlmCall.purpose.startswith("document_"))
        )
    print(f"LLM cost of all document reading so far: ${cost}")
    await city.close()
    await engine.dispose()


asyncio.run(main())
