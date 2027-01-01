"""Makes up cases with a known truth, to train the regression model. No real data is used.

Each kind of case says how often each signal shows up in it. The numbers are our own
assumptions, so the model can only be as right as they are.
"""

import random

# Kind of case: (is it theft, how common it is, chance of each signal)
KINDS: dict[str, tuple[bool, int, dict[str, float]]] = {
    "new_mule_account": (True, 20, {
        "STORY_OF_THEFT": 0.9, "NEVER_DEALT_BEFORE": 0.95, "LEFT_QUICKLY": 0.8,
        "FAR_BUSIER": 0.7, "ABOVE_ITS_TYPE": 0.5, "QUIET_BEFORE": 0.7, "NEW_SENDERS": 0.6,
        "OTHER_VICTIMS": 0.35, "SIM_CHANGED": 0.15,
    }),
    "patient_thief": (True, 8, {
        "STORY_OF_THEFT": 0.85, "NEVER_DEALT_BEFORE": 0.8, "LEFT_QUICKLY": 0.15,
        "QUIET_BEFORE": 0.4, "NEW_SENDERS": 0.25, "OTHER_VICTIMS": 0.2,
    }),
    "taken_over_old_account": (True, 7, {
        "STORY_OF_THEFT": 0.85, "NEVER_DEALT_BEFORE": 0.85, "LEFT_QUICKLY": 0.75,
        "FAR_BUSIER": 0.6, "NEW_SENDERS": 0.4, "SIM_CHANGED": 0.6,
    }),
    "second_hop_of_theft": (True, 12, {
        "STORY_OF_THEFT": 0.85, "NEVER_DEALT_BEFORE": 0.7, "DEALT_BEFORE": 0.2,
        "FROM_SUSPECT_ACCOUNT": 0.85, "LEFT_QUICKLY": 0.7, "QUIET_BEFORE": 0.4,
        "FAR_BUSIER": 0.4,
    }),
    "established_shop": (False, 10, {
        "STORY_OF_THEFT": 0.5, "TRADE_DISPUTE": 0.3, "NEVER_DEALT_BEFORE": 0.6,
        "DEALT_BEFORE": 0.25, "ESTABLISHED_SHOP": 0.9, "RECORD_CONTRADICTS": 0.15,
    }),
    "steady_agent": (False, 7, {
        "STORY_OF_THEFT": 0.5, "NEVER_DEALT_BEFORE": 0.5, "DEALT_BEFORE": 0.3,
        "STEADY_AGENT": 0.9, "FROM_SUSPECT_ACCOUNT": 0.15,
    }),
    "quarrel_over_goods": (False, 10, {
        "STORY_OF_THEFT": 0.35, "TRADE_DISPUTE": 0.65, "DEALT_BEFORE": 0.4,
        "NEVER_DEALT_BEFORE": 0.5, "RECORD_CONTRADICTS": 0.25, "STORY_CHANGED": 0.2,
    }),
    "false_claim_on_someone_known": (False, 10, {
        "STORY_OF_THEFT": 0.9, "LONG_HISTORY": 0.75, "DEALT_BEFORE": 0.2,
        "RECORD_CONTRADICTS": 0.5, "STORY_CHANGED": 0.35, "AMOUNT_DIFFERS": 0.25,
    }),
    "new_seller_having_a_good_day": (False, 10, {
        "STORY_OF_THEFT": 0.35, "TRADE_DISPUTE": 0.3, "NEVER_DEALT_BEFORE": 0.85,
        "FAR_BUSIER": 0.7, "ABOVE_ITS_TYPE": 0.5, "NEW_SENDERS": 0.75,
        "LEFT_QUICKLY": 0.25, "QUIET_BEFORE": 0.35,
    }),
    "money_sent_by_mistake": (False, 6, {
        "NEVER_DEALT_BEFORE": 0.9, "LEFT_QUICKLY": 0.25, "STORY_OF_THEFT": 0.2,
        "STORY_CHANGED": 0.25, "AMOUNT_DIFFERS": 0.2,
    }),
}  # fmt: skip

OWN_ACCOUNT = {"LEFT_QUICKLY", "FAR_BUSIER", "ABOVE_ITS_TYPE", "QUIET_BEFORE", "NEW_SENDERS"}
NOISE = 0.02  # Any signal can also show up by chance


def simulate_case(rng: random.Random, names: list[str]) -> tuple[str, set[str], bool]:
    """One made-up case: its kind, the signals it shows and whether it is theft."""
    kinds = list(KINDS)
    kind = rng.choices(kinds, weights=[KINDS[k][1] for k in kinds])[0]
    theft, _, chances = KINDS[kind]
    found = {name for name in names if rng.random() < chances.get(name, NOISE)}
    # Keep only what the real signal code could produce together.
    if "LONG_HISTORY" in found:
        found -= {"DEALT_BEFORE", "NEVER_DEALT_BEFORE"}
    if "DEALT_BEFORE" in found:
        found.discard("NEVER_DEALT_BEFORE")
    if "TRADE_DISPUTE" in found:
        found.discard("STORY_OF_THEFT")
    if found & {"ESTABLISHED_SHOP", "STEADY_AGENT"}:
        found -= OWN_ACCOUNT
    if "STORY_OF_THEFT" in found and "STORY_CHANGED" not in found and rng.random() < 0.5:
        found.add("STORY_CONFIRMED")
    else:
        found.discard("STORY_CONFIRMED")
    return kind, found, theft
