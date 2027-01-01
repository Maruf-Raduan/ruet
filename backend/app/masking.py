"""Removes phone numbers and secrets from anything we log or record."""

import logging
import re
from typing import Any

# Matches 01711234567, +880 1711-234567, Bangla digits, and the city's own 01XXX-110234.
_PHONE = re.compile(
    r"(?<![\w-])(?:\+?[8৮]{2}[\s-]?)?[0০][\s-]?[1১][\dXx]{3}[\s-]?\d{2}[\s-]?\d{4}(?!\d)"
)
_BEARER = re.compile(r"(?i)bearer\s+\S+")
_SECRET_FIELDS = {"token", "phone", "authorization", "city_key", "api_key", "password"}


def mask_text(text: str) -> str:
    return _BEARER.sub("Bearer [hidden]", _PHONE.sub("[phone]", text))


def mask_data(value: Any) -> Any:
    """Mask a JSON-like value, including every nested field."""
    if isinstance(value, str):
        return mask_text(value)
    if isinstance(value, dict):
        return {
            key: "[hidden]" if str(key).lower() in _SECRET_FIELDS and item else mask_data(item)
            for key, item in value.items()
        }
    if isinstance(value, list | tuple):
        return [mask_data(item) for item in value]
    return value


class MaskingFormatter(logging.Formatter):
    """Masks the finished line, so arguments and tracebacks are covered too."""

    def format(self, record: logging.LogRecord) -> str:
        return mask_text(super().format(record))


def configure_logging() -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(MaskingFormatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    logging.basicConfig(level=logging.INFO, handlers=[handler], force=True)
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        uvicorn_logger = logging.getLogger(name)
        uvicorn_logger.handlers.clear()
        uvicorn_logger.propagate = True
    logging.getLogger("httpx").setLevel(logging.WARNING)
