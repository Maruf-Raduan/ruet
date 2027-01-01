"""What goes into and comes out of the LLM module."""

from dataclasses import dataclass, field
from enum import StrEnum

from pydantic import BaseModel


class Tier(StrEnum):
    SMALL = "small"
    STRONG = "strong"


class CallStatus(StrEnum):
    OK = "OK"
    UNAVAILABLE = "UNAVAILABLE"  # Timeout, rate limit, server error or no connection
    BAD_OUTPUT = "BAD_OUTPUT"  # The answer did not match the schema
    REFUSED = "REFUSED"  # The model declined, or the provider rejected the request


@dataclass(frozen=True)
class Pdf:
    name: str
    content: bytes


@dataclass(frozen=True)
class Link:
    """What a call belongs to, so that its cost can be counted for a case."""

    run_id: int | None = None
    case_id: int | None = None
    message_id: str | None = None


@dataclass(frozen=True)
class Prompt[Answer: BaseModel]:
    """`instructions` are ours. `data` comes from outside and is only ever quoted."""

    purpose: str
    instructions: str
    answer: type[Answer]
    data: dict[str, object] = field(default_factory=dict)
    pdfs: tuple[Pdf, ...] = ()
    tier: Tier = Tier.SMALL
    timeout: float = 20.0
    max_tokens: int = 8000


@dataclass(frozen=True)
class Usage:
    input_tokens: int = 0  # All input tokens, cached ones included
    cached_tokens: int = 0
    output_tokens: int = 0


@dataclass(frozen=True)
class LlmFailure:
    """No usable answer. The caller must take the safe path."""

    status: CallStatus
    reason: str


class ProviderError(Exception):
    def __init__(self, status: CallStatus, reason: str, usage: Usage | None = None) -> None:
        super().__init__(reason)
        self.status = status
        self.reason = reason
        self.usage = usage or Usage()
