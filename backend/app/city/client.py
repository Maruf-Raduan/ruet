"""The only module that talks to the city.

Retry rules:
- 429, 503 or no connection: the request did not happen, so we send it again.
- 504, a lost answer or another 5xx: it may have happened. We repeat it only when a
  repeat is harmless. Otherwise the caller gets CityOutcomeUnknown and must check first.
"""

import asyncio
import logging
from datetime import datetime
from typing import Any

import httpx
from pydantic import TypeAdapter

from app.city.errors import CityError, CityOutcomeUnknown, CityUnavailable
from app.city.rate_limit import RateLimiter
from app.city.schemas import (
    Account,
    AccountTransfers,
    ActionRequest,
    ActionStarted,
    ActionState,
    CloseCase,
    DocumentPage,
    Freeze,
    RunState,
    Transfer,
)

logger = logging.getLogger(__name__)

MAX_ATTEMPTS = 4
OUTSIDE_A_RUN = "documents"
_account_adapter: TypeAdapter[Account] = TypeAdapter(Account)


class CityClient:
    def __init__(
        self,
        base_url: str,
        key: str,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        first_retry_delay: float = 0.3,
    ) -> None:
        self._http = httpx.AsyncClient(
            base_url=base_url,
            headers={"Authorization": f"Bearer {key}"},
            timeout=httpx.Timeout(8.0, connect=3.0),
            transport=transport,
        )
        self._limiter = RateLimiter()
        self._first_retry_delay = first_retry_delay

    async def close(self) -> None:
        await self._http.aclose()

    # Runs

    async def connect_bank(self, run: str, bank: str, token: str) -> None:
        path = f"/v1/runs/{run}/banks/{bank}/connect"
        await self._send("POST", path, run, json={"token": token}, repeatable=True)

    async def get_run(self, run: str) -> RunState:
        return RunState.model_validate(await self._get(f"/v1/runs/{run}", run))

    async def get_inbox(self, run: str, after: int = 0) -> list[dict[str, Any]]:
        answer = await self._get(f"/v1/runs/{run}/inbox", run, {"after": after})
        return answer["events"]

    # Documents and files

    async def list_documents(self, run: str | None = None, offset: int = 0) -> DocumentPage:
        path = f"/v1/runs/{run}/documents" if run else "/v1/documents"
        answer = await self._get(path, run or OUTSIDE_A_RUN, {"limit": 50, "offset": offset})
        return DocumentPage.model_validate(answer)

    async def download_document(self, document: str) -> bytes:
        response = await self._send("GET", f"/v1/documents/{document}/file", OUTSIDE_A_RUN)
        return response.content

    async def download_file(self, run: str, file: str) -> bytes:
        return (await self._send("GET", f"/v1/runs/{run}/files/{file}", run)).content

    # Lookups

    async def get_transfer(self, run: str, transfer: str) -> Transfer:
        answer = await self._get(f"/v1/runs/{run}/transfers/{transfer}", run)
        return Transfer.model_validate(answer)

    async def get_account(self, run: str, account: str) -> Account:
        answer = await self._get(f"/v1/runs/{run}/accounts/{account}", run)
        return _account_adapter.validate_python(answer)

    async def get_account_transfers(
        self, run: str, account: str, start: datetime | None = None, end: datetime | None = None
    ) -> AccountTransfers:
        times = {"from": start, "to": end}
        params = {name: time.isoformat() for name, time in times.items() if time}
        answer = await self._get(f"/v1/runs/{run}/accounts/{account}/transfers", run, params)
        return AccountTransfers.model_validate(answer)

    async def get_freeze(self, run: str, freeze: str) -> Freeze:
        return Freeze.model_validate(await self._get(f"/v1/runs/{run}/freezes/{freeze}", run))

    async def get_action(self, run: str, action: str) -> ActionState:
        return ActionState.model_validate(await self._get(f"/v1/runs/{run}/actions/{action}", run))

    # Messages, cases and actions

    async def reply(self, run: str, message: str, text: str) -> None:
        path = f"/v1/runs/{run}/messages/{message}/reply"
        await self._send("POST", path, run, json={"message": text})

    async def open_case(self, run: str, message_ids: list[str]) -> str:
        """Open a case, or return the case that an earlier lost request already opened."""
        try:
            response = await self._send(
                "POST", f"/v1/runs/{run}/cases", run,
                json={"message_ids": message_ids}, repeatable=True,
            )  # fmt: skip
        except CityError as error:
            if error.code == "MESSAGE_IN_CASE" and error.case_id:
                return error.case_id
            raise
        return response.json()["case_id"]

    async def add_message(self, run: str, case: str, message: str) -> None:
        path = f"/v1/runs/{run}/cases/{case}/messages"
        try:
            await self._send("POST", path, run, json={"message_id": message}, repeatable=True)
        except CityError as error:
            if error.code != "MESSAGE_IN_CASE" or error.case_id != case:
                raise

    async def start_action(
        self, run: str, case: str, action: ActionRequest, idempotency_key: str
    ) -> ActionStarted:
        """Start an action. After CityOutcomeUnknown, check before using the same key again."""
        response = await self._send(
            "POST",
            f"/v1/runs/{run}/cases/{case}/actions",
            run,
            json=action.model_dump(mode="json", exclude_none=True),
            headers={"Idempotency-Key": idempotency_key},
        )
        return ActionStarted.model_validate(response.json())

    async def close_case(self, run: str, case: str, closing: CloseCase) -> None:
        path = f"/v1/runs/{run}/cases/{case}/close"
        await self._send("POST", path, run, json=closing.model_dump(mode="json"))

    # Transport

    async def _get(self, path: str, run: str, params: dict[str, Any] | None = None) -> Any:
        return (await self._send("GET", path, run, params=params)).json()

    async def _send(
        self, method: str, path: str, run: str, *, repeatable: bool = False, **options: Any
    ) -> httpx.Response:
        repeatable = repeatable or method == "GET"
        for attempt in range(1, MAX_ATTEMPTS + 1):
            await self._limiter.wait(run)
            try:
                response = await self._http.request(method, path, **options)
                if response.is_success:
                    return response
                error = _read_error(response)
            except (httpx.ConnectError, httpx.ConnectTimeout) as failure:
                error = CityUnavailable(0, "NO_CONNECTION", type(failure).__name__)
            except httpx.TransportError as failure:
                error = CityOutcomeUnknown(0, "NO_ANSWER", type(failure).__name__)

            may_repeat = isinstance(error, CityUnavailable) or (
                isinstance(error, CityOutcomeUnknown) and repeatable
            )
            if not may_repeat or attempt == MAX_ATTEMPTS:
                raise error
            logger.warning("%s %s: %s, attempt %d", method, path, error.code, attempt)
            await asyncio.sleep(self._first_retry_delay * 2 ** (attempt - 1))
        raise AssertionError("unreachable")


def _read_error(response: httpx.Response) -> CityError:
    try:
        body = response.json()
    except ValueError:
        body = {}
    if not isinstance(body, dict):
        body = {}
    code = body.get("error", "UNKNOWN")
    if response.status_code in (429, 503):
        kind: type[CityError] = CityUnavailable
    elif response.status_code >= 500:
        kind = CityOutcomeUnknown
    else:
        kind = CityError
    return kind(response.status_code, code, body.get("message", ""), body.get("case_id"))
