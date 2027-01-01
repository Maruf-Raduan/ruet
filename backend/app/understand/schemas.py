"""What we read in a caller's words and files. All of it is a claim, never a fact."""

from typing import Literal

from pydantic import BaseModel, Field

Story = Literal["TRICKED", "NO_PERMISSION", "TRADE_DISPUTE", "OWN_MISTAKE", "NOT_TOLD"]


class Understanding(BaseModel):
    intent: Literal[
        "THEFT_REPORT", "RELEASE_REQUEST", "QUESTION", "ACCOUNT_INFO_REQUEST", "TRADE_DISPUTE",
        "SPAM", "OTHER",
    ]  # fmt: skip
    language: Literal["BANGLA", "BANGLISH", "ENGLISH"]
    whose_money: Literal["OWN", "SOMEONE_ELSE", "NOT_CLEAR"]
    story: Story
    transfer_ids: list[str] = Field(description="Ids like TX-123, exactly as written")
    amounts: list[int] = Field(description="Amounts said to be taken or frozen, in whole Taka")
    number_of_payments: int | None = Field(description="How many payments were taken, if said")
    victim_name: str | None = Field(description="Whose money it was, if it is somebody else's")
    times: list[str] = Field(description="Times of the payment, as written")
    accounts: list[str] = Field(description="Account ids, exactly as written")
    recipient: str | None = Field(description="Who got the money, in the caller's words")
    summary: str = Field(description="One English sentence")
    missing: list[str] = Field(description="What we would still need to know")
    unclear: list[str] = Field(description="What is ambiguous or doesn't fit together")


class AnswerReading(BaseModel):
    """The caller's answer to one question, compared with what they said before."""

    story: Story
    transfer_ids: list[str]
    amounts: list[int]
    number_of_payments: int | None = Field(description="How many payments were taken, if said")
    accounts: list[str]
    people: list[str] = Field(description="Persons, shops or employers that are named")
    contradicts_earlier: bool = Field(description="True only for a real change of the story")
    contradiction: str | None
    summary: str = Field(description="One English sentence")


class FileFacts(BaseModel):
    """What a PDF says."""

    kind: Literal["POLICE_REPORT", "RECEIPT", "SMS", "OTHER"]
    transfer_ids: list[str]
    amounts: list[int] = Field(description="Amounts of the payment in question, whole Taka")
    dates: list[str]
    accounts: list[str]
    sender: str | None
    receiver: str | None
    summary: str = Field(description="One or two English sentences")
