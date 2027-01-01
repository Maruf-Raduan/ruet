"""A bank's own notices: add, replace, remove."""

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, StringConstraints
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Notice
from app.portal.auth import Db, Officer

router = APIRouter(prefix="/api/notices", tags=["notices"])


class NoticeIn(BaseModel):
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
    body: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=5000)]


class NoticeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    body: str
    updated_at: datetime


@router.get("")
async def list_notices(viewer: Officer, sessions: Db) -> list[NoticeOut]:
    async with sessions() as session:
        rows = await session.scalars(
            select(Notice)
            .where(Notice.bank == viewer.bank, Notice.is_active)
            .order_by(Notice.updated_at.desc())
        )
        return [NoticeOut.model_validate(row) for row in rows]


@router.post("", status_code=201)
async def add_notice(form: NoticeIn, viewer: Officer, sessions: Db) -> NoticeOut:
    async with sessions.begin() as session:
        notice = Notice(bank=viewer.bank, title=form.title, body=form.body)
        session.add(notice)
        await session.flush()
        await session.refresh(notice)
        return NoticeOut.model_validate(notice)


@router.put("/{notice_id}")
async def replace_notice(
    notice_id: int, form: NoticeIn, viewer: Officer, sessions: Db
) -> NoticeOut:
    async with sessions.begin() as session:
        notice = await _own_notice(session, notice_id, viewer.bank)
        notice.title, notice.body = form.title, form.body
        await session.flush()
        await session.refresh(notice)
        return NoticeOut.model_validate(notice)


@router.delete("/{notice_id}", status_code=204)
async def remove_notice(notice_id: int, viewer: Officer, sessions: Db) -> None:
    """Kept in the database, because an earlier answer may have used it."""
    async with sessions.begin() as session:
        notice = await _own_notice(session, notice_id, viewer.bank)
        notice.is_active = False


async def _own_notice(session: AsyncSession, notice_id: int, bank: str | None) -> Notice:
    """Another bank's notice gives the same answer as one that doesn't exist."""
    notice = await session.get(Notice, notice_id)
    if notice is None or notice.bank != bank or not notice.is_active:
        raise HTTPException(404, "No such notice")
    return notice
