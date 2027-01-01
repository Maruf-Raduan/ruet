"""The access rules: the pure functions, then every route of the real app."""

import re

import pytest
from fastapi.routing import APIRoute

from app.db import Sessions
from app.portal import admin, auth, cases, corrections, documents, notices, runs
from app.portal.access import SHARED_FIELDS, Viewer, may_read_document, visible_case
from app.portal.models import BankStatus, Role
from app.rules.select import BANKS
from tests.portal_helpers import browser, seeded_app, set_bank_status, signed_in

ADMIN = Viewer(1, "a@x", "A", Role.ADMIN)
BCB = Viewer(2, "b@x", "B", Role.OFFICER, 1, "BCB", "APPROVED")
NEON = Viewer(3, "n@x", "N", Role.OFFICER, 2, "NEON", "APPROVED")
DOEL = Viewer(4, "d@x", "D", Role.OFFICER, 3, "DOEL", "APPROVED")

CASE = {
    "accounts": [
        {"account_id": "BC-1", "bank": "BCB", "owner": "Victim Name", "balance": 10},
        {"account_id": "NB-1", "bank": "NEON", "owner": "Receiver Name", "balance": 20},
    ],
    "transfers": [
        {"ref": "TX-1", "at": "t1", "amount": 500, "from_account": "BC-1", "from_bank": "BCB",
         "to_account": "NB-1", "to_bank": "NEON", "memo": "first memo"},
        {"ref": "TX-2", "at": "t2", "amount": 300, "from_account": "NB-1", "from_bank": "NEON",
         "to_account": "OH-1", "to_bank": "OHB", "memo": "second memo"},
    ],
    "freezes": [
        {"account_id": "NB-1", "bank": "NEON", "amount": 200, "status": "ACTIVE",
         "reason": "private reason"},
    ],
    "messages": [{"bank": "BCB", "text": "private message"}],
    "decisions": [{"bank": "NEON", "reasons": ["private view"]}],
    "steps": [{"bank": "BCB", "summary": "private step"}],
}  # fmt: skip


def test_a_bank_without_a_customer_or_account_in_the_case_sees_nothing() -> None:
    assert visible_case(DOEL, CASE) is None


def test_the_other_side_is_cut_to_account_amount_time_and_freeze_status() -> None:
    seen = visible_case(BCB, CASE)
    assert seen is not None
    own, other = seen["accounts"]
    assert own["owner"] == "Victim Name"
    assert other == {"account_id": "NB-1", "bank": "NEON", "own": False}
    assert seen["transfers"][0]["memo"] == "first memo"
    assert "memo" not in seen["transfers"][1]
    assert seen["freezes"] == [
        {"account_id": "NB-1", "bank": "NEON", "amount": 200, "status": "ACTIVE", "own": False}
    ]
    assert len(seen["messages"]) == 1
    assert seen["decisions"] == []


def test_the_receiving_bank_never_sees_the_victims_details() -> None:
    text = str(visible_case(NEON, CASE))
    for secret in ("Victim Name", "private message", "private step"):
        assert secret not in text
    assert "private reason" in text


def test_the_admin_sees_everything() -> None:
    seen = visible_case(ADMIN, CASE)
    assert seen is not None
    assert {kind: len(items) for kind, items in seen.items()} == {
        kind: len(items) for kind, items in CASE.items()
    }


def test_a_new_field_stays_hidden_until_it_is_allowed() -> None:
    case = {"accounts": [*CASE["accounts"], {"account_id": "NB-2", "bank": "NEON", "new": "x"}]}
    seen = visible_case(BCB, case)
    assert seen is not None and "new" not in seen["accounts"][2]


def test_every_kind_has_an_allow_list() -> None:
    assert set(CASE) == set(SHARED_FIELDS)
    with pytest.raises(KeyError):
        visible_case(BCB, {"accounts": CASE["accounts"], "something_new": []})


def test_an_item_without_a_bank_is_nobodys_own() -> None:
    nobody = Viewer(9, "x@x", "X", Role.OFFICER)
    assert visible_case(nobody, {"steps": [{"summary": "x"}]}) is None
    assert (
        visible_case(BCB, {"accounts": CASE["accounts"], "steps": [{"summary": "x"}]})["steps"]
        == []
    )


def test_internal_documents_stay_with_their_bank() -> None:
    assert may_read_document(BCB, "BCB", BANKS)
    assert may_read_document(BCB, "CITY", BANKS)
    assert not may_read_document(BCB, "NEON", BANKS)
    assert may_read_document(ADMIN, "NEON", BANKS)


# Every route. A new route is covered as soon as it is added to one of these routers.

DATA_ROUTES = [
    (method, re.sub(r"{\w+}", "1", route.path))
    for module in (admin, runs, cases, corrections, documents, notices)
    for route in module.router.routes
    if isinstance(route, APIRoute)
    for method in route.methods
]
ADMIN_ROUTES = [(method, path) for method, path in DATA_ROUTES if "/admin/" in path]
BODY = {"title": "t", "body": "b", "reason": "a reason"}


async def test_data_routes_need_a_sign_in(sessions: Sessions) -> None:
    client = browser(await seeded_app(sessions))
    for method, path in DATA_ROUTES:
        answer = await client.request(method, path, json=BODY)
        assert answer.status_code == 401, (method, path)


@pytest.mark.parametrize("status", [BankStatus.PENDING, BankStatus.SUSPENDED])
async def test_officers_of_an_unapproved_bank_get_403_everywhere(
    sessions: Sessions, status: BankStatus
) -> None:
    client = await signed_in(await seeded_app(sessions), "bcb")
    assert (await client.get("/api/runs")).status_code == 200
    await set_bank_status(sessions, "BCB", status)  # Works at once, without a new sign-in
    for method, path in DATA_ROUTES:
        answer = await client.request(method, path, json=BODY)
        assert answer.status_code == 403, (method, path)
    assert (await client.get("/api/auth/me")).json()["bank_status"] == status


async def test_an_officer_gets_no_admin_route(sessions: Sessions) -> None:
    client = await signed_in(await seeded_app(sessions), "bcb")
    assert ADMIN_ROUTES
    for method, path in ADMIN_ROUTES:
        assert (await client.request(method, path)).status_code == 403, (method, path)


async def test_every_portal_route_is_covered_by_these_tests(sessions: Sessions) -> None:
    app = await seeded_app(sessions)
    covered = {
        route.path
        for module in (auth, admin, runs, cases, corrections, documents, notices)
        for route in module.router.routes
        if isinstance(route, APIRoute)
    }
    assert set(app.openapi()["paths"]) == covered
