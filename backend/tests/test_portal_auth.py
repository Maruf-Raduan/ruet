from fastapi import FastAPI
from sqlalchemy import select

from app.db import Sessions
from app.portal.config import PortalSettings
from app.portal.models import Bank, BankStatus, LoginSession, User
from app.portal.seed import seed_portal
from tests.portal_helpers import (
    FIRST,
    PASSWORD,
    browser,
    seeded_app,
    set_bank_status,
    signed_in,
)

DOEL = {"bank": "DOEL", "name": "Officer", "email": "doel@test.local", "password": PASSWORD}


async def test_sign_up_waits_for_the_admin(sessions: Sessions) -> None:
    app = await seeded_app(sessions)
    officer = browser(app)
    answer = await officer.post("/api/auth/signup", json=DOEL)
    assert (answer.status_code, answer.json()["bank_status"]) == (201, "PENDING")
    assert (await officer.get("/api/documents")).status_code == 403

    admin = await signed_in(app, "admin")
    banks = {bank["code"]: bank for bank in (await admin.get("/api/admin/banks")).json()}
    assert banks["DOEL"]["officers"] == [{"name": "Officer", "email": "doel@test.local"}]
    path = f"/api/admin/banks/{banks['DOEL']['id']}"
    assert (await admin.post(f"{path}/approve")).status_code == 204
    assert (await officer.get("/api/documents")).status_code == 200
    assert (await admin.post(f"{path}/suspend")).status_code == 204
    assert (await officer.get("/api/documents")).status_code == 403


async def test_nobody_can_join_a_registered_bank_by_signing_up(sessions: Sessions) -> None:
    app = await seeded_app(sessions)
    stranger = {**DOEL, "bank": "BCB", "email": "stranger@test.local"}
    answer = await browser(app).post("/api/auth/signup", json=stranger)
    assert answer.status_code == 409
    async with sessions() as session:
        assert await session.scalar(select(User).where(User.email == stranger["email"])) is None


async def test_sign_up_checks_its_fields(sessions: Sessions) -> None:
    client = browser(await seeded_app(sessions))
    for wrong in ({"bank": "XYZ"}, {"email": "no"}, {"password": "short"}, {"name": " "}):
        answer = await client.post("/api/auth/signup", json={**DOEL, **wrong})
        assert answer.status_code == 422, wrong
    taken = await client.post("/api/auth/signup", json={**DOEL, "email": "BCB@test.local"})
    assert taken.status_code == 409
    async with sessions() as session:
        assert await session.scalar(select(Bank).where(Bank.code == "DOEL")) is None


async def test_cookie_and_sign_out(sessions: Sessions) -> None:
    app = await seeded_app(sessions)
    client = browser(app)
    form = {"email": "bcb@test.local", "password": PASSWORD}
    answer = await client.post("/api/auth/login", json=form)
    cookie = answer.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie and "secure" not in cookie
    https = await browser(app).post(
        "/api/auth/login", json=form, headers={"X-Forwarded-Proto": "https"}
    )
    assert "secure" in https.headers["set-cookie"].lower()

    token = client.cookies["golden_hour_session"]
    async with sessions() as session:
        assert token not in list(await session.scalars(select(LoginSession.token_hash)))
    assert (await client.post("/api/auth/logout")).status_code == 204
    client.cookies.set("golden_hour_session", token)
    assert (await client.get("/api/auth/me")).status_code == 401


async def test_wrong_passwords_are_refused_and_then_slowed(sessions: Sessions) -> None:
    client = browser(await seeded_app(sessions))
    form = {"email": "slow@test.local", "password": "wrong"}
    codes = [(await client.post("/api/auth/login", json=form)).status_code for _ in range(9)]
    assert codes == [401] * 8 + [429]


async def test_seeding_again_keeps_a_suspension_and_takes_a_new_password(
    sessions: Sessions,
) -> None:
    app: FastAPI = await seeded_app(sessions)
    await set_bank_status(sessions, "BCB", BankStatus.SUSPENDED)
    changed = FIRST.model_copy(
        update={"admin_password": PortalSettings(admin_password="another-password").admin_password}
    )
    await seed_portal(sessions, changed)
    form = {"email": "admin@test.local", "password": "another-password"}
    assert (await browser(app).post("/api/auth/login", json=form)).status_code == 200
    async with sessions() as session:
        assert len(list(await session.scalars(select(User)))) == 3
        status = await session.scalar(select(Bank.status).where(Bank.code == "BCB"))
    assert status == BankStatus.SUSPENDED
