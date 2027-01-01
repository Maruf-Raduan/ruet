"""Turns facts into signals for or against theft, for one account on the trail."""

from dataclasses import dataclass, field
from datetime import timedelta

from app.assess import weights as limits
from app.assess.behaviour import Behaviour, is_regular
from app.assess.weights import BAND_ORDER, WEIGHTS, Band
from app.city.schemas import FullAccount
from app.rules.schemas import UsualActivity
from app.trace.follow import AccountTrail

OWN_SIGNS = {"LEFT_QUICKLY", "FAR_BUSIER", "NEW_SENDERS", "OTHER_VICTIMS"}


@dataclass(frozen=True)
class Signal:
    name: str
    weight: int
    reason: str
    evidence: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class Claims:
    """What the caller says, after it was compared with the records."""

    story: str
    story_source: list[str]  # Ids of the messages and statements that tell it
    statement_ids: list[str]
    contradictions: list[str]  # The record says otherwise
    amount_differs: str | None
    story_changes: list[str]


def theft_signals(
    behaviour: Behaviour,
    trail: AccountTrail,
    claims: Claims,
    *,
    sender_band: Band | None,
    other_victims: list[str],
    usual: UsualActivity | None,
) -> list[Signal]:
    w, account = WEIGHTS, behaviour.account
    signals: list[Signal] = []

    def add(name: str, weight: int, reason: str, evidence: list[str] | None = None) -> None:
        signals.append(Signal(name, weight, reason, evidence or []))

    # The caller's story
    if claims.story in ("TRICKED", "NO_PERMISSION"):
        how = "a trick" if claims.story == "TRICKED" else "a payment without permission"
        add("STORY_OF_THEFT", w.story_of_theft, f"The caller describes {how}", claims.story_source)
        if claims.statement_ids and not claims.story_changes:
            add("STORY_CONFIRMED", w.story_confirmed,
                "The caller repeated the same story when asked", claims.statement_ids)  # fmt: skip
    if claims.story == "TRADE_DISPUTE":
        add(
            "TRADE_DISPUTE",
            w.trade_dispute,
            "The caller describes a quarrel over goods, not a theft",
            claims.story_source,
        )
    for text in claims.contradictions:
        add("RECORD_CONTRADICTS", w.record_contradicts, text)
    if claims.amount_differs:
        add("AMOUNT_DIFFERS", w.amount_differs, claims.amount_differs)
    for text in claims.story_changes:
        add("STORY_CHANGED", w.story_changed, f"The caller changed the story: {text}")

    # How the money got here
    first = trail.arrivals[0].transfer
    dealings = behaviour.dealings_with(first.from_account, first.at) if first.from_account else []
    listed = next((t for t in behaviour.transfers if t.ref == first.ref), None)
    if is_regular(dealings):
        add("LONG_HISTORY", w.long_history,
            f"The two accounts had {len(dealings)} transfers before, over more than a month",
            [t.ref for t in dealings[:5]])  # fmt: skip
    elif dealings:
        add(
            "DEALT_BEFORE",
            w.dealt_before,
            "The two accounts had dealt with each other before",
            [t.ref for t in dealings[:5]],
        )
    elif not dealings and not (listed and listed.dealt_before):
        add("NEVER_DEALT_BEFORE", w.never_dealt_before,
            "The two accounts never dealt with each other before", [first.ref])  # fmt: skip
    if trail.hops > 1 and sender_band is Band.HIGH:
        add("FROM_SUSPECT_ACCOUNT", w.from_suspect_account,
            "The money came on from an account we judge to be part of the theft",
            trail.evidence)  # fmt: skip
    if other_victims:
        add("OTHER_VICTIMS", w.other_victims,
            f"Stolen money of {len(other_victims)} other reported case(s) reached it",
            other_victims)  # fmt: skip

    signals += _account_signals(behaviour, usual)
    if isinstance(account, FullAccount) and account.sim_changed:
        if behaviour.now - account.sim_changed <= timedelta(days=7):
            add("SIM_CHANGED", w.sim_changed, "Its SIM was changed in the last week",
                [account.account_id])  # fmt: skip
    return signals


def _account_signals(behaviour: Behaviour, usual: UsualActivity | None) -> list[Signal]:
    """Signals from the account alone, whatever anybody says about it."""
    w, account_id = WEIGHTS, behaviour.account.account_id
    if behaviour.is_established_shop:
        return [Signal("ESTABLISHED_SHOP", w.established_shop,
                       f"A shop, {behaviour.age_days // 365} years old, trading as in other months",
                       [account_id])]  # fmt: skip
    if behaviour.is_steady_agent:
        return [Signal("STEADY_AGENT", w.steady_agent,
                       "An agent with a steady flow in both directions, as usual",
                       [account_id])]  # fmt: skip

    signals = []
    quick = behaviour.quick_exit()
    if quick:
        arrival, share = quick
        signals.append(Signal("LEFT_QUICKLY", w.left_quickly,
                              f"{share:.0%} of {arrival.amount} Tk left within an hour of arriving",
                              [arrival.ref]))  # fmt: skip
    past, day = behaviour.usual_month_in, behaviour.recent_in
    if day > 1.5 * past and day >= 2 * limits.NOTABLE_AMOUNT:
        weight, note = w.far_busier, ""
        if usual and usual.monthly_in and day <= usual.monthly_in:
            # An exception with a condition counts only when somebody has shown that it applies.
            if usual.valid_until and usual.conditions:
                note = f". Its type may get more only if: {usual.conditions}"
            else:
                weight, note = weight // 2, ", but that is still usual for its type of account"
        signals.append(
            Signal(
                "FAR_BUSIER",
                weight,
                f"Got {day} Tk in a day, against {past:.0f} Tk in an average month{note}",
                [account_id],
            )
        )
    if behaviour.was_quiet:
        signals.append(Signal("QUIET_BEFORE", w.quiet_before,
                              "Hardly used in the months before", [account_id]))  # fmt: skip
    senders = behaviour.new_senders()
    if len(senders) >= 2:
        weight = w.several_new_senders if len(senders) > 2 else w.two_new_senders
        signals.append(Signal("NEW_SENDERS", weight,
                              f"{len(senders)} people paid it for the first time in one day",
                              [t.ref for t in senders[:6]]))  # fmt: skip
    return signals


def score(signals: list[Signal]) -> int:
    return sum(signal.weight for signal in signals)


def band_of(signals: list[Signal]) -> Band:
    """No single signal is enough for more than LOW, whatever its weight. HIGH also needs a
    sign in the account's own behaviour: a caller's story alone can't make anyone a thief."""
    band = band_from(score(signals), sum(1 for signal in signals if signal.weight > 0))
    if band is Band.HIGH and not any(signal.name in OWN_SIGNS for signal in signals):
        return Band.MEDIUM
    return band


def band_from(total: int, supporting_signals: int) -> Band:
    if supporting_signals < 2:
        return Band.LOW
    if total >= WEIGHTS.high_from:
        return Band.HIGH
    return Band.MEDIUM if total >= WEIGHTS.medium_from else Band.LOW


def shifted(band: Band, shift: int) -> Band:
    """Move by one band at most."""
    step = max(-1, min(1, shift))
    return BAND_ORDER[max(0, min(2, BAND_ORDER.index(band) + step))]


def band_of_release(signals: list[Signal]) -> Band:
    """How well the records support lifting a freeze. One signal alone is not enough either."""
    return band_from(score(signals), sum(1 for signal in signals if signal.weight > 0))
