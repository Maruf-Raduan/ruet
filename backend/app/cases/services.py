"""What the case code needs to work, passed as one object."""

import asyncio
from collections import defaultdict
from dataclasses import dataclass, field

from app.cases.clock import CityClock
from app.city.client import CityClient
from app.db import Sessions
from app.llm.client import LlmClient


@dataclass
class Services:
    sessions: Sessions
    city: CityClient
    llm: LlmClient
    clock: CityClock
    case_locks: dict[int, asyncio.Lock] = field(default_factory=lambda: defaultdict(asyncio.Lock))
    # Matching a message to a case must not happen twice at once in a run.
    matching_locks: dict[int, asyncio.Lock] = field(
        default_factory=lambda: defaultdict(asyncio.Lock)
    )
