"""Turns messages, answers and PDF files into structured claims."""

import asyncio
from typing import Any

from app.city.client import CityClient
from app.llm.client import LlmClient
from app.llm.types import Link, LlmFailure, Pdf, Prompt, Tier
from app.understand.schemas import AnswerReading, FileFacts, Understanding

NUMBERS = """
People write Bangla, Banglish (Bangla in Latin letters) or English, often in broken sentences.
Bangla digits are numbers. "85 hajar" or "৮৫ হাজার" is 85000, "1 lakh" is 100000, "12k" is 12000.
"duibar" means twice. It is a number of payments, not an amount.
Leave out amounts that were only promised, such as a lottery prize.
"""
STORIES = """
story: TRICKED if someone deceived them into paying or into giving a code. NO_PERMISSION if
money left without them doing anything. TRADE_DISPUTE if they bought something and complain
about the goods, the delivery or a refund. OWN_MISTAKE if they typed a wrong number or amount.
NOT_TOLD if they don't say how it happened.
"""
MESSAGE = f"""
You read one message that a logged-in customer sent to their bank, and say what it claims.
{NUMBERS}
intent: THEFT_REPORT if money was stolen or taken by a trick, also when they report it for
someone else. TRADE_DISPUTE if it is about a purchase or a seller. RELEASE_REQUEST if their
own money or account is frozen and they want it back ("atke ache", "atke rakhsen", "charen").
Someone who paid and now asks the bank to stop, hold or block that money ("taka ta atkan",
"freeze koren") is a THEFT_REPORT. ACCOUNT_INFO_REQUEST if they ask about the
balance, owner, transfers or state of an account. QUESTION for anything about the bank's
services, hours or rules. A message that asks for the balance or the payments of an account
is ACCOUNT_INFO_REQUEST, even if it gives a suspicion as the reason. SPAM for advertising
or nonsense.
whose_money: OWN if it was in the writer's own account, also if family sent it or it belongs to
their shop. SOMEONE_ELSE only if it left the account of another person, such as a parent.
{STORIES}
"""
ANSWER = f"""
A bank asked a customer one question. You read the answer and compare it with what they said
before. contradicts_earlier is true only if both versions can't be true together, such as "I
never paid" and then "I paid for a phone". People first write in panic and explain later. More
detail, a reason, another order, a better estimate or a clearer wording of the same events is
NOT a contradiction. If you can tell one story that holds both versions, answer false.
{NUMBERS}{STORIES}
"""
FILE = """
You read a PDF that a bank customer sent: often a scan or a photo of a receipt, an SMS or a
police report (GD copy). Say what it states, without judging whether it is genuine.
"""


def without_model(transfer_ref: str | None, has_files: bool) -> Understanding:
    """What we can say without a model: a chosen payment or a file looks like a report."""
    return Understanding(
        intent="THEFT_REPORT" if transfer_ref or has_files else "OTHER",
        language="BANGLISH", whose_money="NOT_CLEAR", story="NOT_TOLD", transfer_ids=[],
        amounts=[], number_of_payments=None, victim_name=None, times=[], accounts=[],
        recipient=None, summary="The message could not be read", missing=[],
        unclear=["No model was available to read the message"],
    )  # fmt: skip


async def read_message(
    llm: LlmClient, text: str, transfer_ref: str | None, link: Link
) -> Understanding | LlmFailure:
    data = {"message": text, "transfer_chosen_in_the_app": transfer_ref}
    return await llm.ask(Prompt("understand_message", MESSAGE, Understanding, data), link)


async def read_answer(
    llm: LlmClient, question: str, answer: str, earlier: list[str], link: Link
) -> AnswerReading | LlmFailure:
    data: dict[str, object] = {"question": question, "answer": answer, "said_before": earlier}
    # A wrong "contradiction" would cost a victim the money, so the strong model reads this.
    prompt = Prompt("understand_answer", ANSWER, AnswerReading, data, tier=Tier.STRONG)
    return await llm.ask(prompt, link)


async def read_files(
    llm: LlmClient, city: CityClient, city_run_id: str, files: list[dict[str, Any]], link: Link
) -> list[dict[str, Any]]:
    """Download and read each file. `facts` is None when it could not be read."""

    async def read(file: dict[str, Any]) -> dict[str, Any]:
        content = await city.download_file(city_run_id, file["id"])
        prompt = Prompt(
            "understand_file", FILE, FileFacts, {"file_name": file["name"]},
            (Pdf(file["name"], content),), Tier.STRONG, timeout=45,
        )  # fmt: skip
        facts = await llm.ask(prompt, link)
        readable = not isinstance(facts, LlmFailure)
        return {
            "id": file["id"],
            "name": file["name"],
            "facts": facts.model_dump() if readable else None,
        }

    return list(await asyncio.gather(*[read(file) for file in files]))
