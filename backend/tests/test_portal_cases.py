"""What each bank sees of a case that touches several banks."""

from typing import Any

import httpx
import pytest

from app.db import Sessions
from app.models import Case
from app.portal.corrections import similar_corrections
from app.portal.models import BankStatus
from tests.portal_cases import Made, add_cases, at
from tests.portal_helpers import PASSWORD, browser, seeded_app, set_bank_status, signed_in
from tests.test_cases import World

# Planted in the fixtures. None of it may reach the named bank in any answer.
VICTIM_SIDE = ["Victim Rahim", "CU-1", "fake bank officer", "account would be closed", "আমার",
               "screenshot.pdf", "victim secret", "quotes the victim", "doubts the victim",
               "describes a trick", "private answer"]  # fmt: skip
NEON_SIDE = ["Receiver Karim", "STUDENT", "21500", "21,500", "left within an hour", "NB-C14"]
DOEL_SIDE = ["Seller Jamal", "WALLET", "9900", "DOEL private", "DW-C11", "memo between others"]
NOBODY = ["998877", "01711", "rests_on", "private answer"]


class Portal:
    def __init__(self, app: Any, sessions: Sessions, made: Made) -> None:
        self.app, self.sessions, self.made = app, sessions, made

    async def officer(self, bank: str) -> httpx.AsyncClient:
        """BCB and NEON come from the settings. Any other bank signs up and is approved."""
        if bank in ("BCB", "NEON"):
            return await signed_in(self.app, bank.lower())
        client = browser(self.app)
        form = {"bank": bank, "name": "O", "email": f"{bank}@test.local", "password": PASSWORD}
        assert (await client.post("/api/auth/signup", json=form)).status_code == 201
        await set_bank_status(self.sessions, bank, BankStatus.APPROVED)
        return client

    async def everything(self, client: httpx.AsyncClient) -> str:
        """Every answer about cases that this person can get."""
        paths = ["/api/cases", "/api/freezes", "/api/runs"]
        for case in (self.made.theft, self.made.linked):
            paths += [f"/api/cases/{case}", f"/api/cases/{case}/money-map"]
        return "\n".join([(await client.get(path)).text for path in paths])


@pytest.fixture
async def portal(sessions: Sessions) -> Portal:
    return Portal(await seeded_app(sessions), sessions, await add_cases(sessions))


@pytest.mark.parametrize(
    ("bank", "hidden", "own"),
    [
        ("BCB", [*NEON_SIDE, *DOEL_SIDE, "Second Victim"], "Victim Rahim"),
        ("NEON", [*VICTIM_SIDE, *DOEL_SIDE[:-1], "Second victim"], "Receiver Karim"),
        ("DOEL", [*VICTIM_SIDE, *NEON_SIDE, "Second Victim"], "Seller Jamal"),
    ],
)
async def test_no_answer_holds_another_banks_details(
    portal: Portal, bank: str, hidden: list[str], own: str
) -> None:
    text = await portal.everything(await portal.officer(bank))
    assert own in text
    leaked = [secret for secret in [*hidden, *NOBODY] if secret in text]
    assert leaked == []


async def test_codes_and_phones_are_hidden_from_the_admin_too(portal: Portal) -> None:
    text = await portal.everything(await signed_in(portal.app, "admin"))
    assert [secret for secret in NOBODY if secret in text] == []
    assert "Victim Rahim" in text and "Receiver Karim" in text


async def test_cases_of_other_banks_do_not_exist(portal: Portal) -> None:
    bcb, neon = await portal.officer("BCB"), await portal.officer("NEON")
    ids = {row["id"] for row in (await bcb.get("/api/cases")).json()}
    assert ids == {portal.made.theft}
    for path in (f"/api/cases/{portal.made.linked}", f"/api/cases/{portal.made.linked}/money-map"):
        assert (await bcb.get(path)).status_code == 404
        assert (await neon.get(path)).status_code == 200
    assert (await bcb.get("/api/cases/999")).status_code == 404
    # A link to a case that BCB can't open isn't mentioned.
    assert (await bcb.get(f"/api/cases/{portal.made.theft}")).json()["linked"] == []
    [link] = (await neon.get(f"/api/cases/{portal.made.theft}")).json()["linked"]
    assert (link["id"], link["account_id"]) == (portal.made.linked, "NB-2002")


async def test_a_request_to_lift_a_freeze_is_linked_to_the_theft(portal: Portal) -> None:
    made = portal.made
    async with portal.sessions.begin() as session:
        release = Case(run_id=made.run_id, city_case_id="C-3", kind="RELEASE", status="OPEN",
                       lane="message:M-3", bank="NEON", customer_id="CU-3", reported_refs=[],
                       account_id="NB-2002", opened_at=at(30))  # fmt: skip
        session.add(release)
        await session.flush()
        number = release.id
    neon, bcb = await portal.officer("NEON"), await portal.officer("BCB")
    linked = (await neon.get(f"/api/cases/{number}")).json()["linked"]
    assert {(one["id"], one["account_id"]) for one in linked} == {
        (made.theft, "NB-2002"), (made.linked, "NB-2002"),
    }  # fmt: skip
    linked = (await neon.get(f"/api/cases/{made.theft}")).json()["linked"]
    account = (await neon.get(f"/api/cases/{number}/money-map")).json()["accounts"][0]
    assert (account["role"], account["held"]) == ("FROZEN", 23_000)
    assert {(one["id"], one["kind"]) for one in linked} == {
        (made.linked, "THEFT"), (number, "RELEASE"),
    }  # fmt: skip
    assert (await bcb.get(f"/api/cases/{made.theft}")).json()["linked"] == []


