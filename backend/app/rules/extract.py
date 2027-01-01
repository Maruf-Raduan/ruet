"""Reads one bank document with the strong model and checks what it says it found."""

import io
import re

from pydantic import BaseModel
from pypdf import PdfReader

from app.llm.client import LlmClient
from app.llm.types import Link, LlmFailure, Pdf, Prompt, Tier
from app.models import Document
from app.rules.schemas import Extraction, Topic

MIN_TEXT_PER_PAGE = 100

INSTRUCTIONS = """
You read a document of a bank in Byte City and extract the rules for a partner service that
asks the bank's fraud desk to freeze reported stolen money, confirm a temporary freeze, or
release a freeze. Most documents have no such rules. Then return an empty list of rules.

Not rules: court orders, accounts of dead customers, dormant accounts, lost or blocked cards,
loans, cash limits, complaints, and stories about past cases.

One rule per topic and amount range:
- FREEZE: a normal freeze. TEMPORARY_FREEZE: one that ends by itself unless confirmed.
- CONFIRM: making a temporary freeze permanent. RELEASE: lifting a freeze.
- CHANNEL: only says when or how freeze requests must be sent. Leave its evidence empty, even
  if it repeats the evidence of another document.
If the evidence depends on the amount, make one rule for each range. An approval limit is not
a range: put it in approval_above, and do not list APPROVAL as evidence. Proof that larger amounts
need comes on top of the proof that smaller amounts need, unless the document says otherwise.

Evidence words: a trace shows that the money reached the account. An account check is a look at
the account. The caller's or customer's statement is CALLER_STATEMENT. A GD copy is a
POLICE_REPORT.

Use null for what the document doesn't say. Amounts are whole Taka. `basis` is the document id
that it tells the reader to cite, for that topic. Copy each passage word for word, in its
language. `usual_activity` holds the ordinary activity of an account type, if the document gives
any figures for it.
"""


class Transcript(BaseModel):
    text: str


async def read_pdf(llm: LlmClient, document_id: str, pdf: bytes, link: Link) -> str:
    """The text of a PDF. A scan has no text inside, so the strong model reads it."""
    pages = [page.extract_text() for page in PdfReader(io.BytesIO(pdf)).pages]
    text = "\n\n".join(pages).strip()
    if len(text) >= MIN_TEXT_PER_PAGE * len(pages):
        return text
    answer = await llm.ask(
        Prompt(
            purpose="document_scan",
            instructions="Copy all text of this scanned document as Markdown, word for word.",
            answer=Transcript,
            data={"document_id": document_id},
            pdfs=(Pdf(f"{document_id}.pdf", pdf),),
            tier=Tier.STRONG,
            timeout=120,
            max_tokens=16000,
        ),
        link,
    )
    if isinstance(answer, LlmFailure):
        raise RuntimeError(f"Can't read the scan {document_id}: {answer.reason}")
    return answer.text


async def extract_rules(llm: LlmClient, document: Document, link: Link) -> Extraction | LlmFailure:
    return await llm.ask(
        Prompt(
            purpose="document_rules",
            instructions=INSTRUCTIONS,
            answer=Extraction,
            data={
                "document_id": document.document_id,
                "issuer": document.issuer,
                "title": document.title,
                "replaces": document.replaces,
                "text": document.text,
            },
            tier=Tier.STRONG,
            timeout=90,
            max_tokens=16000,
        ),
        link,
    )


def find_problems(document: Document, extraction: Extraction) -> list[str]:
    """Plain checks that catch invented or incomplete rules, for the review by hand."""
    problems = []
    text = _plain(document.text)
    for rule in extraction.rules:
        name = f"{document.document_id} {rule.topic} {rule.section}"
        if _plain(rule.passage) not in text:
            problems.append(f"{name}: the passage is not in the document")
        if rule.topic is Topic.CHANNEL:
            if not (rule.channel and rule.channel_from and rule.channel_until):
                problems.append(f"{name}: no channel or hours")
        elif not rule.evidence:
            problems.append(f"{name}: no evidence")
        if rule.topic is Topic.TEMPORARY_FREEZE and not rule.minutes:
            problems.append(f"{name}: no duration")
        if rule.basis and rule.basis not in document.text:
            problems.append(f"{name}: the basis {rule.basis} is not in the document")
    return problems


def _plain(text: str) -> str:
    return re.sub(r"[\W_]+", "", text).lower()
