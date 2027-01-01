"""The only door to an LLM.

Order: the primary, one quick retry, then the fallback. The fallback is used only when the
primary is unavailable. The result is a checked answer or an LlmFailure, never an exception.
"""

import asyncio
import logging
import time

from pydantic import BaseModel

from app.config import Settings
from app.db import Sessions
from app.llm.pricing import cost_usd
from app.llm.providers import AnthropicProvider, OpenAiProvider, Provider
from app.llm.types import CallStatus, Link, LlmFailure, Prompt, ProviderError, Tier, Usage
from app.models import LlmCall

logger = logging.getLogger(__name__)

PRIMARY_ATTEMPTS = 2
RETRY_DELAY = 0.5


class LlmClient:
    def __init__(self, sessions: Sessions, primary: Provider, fallback: Provider) -> None:
        self._sessions = sessions
        self._primary = primary
        self._fallback = fallback

    async def ask[Answer: BaseModel](
        self, prompt: Prompt[Answer], link: Link | None = None
    ) -> Answer | LlmFailure:
        link = link or Link()
        failure = LlmFailure(CallStatus.UNAVAILABLE, "Not tried")
        for attempt in range(PRIMARY_ATTEMPTS):
            if attempt:
                await asyncio.sleep(RETRY_DELAY)
            answer = await self._try(self._primary, prompt, link)
            if not isinstance(answer, LlmFailure):
                return answer
            failure = answer
            if failure.status is CallStatus.REFUSED:
                return failure

        if failure.status is not CallStatus.UNAVAILABLE:
            return failure
        return await self._try(self._fallback, prompt, link)

    async def _try[Answer: BaseModel](
        self, provider: Provider, prompt: Prompt[Answer], link: Link
    ) -> Answer | LlmFailure:
        start = time.monotonic()
        answer: Answer | LlmFailure
        try:
            answer, usage = await provider.ask(prompt)
            status = CallStatus.OK
        except ProviderError as error:
            answer, usage, status = (
                LlmFailure(error.status, error.reason),
                error.usage,
                error.status,
            )
            logger.warning("%s failed for %s: %s", provider.name, prompt.purpose, error.reason)
        await self._save(provider, prompt, link, status, usage, time.monotonic() - start)
        return answer

    async def _save(
        self,
        provider: Provider,
        prompt: Prompt,
        link: Link,
        status: CallStatus,
        usage: Usage,
        seconds: float,
    ) -> None:
        model = provider.model_for(prompt.tier)
        async with self._sessions.begin() as session:
            session.add(
                LlmCall(
                    run_id=link.run_id,
                    case_id=link.case_id,
                    message_id=link.message_id,
                    purpose=prompt.purpose,
                    provider=provider.name,
                    model=model,
                    status=status,
                    input_tokens=usage.input_tokens,
                    cached_tokens=usage.cached_tokens,
                    output_tokens=usage.output_tokens,
                    cost_usd=cost_usd(model, usage),
                    latency_ms=round(seconds * 1000),
                )
            )


def create_llm(
    settings: Settings, sessions: Sessions, *, anthropic_base_url: str | None = None
) -> LlmClient:
    primary = AnthropicProvider(
        settings.anthropic_api_key.get_secret_value(),
        {
            Tier.SMALL: settings.anthropic_small_model,
            Tier.STRONG: settings.anthropic_strong_model,
        },
        anthropic_base_url,
    )
    fallback = OpenAiProvider(
        settings.openai_api_key.get_secret_value(),
        {Tier.SMALL: settings.openai_small_model, Tier.STRONG: settings.openai_strong_model},
    )
    return LlmClient(sessions, primary, fallback)
