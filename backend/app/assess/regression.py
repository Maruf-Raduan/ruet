"""Logistic regression over the theft signals, trained on simulated cases.

It runs in shadow mode: officers see its number next to the score, and no decision uses it.
Train again with `python -m app.assess.regression`.
"""

import json
import math
import random
from functools import lru_cache
from pathlib import Path

from app.assess.simulate import simulate_case

FEATURES = [
    "STORY_OF_THEFT", "STORY_CONFIRMED", "TRADE_DISPUTE", "RECORD_CONTRADICTS",
    "AMOUNT_DIFFERS", "STORY_CHANGED", "LONG_HISTORY", "DEALT_BEFORE", "NEVER_DEALT_BEFORE",
    "FROM_SUSPECT_ACCOUNT", "OTHER_VICTIMS", "ESTABLISHED_SHOP", "STEADY_AGENT",
    "LEFT_QUICKLY", "FAR_BUSIER", "ABOVE_ITS_TYPE", "QUIET_BEFORE", "NEW_SENDERS",
]  # fmt: skip
# City Notice 2: a recent SIM change alone is not a sign of fraud. So the model never learns it.
LEFT_OUT = {"SIM_CHANGED"}
MODEL_FILE = Path(__file__).with_name("regression.json")
TRAIN_CASES, TEST_CASES = 8_000, 2_000


def _sigmoid(value: float) -> float:
    return 1 / (1 + math.exp(-value))


def _probability(intercept: float, weights: dict[str, float], found: set[str]) -> float:
    return _sigmoid(intercept + sum(weights[name] for name in found))


def fit(
    cases: list[tuple[set[str], bool]], steps: int = 600, rate: float = 1.0, penalty: float = 0.001
) -> tuple[float, dict[str, float]]:
    """Plain gradient descent with a small L2 penalty. Same cases give the same model."""
    intercept, weights = 0.0, dict.fromkeys(FEATURES, 0.0)
    for _ in range(steps):
        total, slopes = 0.0, dict.fromkeys(FEATURES, 0.0)
        for found, theft in cases:
            error = _probability(intercept, weights, found) - theft
            total += error
            for name in found:
                slopes[name] += error
        intercept -= rate * total / len(cases)
        for name in FEATURES:
            weights[name] -= rate * (slopes[name] / len(cases) + penalty * weights[name])
    return intercept, weights


@lru_cache(maxsize=1)
def _model() -> tuple[float, dict[str, float]]:
    saved = json.loads(MODEL_FILE.read_text())
    return saved["intercept"], saved["weights"]


def theft_probability(names: set[str]) -> float | None:
    """None without signals, or for signals the model never saw (those of a release)."""
    names = names - LEFT_OUT
    if not names or not names <= set(FEATURES):
        return None
    return _probability(*_model(), names)


def _made_up(count: int, seed: int) -> list[tuple[set[str], bool]]:
    rng = random.Random(seed)
    return [simulate_case(rng, FEATURES)[1:] for _ in range(count)]


def train() -> dict:
    intercept, weights = fit(_made_up(TRAIN_CASES, seed=1))
    tests = _made_up(TEST_CASES, seed=2)
    right = sum((_probability(intercept, weights, found) >= 0.5) == theft for found, theft in tests)
    return {
        "trained_on": f"{TRAIN_CASES} simulated cases, no real data",
        "accuracy_on_simulated_test": round(right / TEST_CASES, 3),
        "intercept": round(intercept, 4),
        "weights": {name: round(value, 4) for name, value in weights.items()},
    }


if __name__ == "__main__":
    MODEL_FILE.write_text(json.dumps(train(), indent=2) + "\n")
    print(MODEL_FILE.read_text())
