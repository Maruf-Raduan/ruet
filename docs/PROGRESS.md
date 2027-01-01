# Progress

## Step 1: foundation

1. `POST /events` checks the key, saves the event once and answers 200. The worker does the rest.
2. The inbox table is the queue, so a crash loses nothing.
3. Each run gets our own row, because the city counts from R-1 again in every container.
4. Events of one case run in order, and cases run side by side.
5. `BANK_JOINED` connects the bank, then its token is deleted from our records.
6. After a restart, missed events are fetched from the city's inbox.
7. The city client keeps to 10 requests a second per run, and never blindly repeats an action.
8. Every step goes through one recorder. Logs and steps hide phone numbers and secrets.
9. Checked on the real Test Runner: connection, test-1, a kill and restart mid-run, and a second R-1.
10. All 34 tests passed. There was no fraud logic yet.

## Step 2: LLM module

1. `backend/app/llm` is the only place that calls an LLM. Callers give a `Prompt` with a Pydantic answer type.
2. Small tier: Claude Haiku 5.5. Strong tier: Claude Sonnet 5.6. Names come from config.
3. Fallback: GPT-6 Luna and GPT-6.2 Sol, at the same prices. Both read PDFs and follow a schema.
4. The fallback starts only after an outage and one quick retry, not after a refusal or a bad answer.
5. If nothing works, the caller gets a typed `LlmFailure` and must take the safe path.
6. Outside text is quoted as escaped JSON, so it can't close its tag and pose as an instruction.
7. Every attempt is saved in `llm_calls`: model, tokens, time and estimated cost, linked to the case.
8. Prices come from the official pages and live in `pricing.py`.
9. Checked with real calls: a mixed-language message, a PDF, and a forced outage that reached OpenAI. An instruction hidden in the message was ignored.
10. All 42 tests pass. Limit: when Claude hangs, a small call waits up to two timeouts before the fallback.
