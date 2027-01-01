from datetime import datetime
from typing import Any

from sqlalchemy import select

from app.city import schemas as city
from app.city.errors import CityError
from app.db import Sessions
from app.models import AccountNode, Run, TransferEdge
from app.trace.lookup import MoneyTracer

AT = [datetime.fromisoformat(f"2030-01-01T20:0{minute}:00+06:00") for minute in range(5)]


class FakeCity:
    """V pays M1 at an open bank. M1 pays H1 at a hidden bank, which pays two others."""

    def __init__(self) -> None:
        self.moves = {
            "T1": ("V", "AAA", "M1", "AAA", 9_000, AT[0]),
            "T2": ("M1", "AAA", "H1", "HID", 9_000, AT[1]),
            "T3": ("H1", "HID", "M2", "AAA", 5_000, AT[2]),
            "T4": ("H1", "HID", "H2", "HID", 4_000, AT[3]),
        }

    async def get_transfer(self, run: str, ref: str) -> city.Transfer:
        if ref == "T4":
            raise CityError(404, "TRANSFER_NOT_FOUND", "")
        source, source_bank, target, target_bank, amount, at = self.moves[ref]
        return city.Transfer(
            ref=ref, at=at, amount=amount, memo="", from_account=source, from_bank=source_bank,
            to_account=target, to_bank=target_bank,
        )  # fmt: skip

    async def get_account(self, run: str, account: str) -> Any:
        common = {"account_id": account, "type": "PERSONAL", "opened": "2025-01-01", "monthly": []}
        if account.startswith("H"):
            return city.LimitedAccount(view="LIMITED", bank="HID", own_freezes=[], **common)
        return city.FullAccount(
            view="FULL", bank="AAA", customer_id="C", owner="Somebody", phone="01XXX-999999",
            balance=5_000, freezes=[], **common,
        )  # fmt: skip

    async def get_account_transfers(self, run: str, account: str) -> city.AccountTransfers:
        items = []
        for ref, (source, source_bank, target, target_bank, amount, at) in self.moves.items():
            if account not in (source, target):
                continue
            outgoing = account == source
            items.append(
                city.AccountTransfer(
                    ref=ref,
                    at=at,
                    dir="OUT" if outgoing else "IN",
                    amount=amount,
                    other_bank=target_bank if outgoing else source_bank,
                    other=None if account.startswith("H") else target if outgoing else source,
                )  # fmt: skip
            )
        return city.AccountTransfers(account_id=account, transfers=items[::-1])


async def test_follows_through_a_hidden_bank_and_saves_the_graph(sessions: Sessions) -> None:
    async with sessions.begin() as session:
        run = Run(city_url="http://city", city_run_id="R-1")
        session.add(run)
    tracer = MoneyTracer(sessions, FakeCity(), run.id, "R-1")  # type: ignore[arg-type]
    for _ in range(2):  # A second trace must not store anything twice
        trail = await tracer.trace([await tracer.transfer("T1")])
    assert {name: account.remains for name, account in trail.accounts.items()} == {
        "M1": 0, "H1": 0, "M2": 5_000,
    }  # fmt: skip
    assert trail.lost_sight == 4_000

    async with sessions() as session:
        edges = {edge.ref: edge for edge in await session.scalars(select(TransferEdge))}
        nodes = list(await session.scalars(select(AccountNode)))
    assert set(edges) == {"T1", "T2", "T3", "T4"}
    assert edges["T3"].to_account == "M2" and edges["T4"].to_account is None
    assert len(nodes) == 3 and "999999" not in str([node.details for node in nodes])
