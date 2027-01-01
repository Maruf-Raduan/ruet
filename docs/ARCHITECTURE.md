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
    Handlers --> Advance[cases/advance]
    Timer[cases/timer] --> Advance
    Advance --> Assess[assess: signals, judge]
    Advance --> Gate[actions/gate: bank rules]
    Gate --> Executor[actions/executor] --> Client
    Advance --> Writer[explain: texts, privacy check]
    Handlers --> Recorder[records/recorder] --> DB
    Client -- missed events --> Worker
    Browser[Browser] --> Caddy
    Caddy -- pages --> Web[Next.js]
    Caddy -- /api --> Portal[portal API] --> DB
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
| `redis_store.py` | Optional Redis for the city request limit and wrong-password count. Without it, memory is used |
| `city/client.py` | The only module that calls the city: types, limits, timeouts, retries |
| `llm/` | The only door to an LLM: quoting, schemas, retry, fallback, cost |
| `rules/extract.py` | Strong model: document to rules. Plain checks catch invented passages |
| `rules/select.py` | Plain code: which rule is in force, following City Notice 1 |
| `rules/library.py` | Documents and rules in Postgres, with the rule changes of each run |
| `trace/follow.py` | Pure code: follow stolen money forward through a graph |
| `trace/lookup.py` | Look accounts up in parallel and save them as nodes and edges |
| `understand/` | Messages, answers and PDFs to structured claims |
| `cases/intake.py`, `matching.py` | New message: open a case, join one, close as duplicate, or reply |
| `cases/advance.py` | The one entry point for case work. Safe to call any number of times |
| `cases/theft.py`, `claim.py`, `linking.py` | Check the claim, trace, judge, act, link victims of one receiver |
| `cases/release.py` | Requests to lift a freeze: identity, source of the money, one step backwards |
| `cases/freezes.py` | Amounts, freezes, approvals, confirmations, renewals, watches |
| `cases/closing.py`, `explain/` | Outcome from numbers, texts from a model, checked by code. The strong model writes Bangla and Banglish, the small one English |
| `explain/freeze_claims.py` | Compares what a text says about a freeze with the stored freezes |
| `actions/bank_list.py` | Pure code: what a bank's list proves after a lost answer |
| `explain/report.py` | What a bank report may say: finished facts in plain words |
| `cases/questions.py` | Questions and account information, without a case. Answers for the date asked about |
| `cases/timer.py`, `clock.py` | City time, and a new look at open cases every two city minutes |
| `assess/` | Facts about an account, weighted signals, the strong model's view, a shadow regression model |
| `actions/gate.py` | The rule in force plus our evidence: ready requests, or what is missing |
| `actions/executor.py` | Start each action once, also after a crash or a lost answer |
| `records/recorder.py` | The one way to write a step |
| `portal/auth.py` | Sign up, sign in, sessions, and the checks every data route depends on |
| `portal/access.py` | Who may see what: one allow list for the other bank's side |
| `portal/case_file.py` | Turns stored rows into parts that each name the bank they belong to |
| `portal/cases.py` | Case list, case page, money map and freezes, cut by `access.py` |
| `portal/corrections.py` | Officer corrections, and how similar ones are found again |
| `portal/` other files | One file per page: admin, runs, documents, notices |
| `masking.py` | Hide phone numbers and secrets in logs and steps |
| `models.py` | Tables |

## Decisions

**Two services behind one address.** Caddy sends `/api/*`, `/events` and `/health` to FastAPI and the rest to Next.js. In development a Next.js rewrite does the same. The browser sees one origin, so the httpOnly session cookie works without CORS. Next.js only draws pages: every rule and every access check is in FastAPI, and Next.js has no API routes or server actions.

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

**LLM calls.** Claude first, one quick retry, then OpenAI, but only after a timeout, rate limit, server error, or a problem with our key or bill. If nothing works, the caller gets an `LlmFailure` and takes the safe path. Outside text is sent as JSON in a data tag, with every angle bracket escaped, and the model has no tools. Each attempt is saved in `llm_calls` with its cost.

**Bank rules are data.** The strong model reads each document once, into one fixed shape. Code picks the rule in force: valid issuer, own bank, already effective, not replaced, circular over manual, then later date. A topic (freeze, temporary freeze, confirm, release, channel) is decided separately, so a circular about temporary freezes leaves the normal freeze rule alone. A document from an unknown issuer fails the issuer check, and can't replace a real one. A rule change is stored with its run id, and other runs never see it.

**The money graph is in Postgres, not in a graph database.** Accounts are nodes and transfers are edges. One case touches a few dozen accounts, which fits in memory, and one database keeps recovery simple.

**Mixed money needs an assumption.** Payments of up to 5% of the stolen money come out of the account's own money while it lasts. Every other payment carries the stolen money first. Each step carries at most the stolen money still there. We chose this because people buy groceries while stolen money passes through, and a shop should not join the trail for that. Every trace states the assumption.

