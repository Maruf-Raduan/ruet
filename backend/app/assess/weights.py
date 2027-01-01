"""Weights and limits of the assessment. They are our judgement, not learned from data."""

from enum import StrEnum

from pydantic_settings import BaseSettings, SettingsConfigDict


class Band(StrEnum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"


BAND_ORDER = [Band.LOW, Band.MEDIUM, Band.HIGH]


class Weights(BaseSettings):
    """Each value can be changed with an environment variable such as WEIGHT_STORY_OF_THEFT."""

    model_config = SettingsConfigDict(env_prefix="WEIGHT_")

    high_from: int = 60
    medium_from: int = 35

    # For theft
    story_of_theft: int = 25
    story_confirmed: int = 10
    left_quickly: int = 25
    far_busier: int = 15
    above_its_type: int = 10
    quiet_before: int = 10
    several_new_senders: int = 20
    two_new_senders: int = 10
    other_victims: int = 25
    never_dealt_before: int = 10
    from_suspect_account: int = 20
    sim_changed: int = 5

    # Against theft
    trade_dispute: int = -40
    record_contradicts: int = -30
    amount_differs: int = -10
    story_changed: int = -20
    long_history: int = -35
    dealt_before: int = -20
    established_shop: int = -60
    steady_agent: int = -50

    # For lifting a freeze
    regular_sender: int = 50
    amount_fits: int = 20
    source_named: int = 10

    # Against lifting a freeze
    first_time_sender: int = -30
    amount_unusual: int = -15
    source_does_not_fit: int = -20
    sender_suspect: int = -40
    reported_stolen: int = -60
    account_suspect: int = -25


WEIGHTS = Weights()

# What the signals count as quick, new, regular and so on.
QUICK_MINUTES = 60
QUICK_SHARE = 0.7
RECENT_HOURS = 24
NOTABLE_AMOUNT = 1_000
REGULAR_DEALINGS = 3
REGULAR_DAYS = 30
ESTABLISHED_DAYS = 180
ACTIVE_MONTHS = 3
ACTIVE_MONTH_COUNT = 10
SIM_HOURS = 72
