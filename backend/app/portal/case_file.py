"""Turns the stored rows of cases into parts that each say which bank they belong to.

Nothing here decides who may see a part. That is the job of access.py.
"""

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.assess.regression import theft_probability
from app.masking import mask_text
from app.models import (
    AccountNode,
    Action,
    ActionStatus,
    BankConnection,
    Case,
    CaseKind,
    CaseStatus,
    Decision,
    Freeze,
    InboxEvent,
    LlmCall,
    Message,
    Run,
    RunStatus,
    Statement,
    Step,
    TransferEdge,
)
from app.portal.access import EVERYONE, Item
from app.trace.follow import SMALL_SHARE
from app.trace.graph import CASH

LIVE = ("STARTING", "ACTIVE", "UNDER_REVIEW")
FAILED_RESULTS = ("REJECTED", "REFUSED", "REFUSED_BY_CITY")
CASE_SUBJECT = "CASE"

# Signals that come from what the caller said. They belong to the callers' banks.
CALLER_SIGNALS = frozenset(
    {"STORY_OF_THEFT", "STORY_CONFIRMED", "TRADE_DISPUTE", "RECORD_CONTRADICTS", "AMOUNT_DIFFERS",
     "STORY_CHANGED"}
)  # fmt: skip
# Signals about somebody else's account. Only the admin sees them in full.
OTHER_ACCOUNT_SIGNALS = frozenset({"SENDER_SUSPECT"})
# Signals whose evidence names payments of other victims.
OTHERS_EVIDENCE = frozenset({"OTHER_VICTIMS", "REPORTED_STOLEN"})


