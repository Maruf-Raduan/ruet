# Architecture

This describes what is built. [BRIEF.md](BRIEF.md) has the full design.

```mermaid
flowchart LR
    City[Byte City] -- events --> API[ingest/api]
    API -- save once --> DB[(Postgres)]
    API -. wake .-> Worker[worker]
    DB -- pending events --> Worker
    Worker --> Handlers[handlers]
    Handlers --> Client[city/client] -- requests --> City
    Handlers --> Recorder[records/recorder] --> DB
    Client -- missed events --> Worker
```

## Modules in `backend/app`

| Module | Job |
|---|---|
| `ingest/api.py` | `POST /events`: check the key, save, answer 200 |
| `ingest/store.py` | Save an event once, under the right run row |
| `worker/worker.py` | Find pending events, run lanes, retry, mark the result |
| `worker/lanes.py` | Decide which events must wait for each other |
| `worker/catch_up.py` | Fetch missed events from the city's inbox |
| `worker/handlers.py` | What to do for each kind of event |
| `city/client.py` | The only module that calls the city: types, limits, timeouts, retries |
| `llm/` | The only door to an LLM: quoting, schemas, retry, fallback, cost |
| `records/recorder.py` | The one way to write a step |
| `masking.py` | Hide phone numbers and secrets in logs and steps |
| `models.py` | Tables |

## Decisions

**The inbox table is the queue.** An event is saved before we answer 200, and stays `PENDING` until its work is done. A crash can't lose it. The price is that a handler can run twice, so handlers must be repeatable.

**Our own run row.** The city counts from R-1 again in every new container. If an event has a known run id and number but different content, it belongs to a new run. The same is true for an event numbered after `RUN_ENDED`. We then create a new row. All tables point to our row id.

**Catching up reads the whole inbox.** At startup we compare it with what we have, so we also notice a reused run id. We do the same when event numbers have a gap.

**Lanes.** A case uses the lane of the message that opened it. Its events run one after another, and other cases run beside it.

**Retries depend on what may have happened.**

| Answer | Meaning | What we do |
|---|---|---|
| 429, 503, no connection | It did not happen | Send it again with the same `Idempotency-Key` |
| 504, lost answer, other 5xx | It may have happened | Repeat only lookups and harmless requests. For an action, raise `CityOutcomeUnknown`, and the caller checks `LIST_REQUESTS` first |
| Other 4xx | Refused | Don't repeat. Record the reason |

**LLM calls.** Claude first, one quick retry, then OpenAI, but only after a timeout, rate limit or server error. If nothing works, the caller gets an `LlmFailure` and takes the safe path. Outside text is sent as JSON in a data tag, with every angle bracket escaped, and the model has no tools. Each attempt is saved in `llm_calls` with its cost.

**Secrets.** A bank token is deleted from our records as soon as the bank is connected.

## Limits

- Only one worker process may run. Lanes live in its memory, so a second process would do the same work twice.
- Tables are created at startup, without migrations. Changing an existing table needs a manual change or a new database.
- Customer text is stored as it arrived in `inbox_events`. Only logs and steps are masked.
