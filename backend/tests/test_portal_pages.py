"""Admin lists, documents and notices, on rows that the tests make up."""

from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from app.db import Sessions
from app.models import Case, Document, InboxEvent, LlmCall, Run, Step
from tests.portal_helpers import seeded_app, signed_in

NOW = datetime(2027, 1, 1, 17, 0, tzinfo=UTC)


async def add_run_with_case(sessions: Sessions, city_run_id: str) -> tuple[int, int]:
    async with sessions.begin() as session:
        run = Run(city_url="http://city", city_run_id=city_run_id, starts_at=NOW)
        session.add(run)
        await session.flush()
        case = Case(run_id=run.id, city_case_id="C-1", kind="THEFT", lane="message:M-1",
                    bank="NEON", customer_id="C", opened_at=NOW)  # fmt: skip
        event = InboxEvent(
            run_id=run.id, n=1, kind="MESSAGE", city_time=NOW, payload={"bank": "NEON"},
            payload_hash="x",
        )  # fmt: skip
        session.add_all([case, event])
        await session.flush()
        for status, summary in (("OK", "went well"), ("FAILED", "went wrong")):
            session.add(
                Step(
                    run_id=run.id, case_id=case.id, event_id=event.id, module="m", name="N",
                    status=status, summary=summary, detail={}, city_time=NOW,
                )
            )  # fmt: skip
        for case_id, status, usd in (
            (case.id, "OK", "0.01"), (case.id, "UNAVAILABLE", "0"), (None, "OK", "0.5"),
        ):  # fmt: skip
            session.add(
                LlmCall(
                    run_id=run.id, case_id=case_id, purpose="p", provider="anthropic", model="m",
                    status=status, cost_usd=Decimal(usd), latency_ms=5,
                )
            )  # fmt: skip
        return run.id, case.id


async def test_activity_failures_and_costs_per_run(sessions: Sessions) -> None:
    first, case_id = await add_run_with_case(sessions, "R-1")
    await add_run_with_case(sessions, "R-1")  # The same city id, another run of ours
    admin = await signed_in(await seeded_app(sessions), "admin")

    activity = (await admin.get(f"/api/admin/activity?run={first}")).json()
    assert [(row["summary"], row["bank"]) for row in activity] == [
        ("went wrong", "NEON"), ("went well", "NEON"),
    ]  # fmt: skip
    assert len((await admin.get("/api/admin/activity")).json()) == 4

    failures = (await admin.get(f"/api/admin/failures?run={first}")).json()
    assert [row["summary"] for row in failures["steps"]] == ["went wrong"]
    assert [row["status"] for row in failures["llm_calls"]] == ["UNAVAILABLE"]

    costs = (await admin.get(f"/api/admin/costs?run={first}")).json()
    assert Decimal(costs["total_usd"]) == Decimal("0.51")
    assert Decimal(costs["outside_cases_usd"]) == Decimal("0.5")
    assert (costs["calls"], costs["failed_calls"]) == (3, 1)
    assert [(row["case_id"], row["calls"]) for row in costs["by_case"]] == [(case_id, 2)]
    everything = (await admin.get("/api/admin/costs")).json()
    assert Decimal(everything["total_usd"]) == Decimal("1.02")


async def test_empty_lists(sessions: Sessions) -> None:
    admin = await signed_in(await seeded_app(sessions), "admin")
    assert (await admin.get("/api/admin/activity")).json() == []
    assert Decimal((await admin.get("/api/admin/costs")).json()["total_usd"]) == 0


def document(document_id: str, issuer: str, **extra: Any) -> Document:
    return Document(
        document_id=document_id, issuer=issuer, title=document_id, issued=date(2026, 1, 1),
        text="text", content_hash="x",
        **{"effective": date(2026, 1, 1), "extraction": None, **extra},
    )  # fmt: skip


async def test_documents_show_own_and_public_ones_with_their_status(sessions: Sessions) -> None:
    run_id, _ = await add_run_with_case(sessions, "R-1")
    async with sessions.begin() as session:
        session.add_all([
            document("B-OLD", "BCB", pdf=b"%PDF-1"),
            document("B-NEW", "BCB", replaces="B-OLD"),
            document("B-LATER", "BCB", effective=date(2030, 1, 1)),
            document("FAKE", "SOMEONE", replaces="B-NEW"),
            document("N-1", "NEON"),
            document("B-RUN", "BCB", run_id=run_id, withdraws="B-LATER"),
        ])  # fmt: skip
    app = await seeded_app(sessions)
    bcb, neon = await signed_in(app, "bcb"), await signed_in(app, "neon")

    rows = (await bcb.get("/api/documents")).json()
    assert {row["document_id"]: row["status"] for row in rows} == {
        "B-OLD": "REPLACED", "B-NEW": "IN_FORCE", "B-LATER": "NOT_YET", "FAKE": "NO_AUTHORITY",
    }  # fmt: skip
    in_run = (await bcb.get(f"/api/documents?run={run_id}")).json()
    assert {row["document_id"] for row in in_run} == {"B-OLD", "B-NEW", "FAKE", "B-RUN"}

    old = next(row["id"] for row in rows if row["document_id"] == "B-OLD")
    assert (await bcb.get(f"/api/documents/{old}")).json()["has_pdf"] is True
    assert (await bcb.get(f"/api/documents/{old}/file")).content == b"%PDF-1"
    assert (await neon.get(f"/api/documents/{old}")).status_code == 404
    assert (await neon.get(f"/api/documents/{old}/file")).status_code == 404


async def test_notices_belong_to_one_bank(sessions: Sessions) -> None:
    app = await seeded_app(sessions)
    bcb, neon = await signed_in(app, "bcb"), await signed_in(app, "neon")
    made = (await bcb.post("/api/notices", json={"title": "Hours", "body": "9 to 5"})).json()
    path = f"/api/notices/{made['id']}"

    assert (await neon.get("/api/notices")).json() == []
    assert (await neon.put(path, json={"title": "x", "body": "x"})).status_code == 404
    assert (await neon.delete(path)).status_code == 404

    changed = await bcb.put(path, json={"title": "Hours", "body": "9 to 6"})
    assert changed.json()["body"] == "9 to 6"
    assert [row["body"] for row in (await bcb.get("/api/notices")).json()] == ["9 to 6"]
    assert (await bcb.post("/api/notices", json={"title": " ", "body": "x"})).status_code == 422
    assert (await bcb.delete(path)).status_code == 204
    assert (await bcb.get("/api/notices")).json() == []
    assert (await bcb.delete(path)).status_code == 404
