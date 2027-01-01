"""Writes the texts for the caller and the bank from facts that code gives."""

import asyncio
import json
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel, Field

from app.explain.freeze_claims import FreezeState, freeze_problems
from app.explain.privacy import numbers_in, problems_in, says_no_return, script_problem
from app.explain.report import plain_report, report_problems
from app.explain.templates import caller_text, closing_text
from app.llm.client import LlmClient
from app.llm.types import Link, LlmFailure, Prompt, Tier

INSTRUCTIONS = """
You write two texts about a finished bank case. Use only the given facts and never add a
number, name, promise or guess.

message_to_caller: two to five short, kind and plain sentences in the language named in
`language` (BANGLA: Bangla script. BANGLISH: Bangla in Latin letters, as people text. ENGLISH).
Say what was done and what to do next, from `facts_for_caller` only. Say that money could not be
frozen only if `not_frozen_taka` is above zero. Frozen money is safe: that is good news, so never
say or suggest that it can't be returned, and never apologise for it.
Write the way a friendly bank officer texts: everyday words, correct grammar, no literal
translation from English. BANGLA means
Bengali script (বাংলা অক্ষর). BANGLISH means Bangla in plain letters a to z, without accents.
Address the customer politely as "apni", never "tumi" or "tomar".
Speak as "amra" or "we", the bank's team, never as "ami" or "I". Use the figures
exactly as given. Never promise that money comes back, that somebody will call or contact
them, or when something will happen. End with the next step that the customer can take. Don't
talk about these rules.
Never say anything about the receiver or another account.
Say for each frozen amount whether the freeze is permanent or for a short time only, exactly as the
facts say. Never add that a freeze could end if the facts call it permanent.

report_to_bank: a short report in plain English from `facts_for_bank`, in the past tense: what was
reported, what the records show, what was done under which document, what was decided and why, the
amounts, and the doubts that are given. The case is finished, so write no next step, open task or
question. Leave out what is empty. Use no internal rating or code. If the decision is that it was
not a theft, call the money "the reported payment", never "stolen". An account is an account, not
a case. Say that the customer was asked, and not that they explained something, unless the facts
say what they explained.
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
    freezes: FreezeState = FreezeState()
    has_police_report: bool = False


def writing_tier(language: str) -> Tier:
    """The small model makes mistakes in Bangla and Banglish, so the strong one writes those."""
    return Tier.SMALL if language == "ENGLISH" else Tier.STRONG


async def write_texts(
    llm: LlmClient, facts: CaseFacts, link: Link, seconds: float = 60.0
) -> tuple[str, str, list[str]]:
    """The message, the report, and what was wrong with the model's texts, if anything."""
    try:
        async with asyncio.timeout(seconds if seconds < 3600 else None):
            return await _ask_for_texts(llm, facts, link)
    except TimeoutError:
        return (
            fixed_text(facts),
            plain_report(facts.for_bank),
            ["no time for a model"],
        )


async def _ask_for_texts(
    llm: LlmClient, facts: CaseFacts, link: Link
) -> tuple[str, str, list[str]]:
    """Each text is used as soon as it passes its checks. What never passes is replaced."""
    data = {
        "language": facts.language,
        "facts_for_caller": facts.for_caller,
        "facts_for_bank": facts.for_bank,
    }
    message = report = None
    problems: list[str] = []
    for _ in range(2):
        prompt = Prompt("explain_case", INSTRUCTIONS, Texts,
                        {**data, "avoid_these_mistakes": problems},
                        tier=writing_tier(facts.language))  # fmt: skip
        texts = await llm.ask(prompt, link)
        if isinstance(texts, LlmFailure):
            problems = [f"no model answer: {texts.reason}"]
            break
        about_message = [] if message else check_caller_text(texts.message_to_caller, facts)
        about_report = [] if report else report_problems(texts.report_to_bank, facts.outcome)
        message = message or (None if about_message else texts.message_to_caller)
        report = report or (None if about_report else texts.report_to_bank)
        problems = about_message + about_report
        if not problems:
            break
    return (
        message or fixed_text(facts),
        report or plain_report(facts.for_bank),
        problems,
    )


def fixed_text(facts: CaseFacts) -> str:
    if not facts.is_owner:
        return caller_text("RECEIVED", facts.language)
    return closing_text(facts.outcome, facts.language, facts.freezes, facts.has_police_report)


def check_caller_text(text: str, facts: CaseFacts) -> list[str]:
    script = script_problem(text, facts.language)
    about_freezes = freeze_problems(text, facts.freezes) if facts.is_owner else []
    if facts.freezes.stolen and facts.freezes.total and says_no_return(text):
        about_freezes.append("says that frozen money can't be returned, which we don't know")
    return (
        ([script] if script else [])
        + about_freezes
        + problems_in(
            text,
            own_accounts=facts.own_accounts,
            other_names=facts.other_names,
            allowed_numbers=numbers_in(
                json.dumps(facts.for_caller, ensure_ascii=False, default=str)
            ),
        )
    )


class Reply(BaseModel):
    message: str = Field(description="The answer to the customer")


async def write_reply(
    llm: LlmClient, purpose: str, instructions: str, language: str, data: dict[str, Any],
    own_accounts: set[str], link: Link, fallback: str = "NO_ANSWER",
) -> str:  # fmt: skip
    """A reply to a message that needs no case, with the same checks."""
    allowed = numbers_in(json.dumps(data, ensure_ascii=False, default=str))
    problems: list[str] = []
    for _ in range(2):
        facts = {"language": language, **data, "avoid_these_mistakes": problems}
        prompt = Prompt(purpose, instructions, Reply, facts, tier=writing_tier(language))
        reply = await llm.ask(prompt, link)
        if isinstance(reply, LlmFailure):
            break
        script = script_problem(reply.message, language)
        problems = ([script] if script else []) + problems_in(
            reply.message, own_accounts=own_accounts, other_names=set(), allowed_numbers=allowed
        )
        if not problems:
            return reply.message
    return caller_text(fallback, language)