@dataclass
class CaseFile:
    case: Case
    run: Run
    now: datetime  # City time
    connected: set[str]
    messages: list[Message] = field(default_factory=list)
    statements: list[tuple[Statement, dict[str, Any]]] = field(default_factory=list)
    actions: list[Action] = field(default_factory=list)
    freezes: list[Freeze] = field(default_factory=list)
    decisions: list[Decision] = field(default_factory=list)
    traces: list[Step] = field(default_factory=list)
    nodes: dict[str, AccountNode] = field(default_factory=dict)
    edges: list[TransferEdge] = field(default_factory=list)
    cost_usd: Decimal = Decimal(0)

    # Facts

    @property
    def trail(self) -> dict[str, Any]:
        return self.case.trail or {}

    @property
    def trail_accounts(self) -> dict[str, dict[str, Any]]:
        return self.trail.get("accounts", {})

    @property
    def is_open(self) -> bool:
        return self.case.status == CaseStatus.OPEN

    @property
    def judged_stolen(self) -> bool:
        """False once we decided that the report shows no theft."""
        return self.case.outcome != "REJECTED"

    @property
    def caller_banks(self) -> set[str]:
        return {self.case.bank, *(message.bank for message in self.messages)}

    def bank_of(self, account_id: str | None) -> str | None:
        if account_id in self.trail_accounts:
            return self.trail_accounts[account_id]["bank"]
        if account_id in self.nodes:
            return self.nodes[account_id].bank
        for edge in self.edges:
            if edge.from_account == account_id:
                return edge.from_bank
            if edge.to_account == account_id:
                return edge.to_bank
        return None

    def money(self) -> dict[str, int]:
        """Where the reported money is now. The parts add up to `stolen`, which is only a claim
        if `judged_stolen` is false."""
        stolen = self.trail.get("stolen", 0)
        active = [freeze for freeze in self.freezes if freeze.status == "ACTIVE"]
        temporary = sum(freeze.amount for freeze in active if freeze.kind == "TEMPORARY")
        permanent = sum(freeze.amount for freeze in active if freeze.kind != "TEMPORARY")
        lost = self.trail.get("cash_out", 0) + self.trail.get("lost_sight", 0)
        returned = self.trail.get("returned", 0)
        return {
            "stolen": stolen, "frozen": permanent, "temporary": temporary, "lost": lost,
            "returned": returned,
            "loose": max(0, stolen - permanent - temporary - lost - returned),
        }  # fmt: skip

    # Parts, each with the bank it belongs to

    def parts(self) -> dict[str, list[Item]]:
        return {
            "accounts": self._accounts(),
            "transfers": self._transfers(),
            "freezes": self._freezes(),
            "messages": self._messages(),
            "decisions": [self._decision(decision) for decision in self.decisions],
            "steps": self._steps(),
        }

    def _accounts(self) -> list[Item]:
        roles = {name: "TRAIL" for name in self.trail_accounts}
        for name, role in ((self.trail.get("source"), "SOURCE"), (self.case.account_id, "FROZEN")):
            if name:
                roles[name] = role
        items = []
        for name, role in roles.items():
            node = self.nodes.get(name)
            details = node.details if node else {}
            bank = self.bank_of(name)
            items.append(
                {
                    "account_id": name, "bank": bank, "role": role,
                    "connected": bank in self.connected,
                    "arrived": self.trail_accounts.get(name, {}).get("arrived"),
                    # An estimate that can show a balance, so it stays with its own bank
                    "remains": self.trail_accounts.get(name, {}).get("remains"),
                    "type": details.get("type"), "owner": details.get("owner"),
                    "balance": details.get("balance"),
                    "held": self._held(details) if role == "FROZEN" else 0,
                }
            )  # fmt: skip
        return items

    def _held(self, details: dict[str, Any]) -> int:
        """What a request to lift a freeze is about. That freeze belongs to another case, or to
        an earlier shift, so it comes from the account as the bank showed it."""
        if self.case.outcome == "RELEASED":
            return 0
        live = [f for f in details.get("freezes") or [] if f.get("status") in LIVE]
        return sum(freeze["amount"] for freeze in live)

    def _transfers(self) -> list[Item]:
        return [
            {
                "ref": edge.ref, "at": edge.at, "amount": edge.amount,
                "from_account": edge.from_account, "from_bank": edge.from_bank,
                "to_account": edge.to_account, "to_bank": edge.to_bank,
                "memo": mask_text(edge.memo) if edge.memo else None,
            }
            for edge in sorted(self.edges, key=lambda edge: (edge.at, edge.ref))
            if self._is_on_trail(edge)
        ]  # fmt: skip

    def _is_on_trail(self, edge: TransferEdge) -> bool:
        """Stolen arrivals are listed in the trail. What left as cash or to a hidden account is
        found again with the trail's own assumption about small payments."""
        if edge.ref in self.wanted_refs:
            return True
        account = self.trail_accounts.get(edge.from_account or "")
        if account is None or not account["left"]:
            return False
        if edge.to_bank != CASH and edge.to_account is not None:
            return False
        arrivals = [e.at for e in self.edges if e.ref in account["evidence"]]
        is_small = edge.amount <= SMALL_SHARE * account["arrived"]
        return bool(arrivals) and edge.at >= min(arrivals) and not is_small

    @property
    def wanted_refs(self) -> set[str]:
        refs = {ref for account in self.trail_accounts.values() for ref in account["evidence"]}
        refs |= set(self.case.reported_refs or [])
        if self.case.kind == CaseKind.RELEASE:
            refs |= {ref for decision in self.decisions for ref in decision.evidence}
        return refs

    def _freezes(self) -> list[Item]:
        return [
            {
                "freeze_id": freeze.freeze_id, "account_id": freeze.account_id,
                "bank": freeze.bank or self.bank_of(freeze.account_id), "amount": freeze.amount,
                "kind": freeze.kind, "status": freeze.status, "basis": freeze.basis,
                "evidence": freeze.evidence, "starts_at": freeze.made_at,
                "ends_at": freeze.expires_at if freeze.status in LIVE else None,
            }
            for freeze in self.freezes
        ]  # fmt: skip

    def _messages(self) -> list[Item]:
        items: list[Item] = [
            {
                "bank": message.bank, "id": message.message_id, "at": message.city_time,
                "kind": "MESSAGE", "customer": message.customer.get("name"),
                "text": mask_text(message.text),
                "summary": mask_text(message.understanding.get("summary") or ""),
                "files": [f.get("name") or f.get("id") for f in message.files],
            }
            for message in self.messages
        ]  # fmt: skip
        items += [
            {
                "bank": self._bank_of_statement(asked), "id": statement.evidence_id,
                "at": statement.city_time, "kind": "ANSWER", "asked": statement.info,
                "answer_status": statement.status, "text": mask_text(statement.text),
                "summary": mask_text((statement.reading or {}).get("summary") or ""),
                "files": [f.get("name") or f.get("id") for f in statement.files],
            }
            for statement, asked in self.statements
        ]  # fmt: skip
        if self.case.message_to_caller:
            items.append(
                {"bank": self.case.bank, "id": None, "at": self.case.closed_at, "kind": "REPLY",
                 "text": mask_text(self.case.message_to_caller), "files": []}
            )  # fmt: skip
        return sorted(items, key=lambda item: item["at"])

    def _bank_of_statement(self, asked: dict[str, Any]) -> str | None:
        """The bank of the message that the answer belongs to."""
        message_id = asked.get("message_id")
        for action in self.actions:
            if asked.get("action_id") and action.city_action_id == asked["action_id"]:
                message_id = action.request.get("message_id")
        return self._bank_of_message(message_id)

    def _bank_of_message(self, message_id: str | None) -> str | None:
        found = {message.bank for message in self.messages if message.message_id == message_id}
        if not found:  # Not said which one: safe only if all callers use the same bank
            found = self.caller_banks
        return found.pop() if len(found) == 1 else None

    def _decision(self, decision: Decision) -> Item:
        bank = self._bank_of_subject(decision.subject)
        if decision.subject == CASE_SUBJECT:
            rests_on = self.caller_banks | {a["bank"] for a in self.trail_accounts.values()}
        else:
            rests_on = self.caller_banks | {bank or ""}
        return {
            "id": decision.id, "bank": bank, "at": decision.city_time,
            "subject": decision.subject, "decision": decision.decision,
            "reason": decision.reason, "score": decision.score, "band": decision.band,
            "signals": [self._signal(signal, bank) for signal in decision.signals],
            # Shadow mode: shown to officers, never used to decide. A cut view drops it.
            "regression": theft_probability({signal["name"] for signal in decision.signals}),
            # The model is asked only when the code finds the evidence unclear.
            "unsure": decision.band == "MEDIUM" or decision.model_view is not None,
            "model_view": decision.model_view, "documents": decision.documents,
            "evidence": decision.evidence, "doubts": decision.doubts,
            "alternatives": decision.alternatives, "rests_on": rests_on,
        }  # fmt: skip

    def _bank_of_subject(self, subject: str) -> str | None:
        if subject == CASE_SUBJECT:
            return self.case.bank
        for freeze in self.freezes:
            if subject == freeze.freeze_id:
                return freeze.bank or self.bank_of(freeze.account_id)
        return self.bank_of(subject)

    def _signal(self, signal: dict[str, Any], account_bank: str | None) -> Item:
        owner = account_bank
        if signal["name"] in CALLER_SIGNALS:
            owner = next(iter(self.caller_banks)) if len(self.caller_banks) == 1 else None
        elif signal["name"] in OTHER_ACCOUNT_SIGNALS:
            owner = None
        evidence = [] if signal["name"] in OTHERS_EVIDENCE else signal.get("evidence", [])
        return {**signal, "evidence": evidence, "bank": owner}

    def _steps(self) -> list[Item]:
        """The timeline without decisions and freezes, which the viewer's own parts add."""
        steps: list[Item] = [
            {"bank": EVERYONE, "at": self.case.opened_at, "kind": "CASE",
             "text": f"Case {self.case.city_case_id} opened", "result": None, "failed": False}
        ]  # fmt: skip
        for step in self.traces:
            count = len(step.detail.get("accounts", {}))
            steps.append(
                {"bank": EVERYONE, "at": step.city_time, "kind": "TRACE",
                 "text": f"Followed the money to {count} account{'' if count == 1 else 's'}",
                 "result": None, "failed": False}
            )  # fmt: skip
        steps += [self._action(action) for action in self.actions]
        if self.case.closed_at:
            steps.append(
                {"bank": EVERYONE, "at": self.case.closed_at, "kind": "CASE", "text": "Case closed",
                 "result": self.case.outcome, "failed": False}
            )  # fmt: skip
        return steps

    def _action(self, action: Action) -> Item:
        request, result = action.request, action.result or {}
        freeze_id = request.get("freeze_id")
        bank = self.bank_of(action.account_id)
        if action.type == "ASK_CALLER":
            bank = self._bank_of_message(request.get("message_id"))
        elif freeze_id:
            bank = self._bank_of_subject(freeze_id) or self.bank_of(self.case.account_id)
        # Only these two fields. A result can also hold a one-time code or the caller's words.
        outcome = {"status": result.get("status"), "reason": result.get("reason")}
        return {
            "bank": bank, "at": action.planned_at, "kind": "ACTION", "type": action.type,
            "text": describe_action(action), "basis": request.get("basis"),
            "state": action.status, "result": outcome["status"], "reason": outcome["reason"],
            "ready_at": action.ready_at, "account_id": action.account_id,
            "failed": outcome["status"] in FAILED_RESULTS or action.status == ActionStatus.REFUSED,
        }  # fmt: skip


