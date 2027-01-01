"""Made-up cases for the portal's tests and for looking at the pages. Never part of the app.

To fill a database of its own: uv run python -m tests.portal_cases <database url>
"""

import asyncio
import sys
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

from app.db import Sessions, create_engine, create_sessions, create_tables
from app.models import (
    AccountNode,
    Action,
    BankConnection,
    Case,
    CaseLink,
    Decision,
    Document,
    Freeze,
    InboxEvent,
    LlmCall,
    Message,
    Run,
    Statement,
    Step,
    TransferEdge,
)

START = datetime.fromisoformat("2027-01-01T23:00:00+06:00")


def at(minute: int) -> datetime:
    return START + timedelta(minutes=minute)


@dataclass
class Made:
    run_id: int
    theft: int
    linked: int
    neon_decision: int


def signal(name: str, weight: int, reason: str, *evidence: str) -> dict[str, Any]:
    return {"name": name, "weight": weight, "reason": reason, "evidence": list(evidence)}


async def add_cases(sessions: Sessions) -> Made:
    """A BCB customer loses 60,000 Tk. It goes to NEON, then on to DOEL, SKY (not connected),
    cash and an account that SKY hides. A second victim paid the same NEON account."""
    async with sessions.begin() as session:
        run = Run(city_url="http://city", city_run_id="R-1", status="RUNNING", starts_at=at(0),
                  ends_at=at(180), seconds_per_minute=9)  # fmt: skip
        session.add(run)
        await session.flush()
        ids = {"run_id": run.id}
        for bank in ("BCB", "NEON", "DOEL", "OHB"):
            session.add(BankConnection(**ids, bank=bank, name=bank))

        def event(n: int, minute: int, kind: str, **payload: Any) -> InboxEvent:
            return InboxEvent(**ids, n=n, kind=kind, city_time=at(minute), payload=payload,
                              payload_hash=str(n), status="DONE",
                              received_at=datetime.now(UTC))  # fmt: skip

        events = [
            event(1, 4, "MESSAGE", bank="BCB", id="M-1"),
            event(2, 10, "ACTION_RESULT", action_id="A-1"),
            event(3, 22, "MESSAGE", bank="OHB", id="M-2"),
        ]
        session.add_all(events)

        for name, bank, owner, kind, balance in (
            ("BC-1001", "BCB", "Victim Rahim", "PERSONAL", 4_200),
            ("NB-2002", "NEON", "Receiver Karim", "STUDENT", 21_500),
            ("DW-3003", "DOEL", "Seller Jamal", "WALLET", 9_900),
            ("OH-5005", "OHB", "Second Victim", "PERSONAL", 800),
        ):
            details = {"owner": owner, "type": kind, "balance": balance, "view": "FULL"}
            if name == "NB-2002":
                details["freezes"] = [{"amount": 23_000, "status": "ACTIVE"},
                                      {"amount": 500, "status": "LAPSED"}]  # fmt: skip
            session.add(AccountNode(**ids, account_id=name, bank=bank, details=details))
        session.add(AccountNode(**ids, account_id="SK-4004", bank="SKY",
                                details={"type": "PERSONAL", "view": "LIMITED"}))  # fmt: skip

        def edge(
            ref: str, minute: int, amount: int, source: str, source_bank: str,
            target: str | None, target_bank: str, memo: str | None = None,
        ) -> None:  # fmt: skip
            session.add(TransferEdge(
                **ids, ref=ref, at=at(minute), amount=amount, from_account=source,
                from_bank=source_bank, to_account=target, to_bank=target_bank, memo=memo,
            ))  # fmt: skip

        edge("TX-1", 1, 60_000, "BC-1001", "BCB", "NB-2002", "NEON", "memo of the first payment")
        edge("TX-2", 5, 15_000, "NB-2002", "NEON", "DW-3003", "DOEL", "memo between others")
        edge("TX-3", 6, 12_000, "NB-2002", "NEON", "SK-4004", "SKY")
        edge("TX-4", 7, 10_000, "NB-2002", "NEON", "CASH", "CASH")
        edge("TX-5", 9, 5_000, "SK-4004", "SKY", None, "SKY")
        edge("TX-6", 8, 150, "NB-2002", "NEON", "CASH", "CASH")  # Small, so its own money
        edge("TX-9", 20, 8_000, "OH-5005", "OHB", "NB-2002", "NEON", "memo of the second victim")

        def trail_part(bank: str, hops: int, arrived: int, left: int, ref: str) -> dict[str, Any]:
            return {"bank": bank, "hops": hops, "arrived": arrived, "left": left,
                    "remains": arrived - left, "evidence": [ref]}  # fmt: skip

        theft = Case(
            **ids, city_case_id="C-1", kind="THEFT", status="OPEN", lane="message:M-1",
            bank="BCB", customer_id="CU-1", reported_refs=["TX-1"], is_urgent=True, is_unsure=True,
            opened_at=at(4),
            trail={
                "source": "BC-1001", "stolen": 60_000, "cash_out": 10_000, "lost_sight": 5_000,
                "returned": 0, "assumption": "Small payments come out of the account's own money.",
                "accounts": {
                    "NB-2002": trail_part("NEON", 1, 60_000, 37_000, "TX-1"),
                    "DW-3003": trail_part("DOEL", 2, 15_000, 0, "TX-2"),
                    "SK-4004": trail_part("SKY", 2, 12_000, 5_000, "TX-3"),
                },
            },
        )  # fmt: skip
        linked = Case(
            **ids, city_case_id="C-2", kind="THEFT", status="CLOSED", lane="message:M-2",
            bank="OHB", customer_id="CU-2", reported_refs=["TX-9"], opened_at=at(22),
            closed_at=at(24), outcome="LOST", message_to_caller="We are sorry, the money left.",
            report_to_bank="Full report on NB-2002 and OH-5005",
            trail={
                "source": "OH-5005", "stolen": 8_000, "cash_out": 8_000, "lost_sight": 0,
                "returned": 0, "assumption": "Same.",
                "accounts": {"NB-2002": trail_part("NEON", 1, 8_000, 8_000, "TX-9")},
            },
        )  # fmt: skip
        session.add_all([theft, linked])
        await session.flush()
        for one, two in ((theft, linked), (linked, theft)):
            session.add(CaseLink(**ids, case_id=one.id, other_case_id=two.id, account_id="NB-2002"))
        of = {**ids, "case_id": theft.id}

        session.add_all([
            Message(
                **of, message_id="M-1", bank="BCB", text="আমার টাকা নিয়ে গেছে, call 01711-234567",
                customer={"id": "CU-1", "name": "Victim Rahim", "phone": "01711234567",
                          "accounts": ["BC-1001"]},
                understanding={"summary": "The caller gave a code to a fake bank officer and lost "
                               "60,000 Tk"},
                files=[{"id": "F-1", "name": "screenshot.pdf"}], city_time=at(4),
            ),
            Message(
                **ids, case_id=linked.id, message_id="M-2", bank="OHB", text="second victim text",
                customer={"id": "CU-2", "name": "Second Victim", "accounts": ["OH-5005"]},
                understanding={"summary": "Second victim story"}, files=[], city_time=at(22),
            ),
            Statement(
                **of, event_id=events[1].id, info="HOW_IT_HAPPENED", status="AVAILABLE",
                evidence_id="ST-1", text="They said my account would be closed",
                reading={"summary": "The caller repeats the story"}, files=[], city_time=at(10),
            ),
        ])  # fmt: skip

        def action(key: str, minute: int, kind: str, request: dict[str, Any],
                   result: dict[str, Any] | None, status: str = "DONE") -> None:  # fmt: skip
            session.add(Action(
                **of, type=kind, purpose=key, account_id=request.get("account_id"),
                idempotency_key=key, status=status, city_action_id=key, request=request,
                result=result, planned_at=at(minute), ready_at=at(minute + 6),
            ))  # fmt: skip

        action("A-1", 4, "ASK_CALLER", {"info": "HOW_IT_HAPPENED", "message_id": "M-1"},
               {"status": "AVAILABLE", "text": "private answer"})  # fmt: skip
        action("A-2", 5, "REQUEST_FREEZE", {"account_id": "NB-2002", "amount": 23_000,
               "basis": "NB-C14", "evidence": ["TX-1"]}, {"status": "ACCEPTED"})  # fmt: skip
        action("A-3", 6, "REQUEST_FREEZE", {"account_id": "DW-3003", "amount": 15_000,
               "basis": "DW-C11", "evidence": ["TX-2"]}, {"status": "ACCEPTED"})  # fmt: skip
        action("A-4", 7, "SEND_CODE", {"account_id": "NB-2002"}, {"code": "998877"})
        action("A-5", 12, "CONFIRM_FREEZE", {"freeze_id": "FZ-1", "basis": "NB-C14",
               "evidence": ["TX-1"]},
               {"status": "REJECTED", "reason": "POLICE_REPORT_REQUIRED"})  # fmt: skip
        action("A-6", 14, "ASK_CALLER", {"info": "POLICE_REPORT", "message_id": "M-1"}, None,
               "RUNNING")  # fmt: skip

        session.add_all([
            Freeze(**of, freeze_id="FZ-1", account_id="NB-2002", bank="NEON", amount=23_000,
                   kind="TEMPORARY", status="ACTIVE", basis="NB-C14", evidence=["TX-1"],
                   made_at=at(11), expires_at=at(30)),
            Freeze(**of, freeze_id="FZ-2", account_id="DW-3003", bank="DOEL", amount=15_000,
                   kind="PERMANENT", status="ACTIVE", basis="DW-C11", evidence=["TX-2"],
                   made_at=at(12)),
        ])  # fmt: skip

        neon = Decision(
            **of, subject="NB-2002", decision="FREEZE", score=50, band="MEDIUM", city_time=at(5),
            reason="The caller describes a trick. 62% of 60000 Tk left within an hour of arriving",
            signals=[
                signal("STORY_OF_THEFT", 25, "The caller describes a trick", "M-1"),
                signal("STORY_CHANGED", -20, "The caller changed the story: victim secret"),
                signal("LEFT_QUICKLY", 25, "62% of 60000 Tk left within an hour of arriving",
                       "TX-1"),
                signal("OTHER_VICTIMS", 20,
                       "Stolen money of 1 other reported case(s) reached it", "TX-9"),
            ],
            model_view={"view": "SAME", "shift": 0, "reasons": ["Model quotes the victim"],
                        "doubts": ["Model doubts the victim"], "code_band": "MEDIUM"},
            documents=["NB-C14"], evidence=["TX-1"], doubts=["Model doubts the victim"],
            alternatives=["A permanent freeze: the evidence is not clear enough"],
        )  # fmt: skip
        session.add_all([
            neon,
            Decision(
                **of, subject="DW-3003", decision="FREEZE", score=70, band="HIGH", city_time=at(6),
                reason="DOEL private reasoning",
                signals=[signal("QUIET_BEFORE", 10, "DOEL private reasoning", "DW-3003")],
                documents=["DW-C11"], evidence=["TX-2"], doubts=[], alternatives=[],
            ),
            Decision(
                **of, subject="CASE", decision="WAITING", city_time=at(13),
                reason="Judged on Receiver Karim and Seller Jamal", signals=[], documents=[],
                evidence=["TX-1"], doubts=["Doubt about Seller Jamal"], alternatives=[],
            ),
            Step(**of, module="trace", name="MONEY_TRACED", status="OK", city_time=at(4),
                 summary="Still there: NB-2002 23000 Tk",
                 detail={"accounts": {"NB-2002": {}, "DW-3003": {}, "SK-4004": {}}}),
            Step(**of, event_id=events[1].id, module="actions", name="ACTION_FINISHED",
                 status="FAILED", city_time=at(13),
                 summary="Make FZ-1 permanent: REJECTED, POLICE_REPORT_REQUIRED",
                 detail={"reason": "POLICE_REPORT_REQUIRED"}),
        ])  # fmt: skip
        for purpose, model, usd, status in (
            ("read_message", "claude-haiku-5-5", "0.0012", "OK"),
            ("judge_account", "claude-sonnet-5-6", "0.0184", "OK"),
            ("judge_account", "claude-sonnet-5-6", "0", "UNAVAILABLE"),
        ):
            session.add(LlmCall(**of, purpose=purpose, provider="anthropic", model=model,
                                status=status, cost_usd=Decimal(usd), latency_ms=900))  # fmt: skip

        rule = {"topic": "TEMPORARY_FREEZE", "section": "1", "amount_above": 25_000,
                "amount_up_to": None, "evidence": ["TRACE", "CALLER_STATEMENT"], "basis": "NB-C14",
                "passage": "A temporary freeze lasts 30 minutes.",
                "conditions": "Until the police report arrives.", "max_per_request": None,
                "may_split": None, "approval_above": None, "minutes": 30, "renewable": True,
                "channel": None, "channel_from": None, "channel_until": None,
                "valid_until": None}  # fmt: skip
        for name, issuer, title, rules in (
            ("NB-C14", "NEON", "Temporary freezes", [rule]),
            ("DW-C11", "DOEL", "Freeze limits", []),
            ("CN-01", "CITY", "Which rule applies", []),
        ):
            session.add(Document(
                document_id=name, issuer=issuer, title=title, issued=date(2026, 6, 1),
                effective=date(2026, 7, 1), text=f"Test text of {name}.", content_hash=name,
                extraction={"kind": "CIRCULAR", "summary": f"Test document {name}.",
                            "rules": rules, "usual_activity": [], "replaced_sections": []},
            ))  # fmt: skip
        await session.flush()
        return Made(run.id, theft.id, linked.id, neon.id)


async def _main(url: str) -> None:
    engine = create_engine(url)
    await create_tables(engine)
    print(await add_cases(create_sessions(engine)))
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(_main(sys.argv[1]))
