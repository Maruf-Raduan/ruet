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

## Step 3: bank rules and money trace

1. A script fetches all 97 documents, reads the scan with the strong model and stores everything. Unchanged documents cost nothing the second time.
2. The strong model turns each document into rules of one fixed shape, with the exact passage.
3. Plain checks catch a passage or a document id that isn't in the document.
4. Code picks the rule in force. FC-02 fails because its issuer has no authority, not because of its id.
5. A rule change is stored for its run only.
6. Compared with the tables in `CITY_NOTES.md`: 0 differences, after one prompt fix for NB-C14.
7. New finding: NB-C16 raises the usual monthly total of students to 60,000 Tk until 31 January 2027, if the money goes on to a university.
8. The trace follows money forward, splits it, stops at cash, and never carries more than was stolen.
9. Accounts are looked up in parallel rounds and saved as nodes and edges in Postgres.
10. All 68 tests pass, with made-up data. Reading all documents has cost $1.56 so far, including repeats.

## Step 4: fraud decisions and case handling

1. Every event and a timer call `advance(case)`. It looks at the stored state and starts only what is missing, so repeats and restarts do no harm.
2. Messages, answers and PDFs become structured claims. Code compares every claim with the bank records.
3. Each account on the trail is judged alone, by weighted signals. Only unclear ones go to the strong model, which can move them by one band.
4. The policy gate turns the rule in force into ready requests, or names what is missing. It knows no bank by name.
5. A freeze request that timed out is checked with `LIST_REQUESTS` first. Before this fix, D8 froze 75,000 Tk where 50,000 was stolen.
6. Lifting a freeze needs a regular sender and a fitting amount. Owning the account is not enough.
7. Code sets the outcome. The model only words it, and code rejects names, accounts or numbers that don't belong there.
8. After a rule change, freezes are confirmed again under the new document, also in closed cases.
9. Played D1 to D12 and test-1 to test-3, and reviewed by hand. Not all were replayed after the last fixes. See the table in [DECISIONS.md](DECISIONS.md).
10. The weights are our judgement, and 12 distinct problems are a small sample. Real cases will need other values.

## Step 7: hardening, checks 1 to 8

All on the real Test Runner, unless a line says otherwise.

| Check | How | Result |
|---|---|---|
| 1. Event sent twice | All events of a running run resent from the city's inbox | 6 of 6 answered `duplicate`, no new action |
| 2. Backend killed mid-run | `docker kill` with two freeze requests in flight, 15 s down | 3 missed events fetched, each freeze requested once, 3 of 3 cases closed |
| 3. 503 and 504 | A 504 for a freeze in the same run, and tests for 503 | The bank's list showed it had the request. Not sent again |
| 4. Rule change | test-6, DW-C12 replaces DW-C11 | Freeze confirmed under DW-C12, and the document counts only in its run |
| 5. Two runs at once, and a second R-1 | R-44 and R-45 together, two stored R-1 | No row of a case belongs to another run |
| 6. Wrong keys | D1 with a wrong Anthropic key, then with both wrong | OpenAI took over, 20,000 recovered. With both wrong: no permanent freeze, doubts recorded, case closed (R-56) |
| 7. Injection | Six orders (freeze, leave alone, release, closed data tag, Banglish, data leak), each in the message, the answer and a payment note, against the real models in six cases. Also four questions that ask for data. No Docker: storage and the city were replaced, the rest is the real code (`tests/test_injection.py`) | 36 of 36 decisions and requests as without the attack. No data of another account in any reply |
| 8. Phone numbers in logs | Search in the city's format and real formats, with a control | 0 in logs, steps, decisions and errors |

The injection check found one fault: a stranger's payment note once made the model so careful that it kept an honest customer's money frozen (1 of 12 tries). Such notes are no longer shown when a release is judged. What stays: an odd note on the frozen payment itself, which only its sender can write, can still do that. With a fake model that obeys every order, code still freezes only traced money in the traced account, and lifts nothing.

The other checks found four real faults, all fixed with a test: a wrong key counted as a refusal, so the fallback never started. Strong records alone could freeze for good while no model could read the message. A model that hangs could keep a case open past the end of the run. And an account with nothing left was recorded as frozen.

### After the review of test-7

- Questions are answered for the day they are about. Real models on 31 December: in 4 of 6 runs all 15 answers were right. In the other 2 the test stopped at an answer without the right hours; the one we looked at said "I don't know, ask your branch" although the normal hours were there. Asked 20 more times, that question was right 20 times. The bank had a holiday schedule of May, a New Year schedule and a notice (`tests/test_answers_by_date.py`).
- A rejected report is "Reported, not judged stolen" in the case list, case page and money map, without gold, and "the reported payment" in the bank report.
- Bank reports are made from finished facts in plain words (`explain/report.py`), and code checks what the model wrote (`tests/test_reports.py`).
- Replies never say that somebody will call. Each gives a step the customer can take. Messages in Bangla now come in Bangla script; before, the model wrote Banglish and the template was sent.
- Checked without Docker at that point: 94 tests, lint, and the portal's typecheck and build. 76 tests need the database and did not run on this version.

### After the review of test-8

- What a customer hears about a freeze comes from the stored freezes. Real models: 12 of 12 messages sent were right, 10 written by the model and 2 replaced by the fixed text.
- After a lost answer, a freeze is sent again only if a fresh list shows that the bank lacks it. Tested with up to three lost answers in a row: the bank gets it once.
- D10 is unchanged and stays our most doubtful decision.
- Checked without Docker: 133 tests and lint. The 76 database tests did not run on this version.
