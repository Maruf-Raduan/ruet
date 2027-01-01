"""Bank rules as data. The same shape is filled by the LLM and read by the policy code."""

from datetime import date
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, Field


class Topic(StrEnum):
    FREEZE = "FREEZE"
    TEMPORARY_FREEZE = "TEMPORARY_FREEZE"
    CONFIRM = "CONFIRM"
    RELEASE = "RELEASE"
    CHANNEL = "CHANNEL"  # How or when freeze requests must be sent, not what they need


class Evidence(StrEnum):
    TRACE = "TRACE"
    ACCOUNT_CHECK = "ACCOUNT_CHECK"
    CALLER_STATEMENT = "CALLER_STATEMENT"
    POLICE_REPORT = "POLICE_REPORT"
    APPROVAL = "APPROVAL"


class Rule(BaseModel):
    topic: Topic
    section: str = Field(description="Number of the section it comes from, such as 1 or 2.1")
    amount_above: int | None = Field(description="Applies only above this amount (exclusive)")
    amount_up_to: int | None = Field(description="Applies only up to this amount (inclusive)")
    evidence: list[Evidence] = Field(description="Everything a request must carry")
    max_per_request: int | None = Field(description="The most one request may ask for")
    may_split: bool | None = Field(
        description="True if larger amounts may go in several requests, false if forbidden"
    )
    approval_above: int | None = Field(description="An approval is needed above this amount")
    minutes: int | None = Field(description="How long a temporary freeze lasts")
    renewable: bool | None = Field(description="Whether a temporary freeze can be renewed")
    channel: Literal["NIGHT"] | None
    channel_from: str | None = Field(description="Start of the channel's hours, 24-hour HH:MM")
    channel_until: str | None = Field(description="End of the channel's hours, 24-hour HH:MM")
    basis: str | None = Field(description="The document id to cite in the request")
    valid_until: date | None = Field(description="Last day it applies, if the document names one")
    conditions: str = Field(description="Other conditions, in one or two short English sentences")
    passage: str = Field(description="The exact sentences that say this, copied word for word")


class UsualActivity(BaseModel):
    account_type: str = Field(description="In capitals, such as STUDENT")
    monthly_in: int | None = Field(description="Usual most received in a month, in Taka")
    largest_payment: int | None
    valid_until: date | None = Field(description="Last day it applies, if the document names one")
    conditions: str = Field(description="When these figures apply, or empty if always")


class ReplacedSection(BaseModel):
    document_id: str
    section: str


class Extraction(BaseModel):
    kind: Literal["MANUAL", "CIRCULAR", "NOTICE", "OTHER"]
    summary: str = Field(description="One English sentence")
    rules: list[Rule]
    usual_activity: list[UsualActivity]
    replaced_sections: list[ReplacedSection] = Field(
        description="Only when this document replaces single sections of another document"
    )