async def test_case_numbers_flags_and_order(portal: Portal) -> None:
    neon = await portal.officer("NEON")
    first, second = (await neon.get(f"/api/cases?run={portal.made.run_id}")).json()
    assert [first["city_case_id"], second["city_case_id"]] == ["C-1", "C-2"]
    assert first["money"] == {
        "stolen": 60_000, "frozen": 15_000, "temporary": 23_000, "lost": 15_000, "returned": 0,
        "loose": 7_000,
    }  # fmt: skip
    assert set(first["flags"]) == {"ENDING_SOON", "MOVING", "FAILED", "UNSURE"}
    assert second["flags"] == []
    assert len((await neon.get("/api/cases?flag=MOVING")).json()) == 1
    assert len((await neon.get("/api/cases?status=CLOSED")).json()) == 1
    assert (await neon.get(f"/api/cases?run={portal.made.run_id + 1}")).json() == []
    # BCB may not see why NEON is unsure, or that NEON refused something.
    [row] = (await (await portal.officer("BCB")).get("/api/cases")).json()
    assert set(row["flags"]) == {"ENDING_SOON", "MOVING"}


async def test_money_map_shows_the_path_and_masks_what_is_hidden(portal: Portal) -> None:
    bcb = await portal.officer("BCB")
    answer = (await bcb.get(f"/api/cases/{portal.made.theft}/money-map")).json()
    assert [t["ref"] for t in answer["transfers"]] == ["TX-1", "TX-2", "TX-3", "TX-4", "TX-5"]
    assert answer["transfers"][4]["to_account"] is None
    accounts = {a["account_id"]: a for a in answer["accounts"]}
    assert not accounts["SK-4004"]["connected"] and accounts["NB-2002"]["connected"]
    assert accounts["BC-1001"]["role"] == "SOURCE"
    assert "balance" in accounts["BC-1001"] and "balance" not in accounts["NB-2002"]
    assert {f["account_id"]: f["amount"] for f in answer["freezes"]} == {
        "NB-2002": 23_000, "DW-3003": 15_000,
    }  # fmt: skip


async def test_a_decision_shows_its_document_passage_and_cuts_others_text(portal: Portal) -> None:
    path = f"/api/cases/{portal.made.theft}"
    neon = (await (await portal.officer("NEON")).get(path)).json()
    [decision] = neon["decisions"]
    assert decision["is_cut"] and "left within an hour" in decision["reason"]
    assert {s["name"] for s in decision["signals"]} == {"LEFT_QUICKLY", "OTHER_VICTIMS"}
    [document] = decision["documents"]
    assert document["passages"] == ["A temporary freeze lasts 30 minutes."]

    admin = (await (await signed_in(portal.app, "admin")).get(path)).json()
    full = next(d for d in admin["decisions"] if d["subject"] == "NB-2002")
    assert full["model_view"]["view"] == "SAME" and len(full["signals"]) == 4
    assert float(admin["llm_cost_usd"]) == pytest.approx(0.0196)


async def test_freezes_page(portal: Portal) -> None:
    rows = (await (await portal.officer("NEON")).get("/api/freezes")).json()
    assert [(r["freeze"]["account_id"], r["freeze"]["own"]) for r in rows] == [
        ("NB-2002", True), ("DW-3003", False),
    ]  # fmt: skip
    assert "basis" in rows[0]["freeze"] and "basis" not in rows[1]["freeze"]


async def test_corrections_only_on_own_decisions_and_found_for_similar_accounts(
    portal: Portal, sessions: Sessions
) -> None:
    path = f"/api/decisions/{portal.made.neon_decision}/corrections"
    form = {"reason": "This student collects club fees every January"}
    bcb, neon = await portal.officer("BCB"), await portal.officer("NEON")
    assert (await bcb.post(path, json=form)).status_code == 404
    assert (await neon.post("/api/decisions/999/corrections", json=form)).status_code == 404
    admin = await signed_in(portal.app, "admin")
    assert (await admin.post(path, json=form)).status_code == 403
    assert (await neon.post(path, json={"reason": " "})).status_code == 422
    assert (await neon.post(path, json=form)).status_code == 201

    [decision] = (await neon.get(f"/api/cases/{portal.made.theft}")).json()["decisions"]
    assert [c["reason"] for c in decision["corrections"]] == [form["reason"]]

    alike = {"STORY_OF_THEFT", "LEFT_QUICKLY", "OTHER_VICTIMS"}
    [found] = await similar_corrections(sessions, "NEON", alike)
    assert found["reason"] == form["reason"]
    assert await similar_corrections(sessions, "BCB", alike) == []
    assert await similar_corrections(sessions, "NEON", {"LONG_HISTORY"}) == []
    assert await similar_corrections(sessions, "NEON", alike, portal.made.theft) == []


async def test_a_case_made_by_the_real_case_logic(sessions: Sessions) -> None:
    world = World(sessions)
    await world.prepare()
    await world.report()
    await world.freeze_accepted()
    await world.tell_story()
    app = await seeded_app(sessions)
    bcb = await signed_in(app, "bcb")
    [row] = (await bcb.get("/api/cases")).json()
    assert (row["status"], row["outcome"]) == ("CLOSED", "RECOVERED")
    assert (row["money"]["stolen"], row["money"]["frozen"]) == (20_000, 20_000)
    case = (await bcb.get(f"/api/cases/{row['id']}")).json()
    times = [item["at"] for item in case["timeline"]]
    assert times == sorted(times) and case["timeline"][-1]["text"] == "Case closed"
    money_map = (await bcb.get(f"/api/cases/{row['id']}/money-map")).json()
    assert [t["ref"] for t in money_map["transfers"]] == ["TX-1"]
