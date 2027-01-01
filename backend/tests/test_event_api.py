from collections.abc import AsyncIterator

import httpx
import pytest
from fastapi import FastAPI
from pydantic import SecretStr

from app.config import Settings
from app.db import Sessions
from app.ingest.api import router
from tests.test_store import event

KEY = {"Authorization": "Bearer right-key"}


class FakeWorker:
    woken = 0

    def wake(self) -> None:
        self.woken += 1


@pytest.fixture
async def api(sessions: Sessions) -> AsyncIterator[httpx.AsyncClient]:
    app = FastAPI()
    app.include_router(router)
    app.state.settings = Settings(city_key=SecretStr("right-key"))
    app.state.sessions = sessions
    app.state.worker = FakeWorker()
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app), base_url="http://test"
    ) as client:
        client.worker = app.state.worker  # type: ignore[attr-defined]
        yield client


async def test_refuses_a_missing_or_wrong_key(api: httpx.AsyncClient) -> None:
    assert (await api.post("/events", json=event(1))).status_code == 401
    wrong = await api.post("/events", json=event(1), headers={"Authorization": "Bearer no"})
    assert wrong.status_code == 401


async def test_stores_once_and_answers_200_both_times(api: httpx.AsyncClient) -> None:
    answers = [await api.post("/events", json=event(1), headers=KEY) for _ in range(2)]
    assert [(a.status_code, a.json()["status"]) for a in answers] == [
        (200, "stored"),
        (200, "duplicate"),
    ]
    assert api.worker.woken == 1  # type: ignore[attr-defined]


async def test_connection_check_and_bad_body(api: httpx.AsyncClient) -> None:
    check = {"run_id": "R-0", "n": 0, "kind": "CONNECTION_CHECK", "at": "2027-01-01T18:00:00+06:00"}
    assert (await api.post("/events", json=check, headers=KEY)).status_code == 200
    assert (await api.post("/events", json={"kind": "X"}, headers=KEY)).status_code == 422
