import pytest

from app.db import Sessions
from tests.portal_helpers import browser, seeded_app


@pytest.fixture(autouse=True)
def officers(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BCB_OFFICER_EMAIL", "bcb@test.local")
    monkeypatch.setenv("NEON_OFFICER_EMAIL", "neon@test.local")
    monkeypatch.setenv("ADMIN_EMAIL", "admin@test.local")


async def test_off_unless_switched_on(sessions: Sessions, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DEMO_LOGIN", raising=False)
    client = browser(await seeded_app(sessions))
    assert (await client.get("/api/auth/demo")).json() == []
    assert (await client.post("/api/auth/demo", json={"bank": "BCB"})).status_code == 404


async def test_one_click_signs_in_an_officer(
    sessions: Sessions, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DEMO_LOGIN", "true")
    client = browser(await seeded_app(sessions))
    assert (await client.get("/api/auth/demo")).json() == ["BCB", "NEON"]
    answer = await client.post("/api/auth/demo", json={"bank": "NEON"})
    assert (answer.status_code, answer.json()["role"], answer.json()["bank"]) == (
        200,
        "OFFICER",
        "NEON",
    )
    assert (await client.get("/api/auth/me")).json()["bank"] == "NEON"


async def test_never_the_admin(sessions: Sessions, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DEMO_LOGIN", "true")
    # Even a wrong setting that names the admin as an officer gives no admin session.
    monkeypatch.setenv("BCB_OFFICER_EMAIL", "admin@test.local")
    client = browser(await seeded_app(sessions))
    assert (await client.post("/api/auth/demo", json={"bank": "BCB"})).status_code == 404
    assert (await client.post("/api/auth/demo", json={"bank": "ADMIN"})).status_code == 422