**Re-plan on every event.** There is no script per case. Every event and the timer call `advance(case)`. It loads the stored state, looks the accounts up again and starts only what is missing. One lock per case. Every action is saved before it is sent, under a key made from run, case, type and purpose, so a repeat finds the saved one. After a lost answer we ask the city which actions the case has.

**Who decides what.** Code finds facts and turns them into signals with a direction, a weight, a reason and evidence. The sum gives a band: HIGH from 60, MEDIUM from 35. One signal alone never gives more than LOW, and HIGH also needs a sign in the account's own behaviour, so a story alone can't freeze anybody for good. Only MEDIUM goes to the strong model, which can move it by one band and must name its doubts. HIGH is frozen. MEDIUM gets a temporary freeze if the bank has one. LOW gets none. The weights are our judgement, not learned, and live in `assess/weights.py`.

**Second opinion (shadow mode).** A logistic regression in `assess/regression.py` is trained on made-up cases from `assess/simulate.py`. Officers see its chance of theft next to the score. No decision uses it: its training data is our own assumptions, not real fraud. It leaves out SIM changes, because City Notice 2 says that one alone is no sign of fraud. The page shows it folded and last, and a test checks that only the portal reads it.

**Officers can correct us, but only as advice.** When an account is unclear, `_judge` looks for corrections by officers of the same bank on accounts with mostly the same signals, also from earlier runs. The model gets them as quoted data, and the decision saves which ones it was shown. They can't do more than the model can: move the band by one step. The policy gate comes after that and still wants the bank's proof. Accounts that code finds clear never reach the model, so a correction has no effect on them.

**The outcome comes from numbers.** Only permanent, active freezes count. The model words the message and the report. Code rejects a message that has another person's name, account or phone, a number that isn't in the facts, or the wrong script, and then uses a fixed text.

**Lifting a freeze needs more than owning the account.** The sender must have paid before, regularly and in a similar amount, and the explanation must fit: the source that the customer names must have sent this very payment, not just some earlier one. In doubt the freeze stays, because released money can be gone in minutes.

**The API wins over a document.** On the Test Runner a NEON temporary freeze ended after 20 minutes, while NB-C14 promises 30. So we renew early and record the difference.

**Access is decided in one place.** Every data route depends on a check that reads the session, the user and the bank's status fresh from the database, so a suspension works at once. `portal/access.py` holds an allow list of the fields a bank sees of another bank's side. A new field is hidden until someone adds it. Some texts mix the sides, such as the reason for a freeze at one bank that quotes another bank's customer. Such a decision lists every bank it rests on, and the others get it without the free text. A bank can be registered once: a second sign-up for it is refused, because its approval would let a stranger in.

**The case page shows the main steps first.** The service looks at a case again every few minutes, so most of a long timeline repeats itself. `components/case/main-steps.ts` keeps changed decisions, messages, actions and every failure. One button shows all steps. Nothing is removed on the server.

**Linked cases come from two places.** The case logic links thefts that reach the same account. `portal/cases.py` also links a request to lift a freeze with the thefts that lead to that account. A viewer sees only links to cases they may open.

**Secrets.** Passwords are stored as scrypt hashes, and sessions as hashes of a random cookie. A bank token is deleted from our records as soon as the bank is connected.

## Deployment

`deploy/docker-compose.yml` runs the server and is separate from the local `docker-compose.yml`.

- Only Caddy is open to the internet, on ports 80 and 443. It gets the HTTPS certificate itself and answers `/events` without a redirect. `/events`, `/api/*` and `/health` go to the backend, everything else to the Next.js service `web`.
- `web` starts with the first deployed version that has `frontend/Dockerfile`. Until then other paths answer 502 with a short text.
- The Test Runner is in the profile `test`. Its port is bound to the server's own loopback address, so it needs an SSH tunnel.
- Secrets are only in `~/golden-hour/.env` on the server. The deploy command sends committed files only.
- Before each restart the deploy builds an empty database with the new code and compares its tables with the real ones. If they differ, it recreates the real one and restores the prepared documents from a dump. After `--final`, or when the city is not our own Test Runner, it stops instead.
- The disk is small, so each container keeps at most 30 MB of logs, and every deploy removes unused images and build cache, never volumes.

## Limits

- Only one worker process may run. Lanes live in its memory, so a second process would do the same work twice.
- Two cases that trace money through one account share its balance. If one is faster, the other gets `INSUFFICIENT_BALANCE`, looks again and freezes what is left.
- The records don't say which payment a freeze is about. We take the latest one with the same amount.
- Tables are created at startup, without migrations. Changing an existing table needs a manual change or a new database.
- Customer text is stored as it arrived in `inbox_events`. Only logs and steps are masked.
