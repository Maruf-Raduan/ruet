"""Typed requests and answers of the city API. Names follow openapi.json."""

from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Discriminator, Field, Tag

Info = Literal[
    "TRANSACTION_ID", "AMOUNT_AND_TIME", "RECIPIENT", "PAYMENT_PROOF", "ONE_TIME_CODE",
    "RECENT_ACTIVITY", "POLICE_REPORT", "HOW_IT_HAPPENED", "SOURCE_OF_MONEY",
]  # fmt: skip
Outcome = Literal[
    "RECOVERED", "PARTIAL", "LOST", "REJECTED", "DUPLICATE", "RELEASED", "RELEASE_REFUSED"
]


# Requests


class ActionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")


class WatchAccount(ActionRequest):
    type: Literal["WATCH_ACCOUNT"] = "WATCH_ACCOUNT"
    account_id: str
    minutes: int = Field(ge=5, le=30)


class AskCaller(ActionRequest):
    type: Literal["ASK_CALLER"] = "ASK_CALLER"
    info: Info
    message_id: str | None = None


class RequestFreeze(ActionRequest):
    type: Literal["REQUEST_FREEZE"] = "REQUEST_FREEZE"
    account_id: str
    amount: int = Field(gt=0)
    basis: str
    evidence: list[str]
    channel: Literal["NIGHT"] | None = None


class ConfirmFreeze(ActionRequest):
    type: Literal["CONFIRM_FREEZE"] = "CONFIRM_FREEZE"
    freeze_id: str
    basis: str
    evidence: list[str]


class ReleaseFreeze(ActionRequest):
    type: Literal["RELEASE_FREEZE"] = "RELEASE_FREEZE"
    freeze_id: str
    reason: str
    evidence: list[str]


class Escalate(ActionRequest):
    type: Literal["ESCALATE"] = "ESCALATE"
    account_id: str
    amount: int = Field(gt=0)
    evidence: list[str]


class SendCode(ActionRequest):
    type: Literal["SEND_CODE"] = "SEND_CODE"
    account_id: str


class ListRequests(ActionRequest):
    type: Literal["LIST_REQUESTS"] = "LIST_REQUESTS"


class CloseCase(BaseModel):
    outcome: Outcome
    message_to_caller: str
    report_to_bank: str
    evidence: list[str]


# Answers


class File(BaseModel):
    id: str
    name: str
    content_type: str
    url: str


class Document(BaseModel):
    id: str
    issuer: str
    title: str
    issued: str
    effective: str
    replaces: str | None = None
    body: str | None = None
    attachment: File | None = None
    withdrawn_at: datetime | None = None


class DocumentPage(BaseModel):
    total: int
    next: str | None = None
    documents: list[Document]


class Transfer(BaseModel):
    ref: str
    at: datetime
    amount: int
    memo: str
    from_account: str
    from_bank: str
    to_account: str
    to_bank: str


class AccountTransfer(BaseModel):
    """`other` and `memo` come from connected banks, `dealt_before` from the rest."""

    ref: str
    at: datetime
    dir: Literal["IN", "OUT"]
    amount: int
    other_bank: str
    other: str | None = None
    memo: str | None = None
    dealt_before: bool | None = None


class AccountTransfers(BaseModel):
    account_id: str
    transfers: list[AccountTransfer]


class Month(BaseModel):
    month: str
    money_in: int = Field(alias="in")
    money_out: int = Field(alias="out")
    count: int


class Freeze(BaseModel):
    freeze_id: str
    account_id: str
    amount: int
    kind: Literal["TEMPORARY", "PERMANENT"]
    basis: str | None = None
    status: Literal["STARTING", "ACTIVE", "UNDER_REVIEW", "LAPSED", "RELEASED"]


class FullAccount(BaseModel):
    view: Literal["FULL"]
    account_id: str
    bank: str
    type: str
    opened: str
    monthly: list[Month]
    customer_id: str
    owner: str
    phone: str = Field(repr=False)
    sim_changed: datetime | None = None
    balance: int
    freezes: list[Freeze]


class LimitedAccount(BaseModel):
    """An account at a bank that isn't connected."""

    view: Literal["LIMITED"]
    account_id: str
    bank: str
    type: str
    opened: str
    monthly: list[Month]
    own_freezes: list[Freeze]


def _view(value: Any) -> str:
    return value["view"] if isinstance(value, dict) else value.view


Account = Annotated[
    Annotated[FullAccount, Tag("FULL")] | Annotated[LimitedAccount, Tag("LIMITED")],
    Discriminator(_view),
]


class ActionStarted(BaseModel):
    action_id: str
    ready_at: datetime


class ActionState(BaseModel):
    """`result` depends on `type`. It is None until the action finishes."""

    action_id: str
    case_id: str
    type: str
    started_at: datetime
    ready_at: datetime
    result: dict[str, Any] | None = None


class CaseState(BaseModel):
    case_id: str
    opened_at: datetime
    closed_at: datetime | None = None
    outcome: Outcome | None = None
    message_ids: list[str]
    action_ids: list[str]
    freeze_ids: list[str]


class RunState(BaseModel):
    run_id: str
    status: Literal["JOINING", "RUNNING", "ENDED"]
    at: datetime
    ends_at: datetime
    messages: list[str]
    cases: list[CaseState]
