"""Database tables.

The city reuses run ids (R-1 comes again with every new container), so every table
points to our own `runs.id`, never to the city's run id.
"""

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    DateTime,
    ForeignKey,
    Index,
    LargeBinary,
    Numeric,
    String,
    Text,
    TypeDecorator,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class RunStatus(StrEnum):
    JOINING = "JOINING"
    RUNNING = "RUNNING"
    ENDED = "ENDED"
    ABANDONED = "ABANDONED"  # The city no longer knows this run


class EventStatus(StrEnum):
    PENDING = "PENDING"
    DONE = "DONE"
    FAILED = "FAILED"


class StepStatus(StrEnum):
    OK = "OK"
    FAILED = "FAILED"


CITY_ZONE = timezone(timedelta(hours=6))


class CityDateTime(TypeDecorator[datetime]):
    """Postgres hands every time back in UTC. Dates, months and the words a customer reads
    must follow the city's clock, so we give the time back in the city's zone."""

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_result_value(self, value: datetime | None, dialect: Any) -> datetime | None:
        return None if value is None else value.astimezone(CITY_ZONE)


class Base(DeclarativeBase):
    type_annotation_map = {
        datetime: CityDateTime,
        dict[str, Any]: JSONB,
    }


class Run(Base):
    __tablename__ = "runs"
    __table_args__ = (Index("ix_runs_city_run", "city_url", "city_run_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    city_url: Mapped[str] = mapped_column(String(300))
    city_run_id: Mapped[str] = mapped_column(String(50))
    status: Mapped[str] = mapped_column(String(20), default=RunStatus.JOINING)
    starts_at: Mapped[datetime | None]
    ends_at: Mapped[datetime | None]
    seconds_per_minute: Mapped[int | None]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class BankConnection(Base):
    __tablename__ = "bank_connections"
    __table_args__ = (UniqueConstraint("run_id", "bank"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("runs.id"))
    bank: Mapped[str] = mapped_column(String(10))
    name: Mapped[str] = mapped_column(String(100))
    connected_at: Mapped[datetime] = mapped_column(server_default=func.now())


class InboxEvent(Base):
    __tablename__ = "inbox_events"
    __table_args__ = (
        UniqueConstraint("run_id", "n"),
        Index("ix_inbox_events_status", "status"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("runs.id"))
    n: Mapped[int]
    kind: Mapped[str] = mapped_column(String(30))
    city_time: Mapped[datetime]
    payload: Mapped[dict[str, Any]]
    payload_hash: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(10), default=EventStatus.PENDING)
    attempts: Mapped[int] = mapped_column(default=0)
    error: Mapped[str | None] = mapped_column(Text)
    received_at: Mapped[datetime] = mapped_column(server_default=func.now())
    processed_at: Mapped[datetime | None]


class CaseStatus(StrEnum):
    OPEN = "OPEN"
    CLOSED = "CLOSED"


class CaseKind(StrEnum):
    THEFT = "THEFT"
    RELEASE = "RELEASE"


class Case(Base):
    __tablename__ = "cases"
    __table_args__ = (UniqueConstraint("run_id", "city_case_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("runs.id"))
    city_case_id: Mapped[str] = mapped_column(String(50))
    kind: Mapped[str] = mapped_column(String(10))
    status: Mapped[str] = mapped_column(String(10), default=CaseStatus.OPEN)
    lane: Mapped[str] = mapped_column(String(80))  # See worker/lanes.py
    bank: Mapped[str] = mapped_column(String(10))  # Where the first caller wrote
    customer_id: Mapped[str] = mapped_column(String(30))
    # The verified stolen transfers, or the frozen account of a release request.
    reported_refs: Mapped[list[str]] = mapped_column(JSONB, default=list)
    account_id: Mapped[str | None] = mapped_column(String(30))
    trail: Mapped[dict[str, Any] | None]
    is_urgent: Mapped[bool] = mapped_column(default=False)
    is_unsure: Mapped[bool] = mapped_column(default=False)
    outcome: Mapped[str | None] = mapped_column(String(20))
    message_to_caller: Mapped[str | None] = mapped_column(Text)
    report_to_bank: Mapped[str | None] = mapped_column(Text)
    opened_at: Mapped[datetime]  # City time, like every time below
    closed_at: Mapped[datetime | None]
    next_check_at: Mapped[datetime | None]


class CaseMessage(Base):
    """A message belongs to one case at most."""

    __tablename__ = "case_messages"
    __table_args__ = (UniqueConstraint("run_id", "message_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("runs.id"))
    case_id: Mapped[int] = mapped_column(ForeignKey("cases.id"), index=True)
    message_id: Mapped[str] = mapped_column(String(50))


class CaseLink(Base):
    """Two cases whose stolen money reached the same account."""

    __tablename__ = "case_links"
    __table_args__ = (UniqueConstraint("case_id", "other_case_id", "account_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("runs.id"))
    case_id: Mapped[int] = mapped_column(ForeignKey("cases.id"), index=True)
    other_case_id: Mapped[int] = mapped_column(ForeignKey("cases.id"))
    account_id: Mapped[str] = mapped_column(String(30))


class Message(Base):
    """What a customer wrote, and how we understood it."""

    __tablename__ = "messages"
    __table_args__ = (UniqueConstraint("run_id", "message_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("runs.id"))
    case_id: Mapped[int | None] = mapped_column(ForeignKey("cases.id"), index=True)
    message_id: Mapped[str] = mapped_column(String(50))
    bank: Mapped[str] = mapped_column(String(10))
    customer: Mapped[dict[str, Any]]
    text: Mapped[str] = mapped_column(Text)
    transfer_ref: Mapped[str | None] = mapped_column(String(30))
    understanding: Mapped[dict[str, Any]]
    files: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    reply: Mapped[str | None] = mapped_column(Text)
    city_time: Mapped[datetime]


class Statement(Base):
    """A caller's answer to ASK_CALLER, or something they sent later."""

    __tablename__ = "statements"
    __table_args__ = (UniqueConstraint("run_id", "event_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("runs.id"))
    case_id: Mapped[int] = mapped_column(ForeignKey("cases.id"), index=True)
    event_id: Mapped[int] = mapped_column(ForeignKey("inbox_events.id"))
    info: Mapped[str] = mapped_column(String(30))
    status: Mapped[str] = mapped_column(String(10))  # AVAILABLE, LATER or NONE
    evidence_id: Mapped[str | None] = mapped_column(String(30))
    text: Mapped[str] = mapped_column(Text, default="")
    reading: Mapped[dict[str, Any] | None]
    files: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    city_time: Mapped[datetime]


class ActionStatus(StrEnum):
    PLANNED = "PLANNED"  # Saved, but no answer yet. The bank may have it
    NOT_SENT = "NOT_SENT"  # The bank was down. Send again
    RUNNING = "RUNNING"
    DONE = "DONE"
    REFUSED = "REFUSED"  # The city did not accept the request itself


class Action(Base):
    __tablename__ = "actions"
    __table_args__ = (
        UniqueConstraint("run_id", "city_action_id"),
        UniqueConstraint("run_id", "idempotency_key"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("runs.id"))
    case_id: Mapped[int] = mapped_column(ForeignKey("cases.id"), index=True)
    type: Mapped[str] = mapped_column(String(30))
    purpose: Mapped[str] = mapped_column(String(60))
    account_id: Mapped[str | None] = mapped_column(String(30))
    idempotency_key: Mapped[str] = mapped_column(String(120))
    status: Mapped[str] = mapped_column(String(10), default=ActionStatus.PLANNED)
    city_action_id: Mapped[str | None] = mapped_column(String(50))
    request: Mapped[dict[str, Any]]
    result: Mapped[dict[str, Any] | None]
    planned_at: Mapped[datetime]
    ready_at: Mapped[datetime | None]


class Freeze(Base):
    """A freeze that one of our requests made, as the city last showed it."""

    __tablename__ = "freezes"
    __table_args__ = (UniqueConstraint("run_id", "freeze_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("runs.id"))
    case_id: Mapped[int] = mapped_column(ForeignKey("cases.id"), index=True)
    freeze_id: Mapped[str] = mapped_column(String(30))
    account_id: Mapped[str] = mapped_column(String(30))
    bank: Mapped[str] = mapped_column(String(10))
    amount: Mapped[int]
    kind: Mapped[str] = mapped_column(String(10))
    status: Mapped[str] = mapped_column(String(15))
    basis: Mapped[str | None] = mapped_column(String(40))
    evidence: Mapped[list[str]] = mapped_column(JSONB, default=list)
    made_at: Mapped[datetime]
    expires_at: Mapped[datetime | None]


class Decision(Base):
    """Why the system decided something. A new row is added only when the decision changes."""

    __tablename__ = "decisions"
    __table_args__ = (Index("ix_decisions_case_subject", "case_id", "subject"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("runs.id"))
    case_id: Mapped[int] = mapped_column(ForeignKey("cases.id"))
    subject: Mapped[str] = mapped_column(String(40))  # An account id, or CASE
    decision: Mapped[str] = mapped_column(String(40))
    reason: Mapped[str] = mapped_column(Text)
    score: Mapped[int | None]
    band: Mapped[str | None] = mapped_column(String(10))
    signals: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    model_view: Mapped[dict[str, Any] | None]
    documents: Mapped[list[str]] = mapped_column(JSONB, default=list)
    evidence: Mapped[list[str]] = mapped_column(JSONB, default=list)
    doubts: Mapped[list[str]] = mapped_column(JSONB, default=list)
    alternatives: Mapped[list[str]] = mapped_column(JSONB, default=list)
    city_time: Mapped[datetime]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class Notice(Base):
    """A short message a bank writes in its portal. It helps to answer questions, nothing more."""

    __tablename__ = "notices"

    id: Mapped[int] = mapped_column(primary_key=True)
    bank: Mapped[str] = mapped_column(String(10), index=True)
    title: Mapped[str] = mapped_column(Text)
    body: Mapped[str] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(default=True)
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())


class Step(Base):
    """One thing the system did, with its time and result. Never changed afterwards."""

    __tablename__ = "steps"
    __table_args__ = (Index("ix_steps_run_case", "run_id", "case_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("runs.id"))
    case_id: Mapped[int | None] = mapped_column(ForeignKey("cases.id"))
    event_id: Mapped[int | None] = mapped_column(ForeignKey("inbox_events.id"))
    module: Mapped[str] = mapped_column(String(40))
    name: Mapped[str] = mapped_column(String(60))
    status: Mapped[str] = mapped_column(String(10))
    summary: Mapped[str] = mapped_column(Text)
    detail: Mapped[dict[str, Any]]
    city_time: Mapped[datetime | None]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class LlmCall(Base):
    """One attempt at one provider, failed attempts included."""

    __tablename__ = "llm_calls"

    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int | None] = mapped_column(ForeignKey("runs.id"), index=True)
    case_id: Mapped[int | None] = mapped_column(ForeignKey("cases.id"), index=True)
    # Set when a message is read before it has a case. The case takes the call over later.
    message_id: Mapped[str | None] = mapped_column(String(50))
    purpose: Mapped[str] = mapped_column(String(40))
    provider: Mapped[str] = mapped_column(String(20))
    model: Mapped[str] = mapped_column(String(60))
    status: Mapped[str] = mapped_column(String(20))
    input_tokens: Mapped[int] = mapped_column(default=0)
    cached_tokens: Mapped[int] = mapped_column(default=0)
    output_tokens: Mapped[int] = mapped_column(default=0)
    cost_usd: Mapped[Decimal] = mapped_column(Numeric(12, 6), default=0)
    latency_ms: Mapped[int]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class Document(Base):
    """A bank document. `run_id` is set only when a rule change brought it in that run."""

    __tablename__ = "documents"
    __table_args__ = (
        UniqueConstraint("run_id", "document_id", postgresql_nulls_not_distinct=True),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int | None] = mapped_column(ForeignKey("runs.id"))
    document_id: Mapped[str] = mapped_column(String(40))
    issuer: Mapped[str] = mapped_column(String(100))
    title: Mapped[str] = mapped_column(Text)
    issued: Mapped[date]
    effective: Mapped[date]
    replaces: Mapped[str | None] = mapped_column(String(40))
    # The document this one withdrew in the run. Not the same as `replaces`.
    withdraws: Mapped[str | None] = mapped_column(String(40))
    text: Mapped[str] = mapped_column(Text)
    pdf: Mapped[bytes | None] = mapped_column(LargeBinary)
    content_hash: Mapped[str] = mapped_column(String(64))
    # What the strong model read in it, as rules/schemas.Extraction. Empty until it was read.
    extraction: Mapped[dict[str, Any] | None]


class AccountNode(Base):
    """An account as we last saw it in a run. The phone number is not kept."""

    __tablename__ = "account_nodes"
    __table_args__ = (UniqueConstraint("run_id", "account_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("runs.id"))
    account_id: Mapped[str] = mapped_column(String(30))
    bank: Mapped[str] = mapped_column(String(10))
    details: Mapped[dict[str, Any]]
    seen_at: Mapped[datetime] = mapped_column(server_default=func.now())


class TransferEdge(Base):
    """A transfer between two accounts. An account is empty when its bank hides it."""

    __tablename__ = "transfer_edges"
    __table_args__ = (
        UniqueConstraint("run_id", "ref"),
        Index("ix_edges_from", "run_id", "from_account"),
        Index("ix_edges_to", "run_id", "to_account"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("runs.id"))
    ref: Mapped[str] = mapped_column(String(30))
    at: Mapped[datetime]
    amount: Mapped[int]
    from_account: Mapped[str | None] = mapped_column(String(30))
    from_bank: Mapped[str] = mapped_column(String(10))
    to_account: Mapped[str | None] = mapped_column(String(30))
    to_bank: Mapped[str] = mapped_column(String(10))
    memo: Mapped[str | None] = mapped_column(Text)
