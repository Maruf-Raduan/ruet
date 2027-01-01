"""POST /events: check the key, save, answer 200. All work happens in the worker."""

import logging
import secrets
from typing import Any

from fastapi import APIRouter, Body, Header, HTTPException, Request
from pydantic import ValidationError

from app.ingest.events import CONNECTION_CHECK
from app.ingest.store import store_event

logger = logging.getLogger(__name__)
router = APIRouter()


@router.post("/events")
async def receive_event(
    request: Request,
    payload: dict[str, Any] = Body(),  # noqa: B008
    authorization: str = Header(default=""),
) -> dict[str, str]:
    state = request.app.state
    expected = f"Bearer {state.settings.city_key.get_secret_value()}"
    if not secrets.compare_digest(authorization.encode(), expected.encode()):
        raise HTTPException(401, "Missing or wrong key")

    if payload.get("kind") == CONNECTION_CHECK:
        logger.info("Connection check answered")
        return {"status": "ok"}

    try:
        async with state.sessions.begin() as session:
            is_new = await store_event(session, state.settings.city_url, payload)
    except ValidationError as error:
        raise HTTPException(422, "Not a city event") from error

    if is_new:
        state.worker.wake()
    return {"status": "stored" if is_new else "duplicate"}
