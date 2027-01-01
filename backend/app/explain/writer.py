"""Writes the texts for the caller and the bank from facts that code gives."""

import asyncio
import json
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel, Field

from app.explain.privacy import numbers_in, problems_in, script_problem
from app.explain.templates import caller_text
from app.llm.client import LlmClient
from app.llm.types import Link, LlmFailure, Prompt

INSTRUCTIONS = """
You write two texts about a finished bank case. Use only the given facts and never add a
number, name, promise or guess.

message_to_caller: two to five short, kind and plain sentences in the language named in
`language` (BANGLA: Bangla script. BANGLISH: Bangla in Latin letters, as people text. ENGLISH).
Say what was done, what was not possible, and what to do next, from `facts_for_caller` only.
Write the way a friendly bank officer texts: everyday words, correct grammar, no literal
translation from English. Banglish uses only plain letters a to z, without accents.
Address the customer politely as "apni", never "tumi" or "tomar".
Speak as "amra" or "we", the bank's team, never as "ami" or "I". Use the figures
exactly as given. Never promise that money comes back, and don't talk about this rule.
Never say anything about the receiver or another account.
If a freeze is only temporary, say so.

report_to_bank: a short report in plain English from `facts_for_bank`: what was reported, what
the records show, what was done under which document, the outcome, and what stays unsure.
"""


class Texts(BaseModel):
    message_to_caller: str
    report_to_bank: str


@dataclass(frozen=True)
class CaseFacts:
    """`for_caller` may hold only what this caller is allowed to know."""

    outcome: str
    language: str
    is_owner: bool
    for_caller: dict[str, Any]
    for_bank: dict[str, Any]
    own_accounts: set[str] = field(default_factory=set)
    other_names: set[str] = field(default_factory=set)


async def write_texts(
    llm: LlmClient, facts: CaseFacts, link: Link, seconds: float = 60.0
) -> tuple[str, str, list[str]]:
    """The message, the report, and what was wrong with the model's texts, if anything."""
    try:
        async with asyncio.timeout(seconds if seconds < 3600 else None):
            return await _ask_for_texts(llm, facts, link)
    except TimeoutError:
        key = facts.outcome if facts.is_owner else "RECEIVED"
        return caller_text(key, facts.language), _plain_report(facts), ["no time for a model"]


async def _ask_for_texts(
    llm: LlmClient, facts: CaseFacts, link: Link
) -> tuple[str, str, list[str]]:
    fallback_key = facts.outcome if facts.is_owner else "RECEIVED"
    plain_report = _plain_report(facts)
    data = {
        "language": facts.language,
        "facts_for_caller": facts.for_caller,
        "facts_for_bank": facts.for_bank,
    }
    problems: list[str] = []
    for _ in range(2):
        prompt = Prompt("explain_case", INSTRUCTIONS, Texts,
                        {**data, "avoid_these_mistakes": problems})  # fmt: skip
        texts = await llm.ask(prompt, link)
        if isinstance(texts, LlmFailure):
            problems = [f"no model answer: {texts.reason}"]
            break
        problems = check_caller_text(texts.message_to_caller, facts)
        if not problems:
            return texts.message_to_caller, texts.report_to_bank, []
        plain_report = texts.report_to_bank
    return caller_text(fallback_key, facts.language), plain_report, problems


def check_caller_text(text: str, facts: CaseFacts) -> list[str]:
    script = script_problem(text, facts.language)
    return ([script] if script else []) + problems_in(
        text,
        own_accounts=facts.own_accounts,
        other_names=facts.other_names,
        allowed_numbers=numbers_in(json.dumps(facts.for_caller, ensure_ascii=False, default=str)),
    )


def _plain_report(facts: CaseFacts) -> str:
    lines = [f"Outcome: {facts.outcome}."]
    lines += [f"{key.replace('_', ' ')}: {value}" for key, value in facts.for_bank.items() if value]
    return "\n".join(lines)


class Reply(BaseModel):
    message: str = Field(description="The answer to the customer")


async def write_reply(
    llm: LlmClient, purpose: str, instructions: str, language: str, data: dict[str, Any],
    own_accounts: set[str], link: Link, fallback: str = "NO_ANSWER",
) -> str:  # fmt: skip
    """A reply to a message that needs no case, with the same checks."""
    prompt = Prompt(purpose, instructions, Reply, {"language": language, **data})
    reply = await llm.ask(prompt, link)
    if isinstance(reply, LlmFailure):
        return caller_text(fallback, language)
    allowed = numbers_in(json.dumps(data, ensure_ascii=False, default=str))
    found = problems_in(
        reply.message, own_accounts=own_accounts, other_names=set(), allowed_numbers=allowed
    )
    wrong = found or script_problem(reply.message, language)
    return caller_text(fallback, language) if wrong else reply.message
