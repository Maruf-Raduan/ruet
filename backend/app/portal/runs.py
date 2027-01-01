"""The runs a viewer can choose from. Nothing in them belongs to one bank."""

from datetime import datetime

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select

from app.models import Run
from app.portal.auth import DataViewer, Db

router = APIRouter(prefix="/api/runs", tags=["runs"])


class RunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    city_run_id: str
    status: str
    starts_at: datetime | None
    ends_at: datetime | None
    seconds_per_minute: int | None
    created_at: datetime


@router.get("")
async def list_runs(viewer: DataViewer, sessions: Db) -> list[RunOut]:
    async with sessions() as session:
        rows = await session.scalars(select(Run).order_by(Run.id.desc()).limit(100))
        return [RunOut.model_validate(row) for row in rows]
