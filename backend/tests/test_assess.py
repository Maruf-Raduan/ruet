from datetime import datetime, timedelta
from typing import Any

from app.assess.behaviour import Behaviour
from app.assess.signals import Claims, Signal, band_of, band_of_release, shifted, theft_signals
from app.assess.weights import Band
from app.city.schemas import AccountTransfer, FullAccount
from app.trace.follow import AccountTrail, StolenMove
from app.trace.graph import Transfer

NOW = datetime.fromisoformat("2027-01-01T23:20:00+06:00")
STOLEN = Transfer("TX-9", NOW - timedelta(minutes=30), 20_000, "BC-1", "BCB", "NB-2", "NEON")


def account(kind: str = "PERSONAL", month_in: int = 900, count: int = 2) -> FullAccount:
    months = [
        {"month": f"2026-{m:02}", "in": month_in, "out": month_in, "count": count}
        for m in range(7, 13)
    ]
    return FullAccount.model_validate({
        "view": "FULL", "account_id": "NB-2", "bank": "NEON", "type": kind,
        "opened": "2020-01-01", "monthly": months, "customer_id": "C-2", "owner": "Someone",
        "phone": "01XXX-000000", "balance": 500, "freezes": [],
    })  # fmt: skip


def item(ref: str, minutes_ago: float, way: str, amount: int, other: str = "BC-1") -> Any:
    return AccountTransfer(ref=ref, at=NOW - timedelta(minutes=minutes_ago), dir=way,
                           amount=amount, other_bank="BCB", other=other)  # fmt: skip


ARRIVED = item("TX-9", 30, "IN", 20_000)


def signals(transfers: list[Any], details: FullAccount | None = None, **claims: Any) -> Any:
    told = {
        "story": "TRICKED",
        "story_source": ["MSG-1"],
        "statement_ids": [],
        "contradictions": [],
        "amount_differs": None,
        "story_changes": [],
        **claims,
    }
    trail = AccountTrail("NB-2", "NEON", 1, [StolenMove(STOLEN, 20_000)])
    behaviour = Behaviour(details or account(), transfers, NOW)
    return theft_signals(behaviour, trail, Claims(**told), sender_band=None,
                         other_victims=[], usual=None)  # fmt: skip


def names(found: list[Signal]) -> set[str]:
    return {signal.name for signal in found}


def test_money_that_leaves_at_once_from_a_quiet_account_is_high() -> None:
    found = signals([item("TX-10", 25, "OUT", 19_500, "NB-3"), ARRIVED])
    assert {"LEFT_QUICKLY", "FAR_BUSIER", "QUIET_BEFORE", "NEVER_DEALT_BEFORE"} <= names(found)
    assert band_of(found) is Band.HIGH


def test_a_story_alone_never_makes_an_account_high() -> None:
    normal = account(month_in=30_000, count=12)
    found = signals([ARRIVED], normal, statement_ids=["ST-1"])
    assert names(found) == {"STORY_OF_THEFT", "STORY_CONFIRMED", "NEVER_DEALT_BEFORE"}
    assert band_of(found) is not Band.HIGH
    assert band_of([Signal("LEFT_QUICKLY", 99, "")]) is Band.LOW


def test_established_shop_is_low_even_if_the_buyer_says_theft() -> None:
    shop = account("BUSINESS", month_in=200_000, count=60)
    found = signals([ARRIVED], shop)
    assert "ESTABLISHED_SHOP" in names(found) and band_of(found) is Band.LOW


def test_real_agent_is_low_although_money_leaves_quickly() -> None:
    agent = account("AGENT", month_in=900_000, count=90)
    found = signals([item("TX-10", 25, "OUT", 19_000, "CASH"), ARRIVED], agent)
    assert "STEADY_AGENT" in names(found) and band_of(found) is Band.LOW


def test_dispute_and_history_count_against_theft() -> None:
    before = [item(f"TX-{n}", 60 * 24 * 20 * n, "IN", 15_000) for n in range(1, 5)]
    found = signals([ARRIVED, *before], story="TRADE_DISPUTE")
    assert {"TRADE_DISPUTE", "LONG_HISTORY"} <= names(found)
    assert band_of(found) is Band.LOW


def test_model_moves_one_band_at_most() -> None:
    assert shifted(Band.MEDIUM, 5) is Band.HIGH and shifted(Band.MEDIUM, -5) is Band.LOW


def test_release_needs_more_than_one_reason() -> None:
    assert band_of_release([Signal("REGULAR_SENDER", 99, "")]) is Band.LOW
    fits = [Signal("REGULAR_SENDER", 50, ""), Signal("AMOUNT_FITS", 20, "")]
    assert band_of_release(fits) is Band.HIGH
    assert band_of_release([*fits, Signal("REPORTED_STOLEN", -60, "")]) is Band.LOW
