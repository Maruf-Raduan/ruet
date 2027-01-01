"""Looks accounts up in the city, saves them as graph nodes and edges, and runs the trace."""

import asyncio
from collections.abc import Callable
from typing import Any

from sqlalchemy import func
from sqlalchemy.dialects.postgresql import insert

from app.city import schemas as city
from app.city.client import CityClient
from app.city.errors import CityError
from app.db import Sessions
from app.models import AccountNode, TransferEdge
from app.trace.follow import Holds, Trail, follow_money
from app.trace.graph import CASH, Graph, Ledger, Transfer


class MoneyTracer:
    """Lookups of one run. Money moves, so each trace starts with fresh lookups."""

    def __init__(
        self, sessions: Sessions, client: CityClient, run_id: int, city_run_id: str
    ) -> None:
        self._sessions = sessions
        self._city = client
        self._run_id = run_id
        self._city_run_id = city_run_id
        self.accounts: dict[str, city.FullAccount | city.LimitedAccount] = {}
        self.histories: dict[str, list[city.AccountTransfer]] = {}

    async def transfer(self, ref: str) -> Transfer:
        found = await self._city.get_transfer(self._city_run_id, ref)
        transfer = Transfer(
            ref=found.ref, at=found.at, amount=found.amount,
            from_account=found.from_account, from_bank=found.from_bank,
            to_account=found.to_account, to_bank=found.to_bank,
        )  # fmt: skip
        await self._save_edges([transfer], {found.ref: found.memo})
        return transfer

    async def trace(
        self,
        reported: list[Transfer],
        ends_trail: Callable[[str], bool] = lambda _: False,
        holds: Holds | None = None,
    ) -> Trail:
        """Follow the money, loading whole rounds of accounts side by side as they turn up.
        `ends_trail` is asked about each account once it has been looked up."""
        graph = Graph()
        stop_at: frozenset[str] = frozenset()
        while True:
            trail = follow_money(graph, reported, stop_at, holds)
            if not trail.missing:
                return trail
            ledgers = await asyncio.gather(*[self.ledger(name) for name in sorted(trail.missing)])
            graph.ledgers.update({ledger.account_id: ledger for ledger in ledgers})
            stop_at |= {ledger.account_id for ledger in ledgers if ends_trail(ledger.account_id)}

    async def ledger(self, account_id: str) -> Ledger:
        account, listed = await asyncio.gather(
            self._city.get_account(self._city_run_id, account_id),
            self._city.get_account_transfers(self._city_run_id, account_id),
        )
        self.accounts[account_id] = account
        self.histories[account_id] = listed.transfers
        transfers = list(
            await asyncio.gather(
                *[self._to_edge(account, item) for item in reversed(listed.transfers)]
            )
        )
        await self._save_node(account)
        await self._save_edges(transfers, {item.ref: item.memo for item in listed.transfers})
        balance = account.balance if isinstance(account, city.FullAccount) else None
        return Ledger(account_id, account.bank, transfers, balance)

    async def _to_edge(
        self, account: city.FullAccount | city.LimitedAccount, item: city.AccountTransfer
    ) -> Transfer:
        other = CASH if item.other_bank == CASH else item.other
        if other is None and item.dir == "OUT":
            other = await self._hidden_receiver(item.ref)
        incoming = item.dir == "IN"
        return Transfer(
            ref=item.ref,
            at=item.at,
            amount=item.amount,
            from_account=other if incoming else account.account_id,
            from_bank=item.other_bank if incoming else account.bank,
            to_account=account.account_id if incoming else other,
            to_bank=account.bank if incoming else item.other_bank,
        )

    async def _hidden_receiver(self, ref: str) -> str | None:
        """A bank that isn't connected hides the other account in its list. The transfer
        itself may still show it, for example when the receiver's bank is connected."""
        try:
            return (await self._city.get_transfer(self._city_run_id, ref)).to_account or None
        except CityError as error:
            if error.status in (403, 404):
                return None
            raise

    async def _save_node(self, account: city.FullAccount | city.LimitedAccount) -> None:
        values: dict[str, Any] = {
            "bank": account.bank,
            "details": account.model_dump(mode="json", exclude={"phone"}),
        }
        async with self._sessions.begin() as session:
            await session.execute(
                insert(AccountNode)
                .values(run_id=self._run_id, account_id=account.account_id, **values)
                .on_conflict_do_update(
                    index_elements=["run_id", "account_id"],
                    set_={**values, "seen_at": func.now()},
                )
            )

    async def _save_edges(self, transfers: list[Transfer], memos: dict[str, str | None]) -> None:
        if not transfers:
            return
        rows = [
            {"run_id": self._run_id, "memo": memos.get(transfer.ref), **vars(transfer)}
            for transfer in transfers
        ]
        statement = insert(TransferEdge).values(sorted(rows, key=lambda row: row["ref"]))
        new = statement.excluded
        async with self._sessions.begin() as session:
            # The other bank may show an account that the first one hid.
            await session.execute(
                statement.on_conflict_do_update(
                    index_elements=["run_id", "ref"],
                    set_={
                        "from_account": func.coalesce(TransferEdge.from_account, new.from_account),
                        "to_account": func.coalesce(TransferEdge.to_account, new.to_account),
                        "memo": func.coalesce(TransferEdge.memo, new.memo),
                    },
                )
            )
