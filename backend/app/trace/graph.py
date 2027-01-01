"""The part of the city's money graph that one trace needs, in memory."""

from dataclasses import dataclass, field
from datetime import datetime

CASH = "CASH"


@dataclass(frozen=True)
class Transfer:
    """An account is None when its bank isn't connected and hides it."""

    ref: str
    at: datetime
    amount: int
    from_account: str | None
    from_bank: str
    to_account: str | None
    to_bank: str


@dataclass
class Ledger:
    """What we know of one account. `transfers` are in order, oldest first."""

    account_id: str
    bank: str
    transfers: list[Transfer]
    balance: int | None = None  # None at a bank that isn't connected

    def after(self, ref: str) -> list[Transfer]:
        """Transfers later than the given one. The list order decides within one minute."""
        for index, transfer in enumerate(self.transfers):
            if transfer.ref == ref:
                return self.transfers[index + 1 :]
        return []

    def own_money_before(self, ref: str) -> int | None:
        """The balance just before a transfer, worked back from the balance now."""
        if self.balance is None or all(transfer.ref != ref for transfer in self.transfers):
            return None
        balance = self.balance
        for transfer in reversed(self.transfers):
            incoming = transfer.to_account == self.account_id
            balance += -transfer.amount if incoming else transfer.amount
            if transfer.ref == ref:
                break
        return max(0, balance)


@dataclass
class Graph:
    ledgers: dict[str, Ledger] = field(default_factory=dict)
