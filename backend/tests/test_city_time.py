"""The city runs on +06:00. Times read back from the database must still say so."""

from datetime import timedelta

from sqlalchemy import select

from app.db import Sessions
from app.ingest.store import store_event
from app.models import InboxEvent

CITY = "http://city"


async def test_a_stored_time_comes_back_in_city_time(sessions: Sessions) -> None:
    # Just after midnight in the city it is still the day before in UTC.
    payload = {"run_id": "R-1", "n": 1, "kind": "MESSAGE", "at": "2027-01-02T00:05:00+06:00"}
    async with sessions.begin() as session:
        await store_event(session, CITY, payload)
    async with sessions() as session:
        event = await session.scalar(select(InboxEvent))
    assert event.city_time.utcoffset() == timedelta(hours=6)
    assert event.city_time.isoformat() == "2027-01-02T00:05:00+06:00"
