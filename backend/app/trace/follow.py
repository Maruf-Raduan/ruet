"""Follows stolen money forward in time. Pure code: no network, database or LLM.

Money in an account is mixed, so we need an assumption, and we state it in every result:
- A small payment (up to SMALL_SHARE of the stolen money there) comes out of the account's
  own money, as long as that lasts. People buy groceries while stolen money passes through.
- Any other payment carries the stolen money first.
Each step carries at most the stolen money that is still in the account.
"""

import heapq
from dataclasses import dataclass, field
from datetime import datetime

from app.trace.graph import CASH, Graph, Transfer

SMALL_SHARE = 0.05
MAX_ACCOUNTS = 40

Holds = dict[str, list[tuple[datetime, int]]]  # Account to (frozen since, amount)

ASSUMPTION = (
    "Where stolen and own money mix, payments of up to 5% of the stolen money come out of the "
    "account's own money while it lasts. Every other payment carries the stolen money first."
)


@dataclass(frozen=True)
class StolenMove:
    """One transfer on the trail, with the stolen part of its amount."""

    transfer: Transfer
    stolen: int


@dataclass
class AccountTrail:
    account_id: str
    bank: str
    hops: int  # 1 for the account that got the money from the victim
    arrivals: list[StolenMove] = field(default_factory=list)
    departures: list[StolenMove] = field(default_factory=list)
    balance: int | None = None
    loaded: bool = False

    @property
    def arrived(self) -> int:
        return sum(move.stolen for move in self.arrivals)

    @property
    def left(self) -> int:
        return sum(move.stolen for move in self.departures)

    @property
    def remains(self) -> int:
        """Stolen money that is probably still there, never more than a balance we can see."""
        rest = self.arrived - self.left
        return rest if self.balance is None else min(rest, self.balance)

    @property
    def evidence(self) -> list[str]:
        return [move.transfer.ref for move in self.arrivals]


@dataclass
class Trail:
    source: str | None
    stolen: int
    accounts: dict[str, AccountTrail] = field(default_factory=dict)
    cash_out: int = 0
    lost_sight: int = 0  # Went to an account that its bank hides
    returned: int = 0  # Came back to the victim
    missing: set[str] = field(default_factory=set)  # Accounts whose transfers we still need
    cut_short: bool = False
    assumption: str = ASSUMPTION

    @property
    def moves(self) -> list[StolenMove]:
        return [move for account in self.accounts.values() for move in account.arrivals]


def follow_money(
    graph: Graph,
    reported: list[Transfer],
    stop_at: frozenset[str] = frozenset(),
    holds: Holds | None = None,
) -> Trail:
    """Follow the reported transfers of one victim. The trail ends at cash, at `stop_at`
    (such as honest shops), at the victim, and at accounts we haven't loaded, which go
    into `missing`. Stolen money that `holds` names as frozen can't leave any more."""
    trail = Trail(reported[0].from_account, sum(transfer.amount for transfer in reported))
    own_money: dict[str, int] = {}
    stolen_refs = {transfer.ref for transfer in reported}
    queued = set(stolen_refs)
    # (time, entry number, transfer). The number keeps the list order within one minute.
    queue = [(transfer.at, number, transfer) for number, transfer in enumerate(reported)]
    heapq.heapify(queue)
    entries = len(queue)

    def arrive(transfer: Transfer, part: int, hops: int) -> None:
        nonlocal entries
        target = transfer.to_account
        if target == CASH or transfer.to_bank == CASH:
            trail.cash_out += part
            return
        if target is None:
            trail.lost_sight += part
            return
        if target == trail.source:
            trail.returned += part
            return
        account = trail.accounts.get(target)
        if account is None:
            if len(trail.accounts) >= MAX_ACCOUNTS:
                trail.cut_short = True
                trail.lost_sight += part
                return
            account = AccountTrail(target, transfer.to_bank, hops)
            trail.accounts[target] = account
        account.arrivals.append(StolenMove(transfer, part))

        ledger = graph.ledgers.get(target)
        if ledger is None:
            if target not in stop_at:
                trail.missing.add(target)
            return
        account.balance, account.loaded = ledger.balance, True
        if target in stop_at:
            return
        own_money.setdefault(target, ledger.own_money_before(transfer.ref) or 0)
        for later in ledger.after(transfer.ref):
            if later.from_account == target and later.ref not in queued:
                queued.add(later.ref)
                entries += 1
                heapq.heappush(queue, (later.at, entries, later))

    while queue:
        _, _, transfer = heapq.heappop(queue)
        if transfer.ref in stolen_refs:
            arrive(transfer, transfer.amount, 1)
            continue
        assert transfer.from_account is not None
        account = trail.accounts[transfer.from_account]
        frozen = sum(
            amount
            for since, amount in (holds or {}).get(account.account_id, [])
            if since <= transfer.at
        )
        in_account = account.arrived - account.left - frozen
        if in_account <= 0:
            continue
        own = own_money[account.account_id]
        if transfer.amount <= in_account * SMALL_SHARE and transfer.amount <= own:
            own_money[account.account_id] = own - transfer.amount
            continue
        part = min(transfer.amount, in_account)
        own_money[account.account_id] = max(0, own - (transfer.amount - part))
        account.departures.append(StolenMove(transfer, part))
        arrive(transfer, part, account.hops + 1)
    return trail
