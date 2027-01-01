"""Prices in US dollars for one million tokens, read on 1 January 2027 from
https://platform.claude.com/docs/en/about-claude/pricing and
https://developers.openai.com/api/docs/pricing
"""

from dataclasses import dataclass
from decimal import Decimal

from app.llm.types import Usage

MILLION = Decimal(1_000_000)


@dataclass(frozen=True)
class Price:
    input: Decimal
    cached: Decimal
    output: Decimal


@dataclass(frozen=True)
class ModelPrice:
    normal: Price
    long: Price | None = None  # Used for the whole request when the prompt is longer
    long_from: int = 0


def _price(input: str, cached: str, output: str) -> Price:
    return Price(Decimal(input), Decimal(cached), Decimal(output))


PRICES: dict[str, ModelPrice] = {
    "claude-haiku-5-5": ModelPrice(
        _price("0.10", "0.01", "0.50"), _price("0.50", "0.05", "2.50"), 100_000
    ),
    "claude-sonnet-5-6": ModelPrice(_price("2", "0.10", "10")),
    "gpt-6-luna": ModelPrice(
        _price("0.10", "0.01", "0.50"), _price("0.20", "0.02", "0.75"), 272_000
    ),
    "gpt-6.2-sol": ModelPrice(_price("2", "0.10", "10"), _price("4", "0.20", "15"), 272_000),
}


def cost_usd(model: str, usage: Usage) -> Decimal:
    """Estimated cost. A configured model must have a price, or this raises KeyError."""
    price = PRICES[model]
    is_long = price.long is not None and usage.input_tokens > price.long_from
    rate = price.long if is_long and price.long else price.normal
    fresh = usage.input_tokens - usage.cached_tokens
    return (
        fresh * rate.input + usage.cached_tokens * rate.cached + usage.output_tokens * rate.output
    ) / MILLION
