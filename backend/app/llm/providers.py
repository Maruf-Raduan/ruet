"""One class for each provider. Both turn a Prompt into a checked answer or a ProviderError."""

import base64
from typing import Any, Protocol

import anthropic
import openai
from pydantic import BaseModel, ValidationError

from app.llm.quoting import quote_data, system_text
from app.llm.types import CallStatus, Prompt, ProviderError, Tier, Usage

EFFORT = {Tier.SMALL: "low", Tier.STRONG: "medium"}


class Provider(Protocol):
    name: str

    def model_for(self, tier: Tier) -> str: ...

    async def ask[Answer: BaseModel](self, prompt: Prompt[Answer]) -> tuple[Answer, Usage]: ...


def _encode(content: bytes) -> str:
    return base64.standard_b64encode(content).decode()


class AnthropicProvider:
    name = "anthropic"

    def __init__(self, api_key: str, models: dict[Tier, str], base_url: str | None = None) -> None:
        # We retry ourselves, so that every attempt is recorded.
        self._client = anthropic.AsyncAnthropic(api_key=api_key, base_url=base_url, max_retries=0)
        self._models = models

    def model_for(self, tier: Tier) -> str:
        return self._models[tier]

    async def ask[Answer: BaseModel](self, prompt: Prompt[Answer]) -> tuple[Answer, Usage]:
        content: list[Any] = [
            {
                "type": "document",
                "title": pdf.name,
                "source": {
                    "type": "base64",
                    "media_type": "application/pdf",
                    "data": _encode(pdf.content),
                },
            }
            for pdf in prompt.pdfs
        ]
        content.append({"type": "text", "text": quote_data(prompt.data)})
        try:
            reply = await self._client.messages.create(
                model=self.model_for(prompt.tier),
                max_tokens=prompt.max_tokens,
                system=system_text(prompt.instructions),
                messages=[{"role": "user", "content": content}],
                output_config={
                    "effort": EFFORT[prompt.tier],
                    "format": {
                        "type": "json_schema",
                        "schema": anthropic.transform_schema(prompt.answer),
                    },
                },
                timeout=prompt.timeout,
            )
        except (anthropic.APIConnectionError, anthropic.APIStatusError) as error:
            raise _provider_error(error) from error

        used = reply.usage
        cached = used.cache_read_input_tokens or 0
        usage = Usage(
            input_tokens=used.input_tokens + cached + (used.cache_creation_input_tokens or 0),
            cached_tokens=cached,
            output_tokens=used.output_tokens,
        )
        if reply.stop_reason == "refusal":
            raise ProviderError(CallStatus.REFUSED, "The model refused", usage)
        if reply.stop_reason != "end_turn":
            raise ProviderError(CallStatus.BAD_OUTPUT, f"Stopped: {reply.stop_reason}", usage)
        text = "".join(block.text for block in reply.content if block.type == "text")
        try:
            return prompt.answer.model_validate_json(text), usage
        except ValidationError as error:
            raise _bad_output(error, usage) from error


class OpenAiProvider:
    name = "openai"

    def __init__(self, api_key: str, models: dict[Tier, str], base_url: str | None = None) -> None:
        self._client = openai.AsyncOpenAI(api_key=api_key, base_url=base_url, max_retries=0)
        self._models = models

    def model_for(self, tier: Tier) -> str:
        return self._models[tier]

    async def ask[Answer: BaseModel](self, prompt: Prompt[Answer]) -> tuple[Answer, Usage]:
        content: list[Any] = [
            {
                "type": "input_file",
                "filename": pdf.name,
                "file_data": f"data:application/pdf;base64,{_encode(pdf.content)}",
            }
            for pdf in prompt.pdfs
        ]
        content.append({"type": "input_text", "text": quote_data(prompt.data)})
        try:
            reply = await self._client.responses.parse(
                model=self.model_for(prompt.tier),
                instructions=system_text(prompt.instructions),
                input=[{"role": "user", "content": content}],
                text_format=prompt.answer,
                max_output_tokens=prompt.max_tokens,
                reasoning={"effort": EFFORT[prompt.tier]},
                store=False,
                timeout=prompt.timeout,
            )
        except (openai.APIConnectionError, openai.APIStatusError) as error:
            raise _provider_error(error) from error
        except ValidationError as error:
            raise _bad_output(error) from error

        usage = Usage()
        if reply.usage:
            usage = Usage(
                input_tokens=reply.usage.input_tokens,
                cached_tokens=reply.usage.input_tokens_details.cached_tokens,
                output_tokens=reply.usage.output_tokens,
            )
        if reply.output_parsed is None:
            raise ProviderError(CallStatus.BAD_OUTPUT, f"No answer: {reply.status}", usage)
        return reply.output_parsed, usage


def _provider_error(error: Exception) -> ProviderError:
    """UNAVAILABLE if the other provider can help: an outage, or a problem with our key, bill or
    model name here. The rest is about the question itself, so it counts as refused."""
    status = getattr(error, "status_code", None)
    passing = status is None or status in (401, 402, 403, 404, 408, 409, 429) or status >= 500
    reason = f"{type(error).__name__} {status or ''}".strip()
    return ProviderError(CallStatus.UNAVAILABLE if passing else CallStatus.REFUSED, reason)


def _bad_output(error: ValidationError, usage: Usage | None = None) -> ProviderError:
    # Only the places of the mistakes: the values could hold personal data.
    places = ", ".join(".".join(map(str, item["loc"])) for item in error.errors()[:5])
    return ProviderError(CallStatus.BAD_OUTPUT, f"Does not match the schema: {places}", usage)
