"""Messages that need no case: the right documents, and no leaks."""

from typing import Any

from sqlalchemy import select

from app.cases.questions import Choice
from app.db import Sessions
from app.explain.writer import Reply
from app.models import Document, Notice
from tests.test_cases import VICTIM, FakeLlm, World


class AnsweringLlm(FakeLlm):
    """Chooses every title, and answers with a fixed text."""

    def __init__(self, text: str, **understanding: Any) -> None:
        super().__init__(**understanding)
        self.text, self.seen = text, {}

    async def ask(self, prompt: Any, link: Any) -> Any:
        self.seen[prompt.purpose] = prompt.data
        if prompt.purpose == "pick_documents":
            return Choice(document_ids=["NOT-REAL", *prompt.data["titles"]])
        if prompt.purpose == "answer_question":
            return Reply(message=self.text)
        return await super().ask(prompt, link)


async def ask(sessions: Sessions, llm: AnsweringLlm) -> str:
    world = World(sessions)
    world.services.llm = llm  # type: ignore[assignment]
    await world.prepare()
    async with sessions.begin() as session:
        document = await session.scalar(select(Document))
        assert document
        document.issuer, document.text = "BCB", "Branches close at 4."
        session.add_all([
            Notice(bank="BCB", title="Eid", body="Closed on Friday"),
            Notice(bank="BCB", title="Old", body="Old news", is_active=False),
            Notice(bank="NEON", title="Other", body="Other bank"),
        ])  # fmt: skip
    replies: list[str] = []

    async def reply(run: str, message: str, text: str) -> None:
        replies.append(text)

    world.city.reply = reply  # type: ignore[attr-defined]
    await world.report(transfer_ref=None)
    assert world.city.opened == 0
    return replies[0]


async def test_answers_from_own_documents_and_active_notices(sessions: Sessions) -> None:
    llm = AnsweringLlm("We close at 4.", intent="QUESTION")
    assert await ask(sessions, llm) == "We close at 4."
    data = llm.seen["answer_question"]
    assert [d["text"] for d in data["documents"]] == ["Branches close at 4."]
    assert [n["title"] for n in data["notices"]] == ["Eid"]


async def test_an_invented_number_is_not_sent(sessions: Sessions) -> None:
    llm = AnsweringLlm("The fee is 575 Tk.", intent="QUESTION")
    assert "575" not in await ask(sessions, llm)


async def test_owner_gets_own_account_facts_only(sessions: Sessions) -> None:
    llm = AnsweringLlm("Your balance is 20000 Tk.", intent="ACCOUNT_INFO_REQUEST")
    assert await ask(sessions, llm) == "Your balance is 20000 Tk."
    [account] = llm.seen["answer_question"]["own_accounts"]
    assert account["account"] == VICTIM and "owner" not in account