def describe_action(action: Action) -> str:
    request = action.request
    account, freeze = request.get("account_id"), request.get("freeze_id")
    amount = f"{request.get('amount', 0):,} Tk"
    info = str(request.get("info", "")).replace("_", " ").lower()
    texts = {
        "WATCH_ACCOUNT": f"Watch {account} for {request.get('minutes')} minutes",
        "ASK_CALLER": f"Ask the caller: {info}",
        "REQUEST_FREEZE": f"Freeze {amount} in {account}",
        "CONFIRM_FREEZE": f"Make freeze {freeze} permanent",
        "RELEASE_FREEZE": f"Lift freeze {freeze}",
        "ESCALATE": f"Get approval to freeze {amount} in {account}",
        "SEND_CODE": f"Send a one-time code to the owner of {account}",
        "LIST_REQUESTS": "Check which requests the bank has received",
    }
    return texts.get(action.type, action.type)


# Loading


async def load_case_files(session: AsyncSession, cases: Iterable[Case]) -> list[CaseFile]:
    """All rows of the cases, with one query per table."""
    cases = list(cases)
    if not cases:
        return []
    ids, run_ids = [case.id for case in cases], {case.run_id for case in cases}
    runs = {run.id: run for run in await session.scalars(select(Run).where(Run.id.in_(run_ids)))}
    clocks = {run.id: await city_now(session, run) for run in runs.values()}
    connected: dict[int, set[str]] = defaultdict(set)
    for link in await session.scalars(
        select(BankConnection).where(BankConnection.run_id.in_(run_ids))
    ):
        connected[link.run_id].add(link.bank)
    files = {
        case.id: CaseFile(case, runs[case.run_id], clocks[case.run_id], connected[case.run_id])
        for case in cases
    }

    for table, name in (
        (Message, "messages"), (Action, "actions"), (Freeze, "freezes"), (Decision, "decisions"),
    ):  # fmt: skip
        rows = await session.scalars(
            select(table).where(table.case_id.in_(ids)).order_by(table.id)  # type: ignore[attr-defined]
        )
        for row in rows:
            getattr(files[row.case_id], name).append(row)
    statements = await session.execute(
        select(Statement, InboxEvent.payload)
        .join(InboxEvent, InboxEvent.id == Statement.event_id)
        .where(Statement.case_id.in_(ids))
        .order_by(Statement.id)
    )
    for statement, payload in statements:
        files[statement.case_id].statements.append((statement, payload))
    for step in await session.scalars(
        select(Step).where(Step.case_id.in_(ids), Step.name == "MONEY_TRACED").order_by(Step.id)
    ):
        files[step.case_id].traces.append(step)  # type: ignore[index]
    costs = await session.execute(
        select(LlmCall.case_id, func.sum(LlmCall.cost_usd))
        .where(LlmCall.case_id.in_(ids))
        .group_by(LlmCall.case_id)
    )
    for case_id, cost in costs:
        files[case_id].cost_usd = cost
    for run_id in run_ids:
        await _load_graph(session, run_id, [f for f in files.values() if f.run.id == run_id])
    return list(files.values())


