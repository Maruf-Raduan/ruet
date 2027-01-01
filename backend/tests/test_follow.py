"""Made-up accounts and amounts. V is the victim; M1, M2 and so on receive the money."""

from datetime import datetime, timedelta

from app.trace.follow import follow_money
from app.trace.graph import CASH, Graph, Ledger, Transfer

START = datetime(2030, 1, 1, 20, 0)


def move(ref: str, minute: int, source: str | None, target: str | None, amount: int) -> Transfer:
    banks = [CASH if name == CASH else "BANK" for name in (source, target)]
    return Transfer(
        ref, START + timedelta(minutes=minute), amount, source, banks[0], target, banks[1]
    )


def graph(moves: list[Transfer], balances: dict[str, int | None]) -> Graph:
    """Ledgers for the named accounts, built from one list of transfers in time order."""
    return Graph(
        {
            name: Ledger(
                name, "BANK", [m for m in moves if name in (m.from_account, m.to_account)], balance
            )
            for name, balance in balances.items()
        }
    )


def test_money_that_stays_is_found_whole() -> None:
    moves = [move("T1", 0, "V", "M1", 9_000)]
    trail = follow_money(graph(moves, {"M1": 9_400}), [moves[0]])
    account = trail.accounts["M1"]
    assert (account.arrived, account.left, account.remains) == (9_000, 0, 9_000)
    assert account.evidence == ["T1"]


def test_split_over_two_accounts_with_a_commission_kept() -> None:
    moves = [
        move("T1", 0, "V", "M1", 70_000),
        move("T2", 3, "M1", "M2", 40_000),
        move("T3", 4, "M1", "M3", 26_000),
    ]
    trail = follow_money(graph(moves, {"M1": 4_500, "M2": 41_000, "M3": 26_000}), [moves[0]])
    remains = {name: account.remains for name, account in trail.accounts.items()}
    assert remains == {"M1": 4_000, "M2": 40_000, "M3": 26_000}
    assert trail.accounts["M2"].hops == 2


def test_each_hop_is_capped_at_the_stolen_amount() -> None:
    moves = [
        move("T0", -60, CASH, "M1", 50_000),
        move("T1", 0, "V", "M1", 10_000),
        move("T2", 5, "M1", "M2", 45_000),
    ]
    trail = follow_money(graph(moves, {"M1": 15_000, "M2": 45_000}), [moves[1]])
    assert trail.accounts["M2"].arrived == 10_000
    assert trail.accounts["M1"].remains == 0


def test_a_small_purchase_uses_own_money_but_only_while_it_lasts() -> None:
    moves = [
        move("T1", 0, "V", "M1", 20_000),
        move("T2", 2, "M1", "SHOP", 300),
        move("T3", 3, "M1", "SHOP", 300),
    ]
    trail = follow_money(graph(moves, {"M1": 19_800, "SHOP": 90_000}), [moves[0]])
    # 400 of own money covers the first purchase, not the second.
    assert trail.accounts["SHOP"].arrived == 300
    assert trail.accounts["M1"].remains == 19_700


def test_payments_before_the_theft_do_not_count() -> None:
    moves = [move("T0", -5, "M1", "M2", 8_000), move("T1", 0, "V", "M1", 8_000)]
    trail = follow_money(graph(moves, {"M1": 8_000, "M2": 8_000}), [moves[1]])
    assert set(trail.accounts) == {"M1"}


def test_the_list_order_decides_within_one_minute() -> None:
    moves = [move("T0", 0, "M1", "M2", 5_000), move("T1", 0, "V", "M1", 5_000)]
    assert set(follow_money(graph(moves, {"M1": 5_000}), [moves[1]]).accounts) == {"M1"}


def test_a_cycle_ends_and_keeps_the_total() -> None:
    moves = [
        move("T1", 0, "V", "M1", 6_000),
        move("T2", 1, "M1", "M2", 6_000),
        move("T3", 2, "M2", "M1", 6_000),
        move("T4", 3, "M1", "M2", 6_000),
    ]
    trail = follow_money(graph(moves, {"M1": 0, "M2": 6_000}), [moves[0]])
    assert trail.accounts["M1"].remains == 0
    assert trail.accounts["M2"].remains == 6_000


def test_cash_hidden_accounts_and_money_sent_back_are_counted() -> None:
    moves = [
        move("T1", 0, "V", "M1", 10_000),
        move("T2", 1, "M1", CASH, 5_000),
        move("T3", 2, "M1", None, 3_000),
        move("T4", 3, "M1", "V", 2_000),
    ]
    trail = follow_money(graph(moves, {"M1": None}), [moves[0]])
    assert (trail.cash_out, trail.lost_sight, trail.returned) == (5_000, 3_000, 2_000)
    assert trail.accounts["M1"].remains == 0


def test_unknown_accounts_are_asked_for_and_shops_end_the_trail() -> None:
    moves = [move("T1", 0, "V", "M1", 10_000), move("T2", 1, "M1", "SHOP", 10_000)]
    assert follow_money(Graph(), [moves[0]]).missing == {"M1"}
    assert follow_money(graph(moves, {"M1": 0}), [moves[0]]).missing == {"SHOP"}
    assert not follow_money(
        graph(moves, {"M1": 0}), [moves[0]], stop_at=frozenset({"SHOP"})
    ).missing


def test_remaining_money_is_never_more_than_the_balance() -> None:
    moves = [move("T1", 0, "V", "M1", 10_000)]
    assert follow_money(graph(moves, {"M1": 7_000}), [moves[0]]).accounts["M1"].remains == 7_000


def test_frozen_money_stays_where_it_is() -> None:
    moves = [move("T1", 0, "V", "M", 10_000), move("T2", 5, "M", CASH, 4_000)]
    ledgers = graph(moves, {"M": 10_000})
    assert follow_money(ledgers, moves[:1]).cash_out == 4_000
    held = follow_money(ledgers, moves[:1], holds={"M": [(moves[0].at, 10_000)]})
    assert (held.cash_out, held.accounts["M"].remains) == (0, 10_000)


def test_two_reported_transfers_are_followed_together() -> None:
    moves = [
        move("T1", 0, "V", "M1", 10_000),
        move("T2", 2, "V", "M1", 7_000),
        move("T3", 3, "M1", "M2", 16_000),
    ]
    trail = follow_money(graph(moves, {"M1": 1_000, "M2": 16_000}), moves[:2])
    assert trail.stolen == 17_000
    assert (trail.accounts["M1"].remains, trail.accounts["M2"].remains) == (1_000, 16_000)
