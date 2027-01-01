"""Shared by the portal tests."""

import httpx
from fastapi import FastAPI
from sqlalchemy import select

from app.db import Sessions
from app.portal import passwords
from app.portal.api import router
from app.portal.config import PortalSettings
from app.portal.models import Bank, BankStatus
from app.portal.seed import seed_portal

passwords.WORK_FACTOR = 2**4  # The real cost would only make the tests slow
PASSWORD = "long-enough-password"
FIRST = PortalSettings(
    admin_email="admin@test.local", admin_password=PASSWORD,
    bcb_officer_email="bcb@test.local", bcb_officer_password=PASSWORD,
    neon_officer_email="neon@test.local", neon_officer_password=PASSWORD,
)  # fmt: skip


def portal_app(sessions: Sessions) -> FastAPI:
    app = FastAPI()
    app.include_router(router)
    app.state.sessions = sessions
    return app


def browser(app: FastAPI) -> httpx.AsyncClient:
    """A client with its own cookies."""
    return httpx.AsyncClient(transport=httpx.ASGITransport(app), base_url="http://test")


async def signed_in(app: FastAPI, who: str) -> httpx.AsyncClient:
    client = browser(app)
    form = {"email": f"{who}@test.local", "password": PASSWORD}
    answer = await client.post("/api/auth/login", json=form)
    assert answer.status_code == 200, answer.text
    return client


async def set_bank_status(sessions: Sessions, code: str, status: BankStatus) -> None:
    async with sessions.begin() as session:
        bank = await session.scalar(select(Bank).where(Bank.code == code))
        assert bank is not None
        bank.status = status


async def seeded_app(sessions: Sessions) -> FastAPI:
    await seed_portal(sessions, FIRST)
    return portal_app(sessions)
