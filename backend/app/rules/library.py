"""Keeps the bank documents and their rules in Postgres."""

import asyncio
import hashlib
import logging
from datetime import date

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.city import schemas as city_schemas
from app.city.client import CityClient
from app.db import Sessions
from app.llm.client import LlmClient
from app.llm.types import Link, LlmFailure
from app.models import Document
from app.rules.extract import extract_rules, read_pdf
from app.rules.schemas import Extraction
from app.rules.select import RuleBook, RuleDocument

logger = logging.getLogger(__name__)

PARALLEL_READS = 8


async def prepare_library(
    sessions: Sessions, city: CityClient, llm: LlmClient, again: frozenset[str] = frozenset()
) -> list[str]:
    """Fetch every document and read its rules. Unchanged documents cost nothing,
    except the ones in `again`, which are read once more.

    Returns the ids that could not be read.
    """
    documents: list[city_schemas.Document] = []
    while True:
        page = await city.list_documents(offset=len(documents))
        documents += page.documents
        if page.next is None or not page.documents:
            break

    gate = asyncio.Semaphore(PARALLEL_READS)
    failed: list[str] = []

    async def prepare(document: city_schemas.Document) -> None:
        async with gate:
            pdf = await city.download_document(document.id) if document.attachment else None
            try:
                await save_document(sessions, llm, document, pdf, read_again=document.id in again)
            except RuntimeError as error:
                logger.error("%s", error)
                failed.append(document.id)

    await asyncio.gather(*[prepare(document) for document in documents])
    return sorted(failed)


async def save_document(
    sessions: Sessions,
    llm: LlmClient,
    document: city_schemas.Document,
    pdf: bytes | None,
    *,
    run_id: int | None = None,
    withdraws: str | None = None,
    read_again: bool = False,
) -> None:
    """Store a document with its rules. Raises RuntimeError if it can't be read."""
    content = pdf if pdf is not None else (document.body or "").encode()
    digest = hashlib.sha256(content).hexdigest()
    async with sessions() as session:
        saved = await _find(session, run_id, document.id)
    unchanged = saved and saved.content_hash == digest and saved.extraction is not None
    if unchanged and not read_again:
        return

    link = Link(run_id=run_id)
    text = document.body or ""
    if pdf is not None:
        text = await read_pdf(llm, document.id, pdf, link)
    row = Document(
        run_id=run_id,
        document_id=document.id,
        issuer=document.issuer,
        title=document.title,
        issued=date.fromisoformat(document.issued),
        effective=date.fromisoformat(document.effective),
        replaces=document.replaces,
        withdraws=withdraws,
        text=text,
        pdf=pdf,
        content_hash=digest,
    )
    extraction = await extract_rules(llm, row, link)
    if isinstance(extraction, LlmFailure):
        raise RuntimeError(f"Can't read the rules of {document.id}: {extraction.reason}")
    row.extraction = extraction.model_dump(mode="json")

    async with sessions.begin() as session:
        old = await _find(session, run_id, document.id)
        if old:
            await session.delete(old)
            await session.flush()
        session.add(row)


async def load_rule_book(sessions: Sessions, run_id: int | None, today: date) -> RuleBook:
    return RuleBook(
        [
            RuleDocument(
                document_id=row.document_id,
                issuer=row.issuer,
                title=row.title,
                effective=row.effective,
                replaces=row.replaces,
                extraction=Extraction.model_validate(row.extraction),
            )
            for row in await documents_of_run(sessions, run_id)
            if row.extraction is not None
        ],
        today,
    )


async def documents_of_run(sessions: Sessions, run_id: int | None) -> list[Document]:
    """The shared library with this run's rule changes applied."""
    async with sessions() as session:
        rows = list(
            await session.scalars(
                select(Document).where(Document.run_id.is_(None) | (Document.run_id == run_id))
            )
        )
    own = [row for row in rows if row.run_id is not None]
    hidden = {row.withdraws for row in own} | {row.document_id for row in own}
    # A later change in the same run can withdraw an earlier one.
    withdrawn = {row.withdraws for row in own}
    return [row for row in rows if row.run_id is None and row.document_id not in hidden] + [
        row for row in own if row.document_id not in withdrawn
    ]


async def _find(session: AsyncSession, run_id: int | None, document_id: str) -> Document | None:
    return await session.scalar(
        select(Document).where(
            Document.run_id.is_not_distinct_from(run_id), Document.document_id == document_id
        )
    )
