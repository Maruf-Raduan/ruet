"""Officer corrections: save them, and find them again for similar accounts."""

from collections import defaultdict
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, StringConstraints
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import Sessions
from app.models import Case, Decision
from app.portal.access import visible_case
from app.portal.auth import Db, Officer
from app.portal.case_file import load_case_files
from app.portal.models import Correction, User

MIN_SIMILARITY = 0.5
MAX_SIMILAR = 3

router = APIRouter(prefix="/api/decisions", tags=["corrections"])


class CorrectionIn(BaseModel):
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=5, max_length=1000)]


class CorrectionOut(BaseModel):
    id: int
    officer: str
    reason: str
    created_at: datetime


@router.post("/{decision_id}/corrections", status_code=201)
async def add_correction(
    decision_id: int, form: CorrectionIn, viewer: Officer, sessions: Db
) -> CorrectionOut:
    """An officer can correct only the decisions that they see."""
    async with sessions.begin() as session:
        decision = await session.get(Decision, decision_id)
        seen = False
        if decision is not None:
            case = await session.get_one(Case, decision.case_id)
            [file] = await load_case_files(session, [case])
            parts = visible_case(viewer, file.parts())
            seen = parts is not None and any(d["id"] == decision_id for d in parts["decisions"])
        if decision is None or not seen:
            raise HTTPException(404, "No such decision")
        correction = Correction(
            run_id=decision.run_id, case_id=decision.case_id, decision_id=decision.id,
            bank=viewer.bank, user_id=viewer.user_id, decision=decision.decision,
            band=decision.band, signals=sorted({s["name"] for s in decision.signals}),
            reason=form.reason,
        )  # fmt: skip
        session.add(correction)
        await session.flush()
        await session.refresh(correction)
        return CorrectionOut(
            id=correction.id, officer=viewer.name, reason=correction.reason,
            created_at=correction.created_at,
        )  # fmt: skip


async def corrections_of(session: AsyncSession, case_id: int) -> dict[int, list[dict[str, Any]]]:
    """The corrections of a case by decision, oldest first."""
    rows = await session.execute(
        select(Correction, User.name)
        .join(User, User.id == Correction.user_id)
        .where(Correction.case_id == case_id)
        .order_by(Correction.id)
    )
    found: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for correction, officer in rows:
        found[correction.decision_id].append(
            CorrectionOut(
                id=correction.id, officer=officer, reason=correction.reason,
                created_at=correction.created_at,
            ).model_dump()
        )  # fmt: skip
    return found


async def similar_corrections(
    sessions: Sessions, bank: str, signal_names: set[str], case_id: int | None = None
) -> list[dict[str, Any]]:
    """Corrections by officers of this bank on accounts with mostly the same signals, the most
    similar first. `reason` was typed by a person: give it to a model only as quoted data.

    A bank's corrections are used for its own accounts only, so nothing crosses over.
    """
    if not signal_names:
        return []
    async with sessions() as session:
        rows = await session.scalars(
            select(Correction)
            .where(Correction.bank == bank, Correction.case_id.is_distinct_from(case_id))
            .order_by(Correction.id.desc())
        )
        latest: dict[int, Correction] = {}
        for row in rows:
            latest.setdefault(row.decision_id, row)  # A newer correction replaces an older one
    scored = []
    for row in latest.values():
        names = set(row.signals)
        similarity = len(names & signal_names) / len(names | signal_names)
        if similarity >= MIN_SIMILARITY:
            scored.append((similarity, row.id, row))
    scored.sort(key=lambda item: item[:2], reverse=True)
    return [
        {"id": row.id, "decision": row.decision, "band": row.band, "reason": row.reason,
         "signals": row.signals, "similarity": round(similarity, 2)}
        for similarity, _, row in scored[:MAX_SIMILAR]
    ]  # fmt: skip
