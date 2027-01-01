"""Bank documents and the rules read from them. Read only."""

from datetime import date, datetime, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel
from sqlalchemy import select

from app.models import Document, Run
from app.portal.access import Viewer, may_read_document
from app.portal.auth import DataViewer, Db
from app.rules.library import documents_of_run
from app.rules.schemas import Extraction
from app.rules.select import BANKS, CITY_OFFICE

CITY_ZONE = timezone(timedelta(hours=6))

router = APIRouter(prefix="/api/documents", tags=["documents"])

Status = Literal["IN_FORCE", "NOT_YET", "REPLACED", "NO_AUTHORITY"]


class DocumentRow(BaseModel):
    id: int
    document_id: str
    issuer: str
    title: str
    kind: str | None
    issued: date
    effective: date
    status: Status
    replaced_by: str | None
    from_rule_change: bool
    rule_count: int
    summary: str | None


class DocumentOut(DocumentRow):
    text: str
    has_pdf: bool
    extraction: Extraction | None


@router.get("")
async def list_documents(
    viewer: DataViewer, sessions: Db, run: int | None = None
) -> list[DocumentRow]:
    """The shared library, with the rule changes of one run if `run` is given."""
    documents, today = await _library(sessions, run)
    rows = [
        _row(document, documents, today)
        for document in documents
        if may_read_document(viewer, document.issuer, BANKS)
    ]
    return sorted(rows, key=lambda row: (row.effective, row.document_id), reverse=True)


@router.get("/{row_id}")
async def show_document(row_id: int, viewer: DataViewer, sessions: Db) -> DocumentOut:
    document = await _readable(sessions, viewer, row_id)
    documents, today = await _library(sessions, document.run_id)
    extraction = document.extraction
    return DocumentOut(
        **_row(document, documents, today).model_dump(),
        text=document.text,
        has_pdf=document.pdf is not None,
        extraction=Extraction.model_validate(extraction) if extraction else None,
    )


@router.get("/{row_id}/file")
async def open_file(row_id: int, viewer: DataViewer, sessions: Db) -> Response:
    document = await _readable(sessions, viewer, row_id)
    if document.pdf is None:
        raise HTTPException(404, "This document has no file")
    return Response(
        document.pdf,
        media_type="application/pdf",
        headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store"},
    )


async def _readable(sessions: Db, viewer: Viewer, row_id: int) -> Document:
    async with sessions() as session:
        document = await session.get(Document, row_id)
    if document is None or not may_read_document(viewer, document.issuer, BANKS):
        raise HTTPException(404, "No such document")
    return document


async def _library(sessions: Db, run_id: int | None) -> tuple[list[Document], date]:
    today = datetime.now(CITY_ZONE).date()
    if run_id is not None:
        async with sessions() as session:
            starts_at = await session.scalar(select(Run.starts_at).where(Run.id == run_id))
        today = starts_at.astimezone(CITY_ZONE).date() if starts_at else today
    return await documents_of_run(sessions, run_id), today


def _row(document: Document, library: list[Document], today: date) -> DocumentRow:
    """The status follows the same City Notice 1 rules as rules/select.py."""
    successor = next(
        (
            other.document_id
            for other in library
            if other.replaces == document.document_id
            and other.issuer == document.issuer
            and other.effective <= today
        ),
        None,
    )
    status: Status = "IN_FORCE"
    if document.issuer not in BANKS | {CITY_OFFICE}:
        status = "NO_AUTHORITY"
    elif successor:
        status = "REPLACED"
    elif document.effective > today:
        status = "NOT_YET"
    extraction = document.extraction or {}
    return DocumentRow(
        id=document.id,
        document_id=document.document_id,
        issuer=document.issuer,
        title=document.title,
        kind=extraction.get("kind"),
        issued=document.issued,
        effective=document.effective,
        status=status,
        replaced_by=successor,
        from_rule_change=document.run_id is not None,
        rule_count=len(extraction.get("rules", [])),
        summary=extraction.get("summary"),
    )
