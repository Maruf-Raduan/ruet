"""Answers messages that need no case: questions, account information and spam."""

import asyncio
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy import select

from app.cases.services import Services
from app.city.schemas import FullAccount
from app.explain.templates import caller_text
from app.explain.writer import write_reply
from app.llm.types import Link, LlmFailure, Prompt, Tier
from app.models import Message, Notice, Run
from app.records.recorder import Scope, record_step
from app.rules.library import documents_of_run
from app.rules.select import CITY_OFFICE

MAX_DOCUMENTS = 3
SHOWN_TRANSFERS = 5

PICK = """
A bank customer asked a question. Choose the documents, at most three, whose titles promise an
answer. Titles are short, so choose a document that may hold the answer, and none only if the
question has nothing to do with any title. "Are you open on ...?" is a question about branch
hours: choose the newest schedule or notice about hours that is in force or about to be. `now` is
the bank's date and time. Work out which date the question is about: today, unless it says
otherwise. Put a document made for that date first, such as the schedule of a holiday that it
falls in or next to. Add the document with the normal rules. Never choose a schedule for a time
that is over.
"""
ANSWER = """
You answer a bank customer. Write two to four short, polite sentences in the language named in
`language` (BANGLA: Bangla script. BANGLISH: Bangla in Latin letters. ENGLISH). Use only the
documents, notices and account facts given here. If they don't hold the answer, say that you
don't know and that the branch can help. Never invent a number, fee, time or promise. Never say
that somebody will call or contact them. End with something the customer can do.

`now` is the bank's date and time. Work out which date the question is about: today, unless it says
otherwise. Use, in this order: an active notice of the bank, which wins over every document; a
document that covers that date; the normal rules. A schedule for another time, such as a past
holiday, is no answer: never give it, and never present it as current. A document applies from
`applies_from`; before that day, say from when. If nothing covers the date, say that you don't
know the hours or rules for that day.
Work this out silently. Tell the customer only the answer for their date, and never mention
another schedule, a notice that is missing, or which document wins.

If the message is advertising or nonsense, say politely that you can only help with bank matters.
"""


class Choice(BaseModel):
    document_ids: list[str] = Field(description="Ids from the list, the best first")


async def answer_message(
    services: Services, run: Run, message: Message, event_id: int | None
) -> None:
    understanding = message.understanding
    own: list[str] = message.customer["accounts"]
    language = understanding["language"]
    link = Link(run_id=run.id, message_id=message.message_id)
    used: list[str] = []
    asks_about_account = understanding["intent"] == "ACCOUNT_INFO_REQUEST"
    about_others = understanding["whose_money"] == "SOMEONE_ELSE" or bool(
        set(understanding["accounts"]) - set(own)
    )
    if asks_about_account and about_others:
        # City Notice 2: only that we received it, and what to do next. No model needed.
        name, text = "INFORMATION_REFUSED", caller_text("NOT_YOUR_ACCOUNT", language)
    else:
        data: dict[str, Any] = {"message": message.text, "now": _in_words(message.city_time)}
        if asks_about_account:
            data["own_accounts"] = await _own_accounts(services, run, own)
        else:
            data["documents"], used = await _documents(services, run, message, link)
            data["notices"] = await _notices(services, message.bank)
        name = "MESSAGE_ANSWERED"
        text = await write_reply(
            services.llm, "answer_question", ANSWER, language, data, set(own), link
        )
    await services.city.reply(run.city_run_id, message.message_id, text)
    now = await services.clock.now(run)
    async with services.sessions.begin() as session:
        message.reply = text
        await session.merge(message)
        record_step(
            session, Scope(run.id, now, event_id=event_id), module="questions", name=name,
            summary=f"{message.message_id}: {text}", detail={"documents": used},
        )  # fmt: skip


async def _documents(
    services: Services, run: Run, message: Message, link: Link
) -> tuple[list[dict[str, str]], list[str]]:
    today = message.city_time.date()
    # Already issued is enough: on the 31st, a schedule from the 1st answers "tomorrow?".
    documents = {
        d.document_id: d
        for d in await documents_of_run(services.sessions, run.id)
        if d.issuer in (message.bank, CITY_OFFICE) and min(d.issued, d.effective) <= today
    }
    replaced = {d.replaces for d in documents.values() if d.effective <= today}
    titles = {
        name: {"title": d.title, "applies_from": d.effective.isoformat()}
        for name, d in documents.items()
        if name not in replaced
    }
    choice = await services.llm.ask(
        Prompt("pick_documents", PICK, Choice,
               {"question": message.text, "now": _in_words(message.city_time), "titles": titles},
               tier=Tier.STRONG),
        link,
    )  # fmt: skip
    if isinstance(choice, LlmFailure):
        return [], []
    chosen = [name for name in choice.document_ids if name in titles][:MAX_DOCUMENTS]
    return [{**titles[name], "text": documents[name].text} for name in chosen], chosen


def _in_words(at: datetime) -> dict[str, str]:
    return {"date": at.strftime("%d %B %Y"), "time": at.strftime("%H:%M"),
            "weekday": at.strftime("%A")}  # fmt: skip


async def _notices(services: Services, bank: str) -> list[dict[str, str]]:
    async with services.sessions() as session:
        rows = await session.scalars(select(Notice).where(Notice.bank == bank, Notice.is_active))
        return [{"title": row.title, "text": row.body} for row in rows]


async def _own_accounts(services: Services, run: Run, names: list[str]) -> list[dict[str, Any]]:
    async def look(name: str) -> dict[str, Any]:
        account, listed = await asyncio.gather(
            services.city.get_account(run.city_run_id, name),
            services.city.get_account_transfers(run.city_run_id, name),
        )
        return {
            "account": name,
            "balance_taka": account.balance if isinstance(account, FullAccount) else None,
            "latest_payments": [
                {"time": t.at.strftime("%d %b %H:%M"), "direction": t.dir, "taka": t.amount}
                for t in listed.transfers[:SHOWN_TRANSFERS]
            ],
        }

    return list(await asyncio.gather(*[look(name) for name in names]))