async def _load_graph(session: AsyncSession, run_id: int, files: list[CaseFile]) -> None:
    names = {
        name
        for file in files
        for name in [
            *file.trail_accounts, file.trail.get("source"), file.case.account_id,
            *(freeze.account_id for freeze in file.freezes),
            *(action.account_id for action in file.actions),
        ]
        if name
    }  # fmt: skip
    refs = {ref for file in files for ref in file.wanted_refs}
    nodes = {
        node.account_id: node
        for node in await session.scalars(
            select(AccountNode).where(
                AccountNode.run_id == run_id, AccountNode.account_id.in_(names)
            )
        )
    }
    edges = list(
        await session.scalars(
            select(TransferEdge).where(
                TransferEdge.run_id == run_id,
                or_(
                    TransferEdge.ref.in_(refs),
                    TransferEdge.from_account.in_(names)
                    & ((TransferEdge.to_bank == CASH) | TransferEdge.to_account.is_(None)),
                ),
            )
        )
    )
    for file in files:
        file.nodes = nodes
        wanted = file.wanted_refs
        file.edges = [e for e in edges if e.ref in wanted or e.from_account in file.trail_accounts]


async def city_now(session: AsyncSession, run: Run) -> datetime:
    """The city's clock, counted on from the last event. The portal never calls the city."""
    last = await session.scalar(
        select(InboxEvent).where(InboxEvent.run_id == run.id).order_by(InboxEvent.n.desc()).limit(1)
    )
    if run.status != RunStatus.RUNNING or last is None:
        return run.ends_at or (last.city_time if last else datetime.now(UTC))
    passed = (datetime.now(UTC) - last.received_at).total_seconds()
    now = last.city_time + timedelta(minutes=passed / (run.seconds_per_minute or 9))
    return min(now, run.ends_at) if run.ends_at else now
