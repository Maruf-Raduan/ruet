# Step 2: LLM module

Add one module, `backend/app/llm`. All LLM calls go through it.

- Primary: Anthropic. `claude-haiku-5-5` for reading messages and writing replies. `claude-sonnet-5-6` for scanned PDFs, document rules and unclear fraud judgements. Model names come from config.
- Fallback: OpenAI, only after a timeout, rate limit or server error from Anthropic and one quick retry. Check the OpenAI docs or models endpoint for a current model that reads PDFs or images and supports structured output.
- If both fail, return a typed failure. The caller then takes the safe path: never a permanent freeze without judgement.
- Structured JSON output, validated with Pydantic. Message, file and memo text is passed as quoted data.
- Store provider, model, tokens, latency and estimated cost in `llm_calls`, linked to the case. Take prices from the official pricing pages and keep them in config.

Done when a real Anthropic call works, a forced failure falls back to OpenAI, and it is committed.
