"""Database tables.

The city reuses run ids (R-1 comes again with every new container), so every table
points to our own `runs.id`, never to the city's run id.
"""

from datetime import date, datetime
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


class Base(DeclarativeBase):
    type_annotation_map = {
        datetime: DateTime(timezone=True),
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


class Case(Base):
    __tablename__ = "cases"
    __table_args__ = (UniqueConstraint("run_id", "city_case_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("runs.id"))
    city_case_id: Mapped[str] = mapped_column(String(50))
    lane: Mapped[str] = mapped_column(String(80))  # See worker/lanes.py
    opened_at: Mapped[datetime] = mapped_column(server_default=func.now())


class CaseMessage(Base):
    __tablename__ = "case_messages"
    __table_args__ = (UniqueConstraint("run_id", "message_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("runs.id"))
    case_id: Mapped[int] = mapped_column(ForeignKey("cases.id"), index=True)
    message_id: Mapped[str] = mapped_column(String(50))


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
    idempotency_key: Mapped[str] = mapped_column(String(100))
    city_action_id: Mapped[str | None] = mapped_column(String(50))
    request: Mapped[dict[str, Any]]
    result: Mapped[dict[str, Any] | None]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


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
