"""The shape every city event shares."""

import hashlib
import json
from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel

CONNECTION_CHECK = "CONNECTION_CHECK"


class EventKind(StrEnum):
    BANK_JOINED = "BANK_JOINED"
    RUN_STARTED = "RUN_STARTED"
    MESSAGE = "MESSAGE"
    ACTION_RESULT = "ACTION_RESULT"
    CALLER_UPDATE = "CALLER_UPDATE"
    TRANSFER_SEEN = "TRANSFER_SEEN"
    FREEZE_LAPSED = "FREEZE_LAPSED"
    RULE_CHANGE = "RULE_CHANGE"
    RUN_ENDED = "RUN_ENDED"


class EventEnvelope(BaseModel):
    run_id: str
    n: int
    kind: str
    at: datetime


def payload_hash(payload: dict[str, Any]) -> str:
    canonical = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()
