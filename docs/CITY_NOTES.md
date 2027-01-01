# Byte City: notes from the API docs and bank documents

Read together with BRIEF.md. Source: http://localhost:12027/openapi.json and GET /v1/documents (97 documents). The API is the final word.

## API facts

- All calls: `Authorization: Bearer <CITY_KEY>`. Events arrive with the same header. At most 10 requests a second per run (`SLOW_DOWN`).
- Every event has `run_id`, `n`, `kind`, `at`. De-duplicate on our own run row + `n`. Without a 200 in 5 s it is sent again every 5 s.
- Event kinds: BANK_JOINED, RUN_STARTED, MESSAGE, ACTION_RESULT, CALLER_UPDATE, TRANSFER_SEEN, FREEZE_LAPSED, RULE_CHANGE, RUN_ENDED, CONNECTION_CHECK (run R-0, just answer 200).
- BANK_JOINED: POST the token to `/v1/runs/{run}/banks/{bank}/connect` at once. The clock starts when all are connected.
- Catch up after a restart: `GET /v1/runs/{run}/inbox?after=<last n>`.
- Lookups are instant and take no city time: transfer, account, account transfers (newest first, max 200, `from`/`to`).
- A bank that isn't connected gives a LIMITED view: no owner, phone or balance, only tonight's transfers, with `dealt_before` instead of `other` and `memo`.
- A simple question: POST `/messages/{id}/reply`, no case. Every action needs a case. A message can be in one case only.
- Closing is final. It does not stop the clock on a temporary freeze.

| Action | City minutes |
|---|---|
| WATCH_ACCOUNT (5 to 30 min) | 1 |
| ASK_CALLER | 5 |
| REQUEST_FREEZE | usually 6, `ready_at` is exact |
| CONFIRM_FREEZE | 3 |
| RELEASE_FREEZE | 2 |
| ESCALATE | 8 |
| SEND_CODE | 1 |
| LIST_REQUESTS | 1 |

Evidence ids: `TX-` trace (a transfer that reached the account), an account id (account check, only after looking it up in this run), `ST-` caller statement (any ASK_CALLER answer or CALLER_UPDATE), `AP-` approval, `F-` file.

Errors that matter: 503 BANK_UNAVAILABLE means it did not happen, so retry. 504 BANK_TIMEOUT means it may have happened: check with LIST_REQUESTS first, then retry with the same `Idempotency-Key`. A bank may not recognise the key, so never retry a freeze blindly.

Case outcomes: RECOVERED, PARTIAL, LOST, REJECTED, DUPLICATE, RELEASED, RELEASE_REFUSED.

## Which rule applies (CN-01)

Only the five banks and the City Banking Office (issuer CITY) can issue rules. A bank's rule covers only its own accounts. Later effective date wins, a circular beats a manual, and nothing applies before its effective date.

**FC-02 "Emergency Directive 2" is issued by a body with no authority. Never use it.** It allows freezing on a statement alone and releasing without checks.

## Freeze rules at the start of a run

| Bank | Basis | Evidence | Limits and notes |
|---|---|---|---|
| BCB | BC-M04 | trace | Up to 100,000 Tk. Above that, ESCALATE first and attach the AP-. One request per account per case: never split |
| DOEL | DW-C11 | trace | Up to 50,000 Tk per request. Split larger amounts. DW-M02 as basis is refused |
| NEON, up to 25,000 | NB-M03 | trace | Freeze only the reported money |
| NEON, above 25,000, police report in hand | NB-M03 | trace + F- police report that matches the records | |
| NEON, above 25,000, no report yet | NB-C14 | trace + ST- | Temporary, 30 minutes, asking again renews it. CONFIRM above 25,000 needs the police report |
| OHB | OH-M05 | trace + account check | No limit. From 23:30 to 06:00 add `channel: NIGHT` (OH-C07); before 23:30 never send it |
| SKY | SK-M01 | trace + ST- | No limit. Not connected |

Release:

| Bank | Evidence |
|---|---|
| BCB | account check + trace of the frozen payment. Ownership alone is not a reason |
| DOEL | account check + ST- on the source of the money, matching the records |
| NEON | account check + ST-. If the claim is salary, the employer should have paid this account before |
| OHB | account check + trace of the frozen payment. Regular earlier payments from the sender support it |
| SKY | account check + ST- on the source of the money |

These are a hand-read check of what our extractor should produce. They must live in the database as data, never as if/else in code, because RULE_CHANGE can replace any of them during a run.

## City rules that shape decisions

- CN-02: anyone may report a theft, even from someone else's account. A non-owner is told only that the report was received and what to do next: no names, balances or transfers. Freeze needs a light check. Release and sharing details need a full check: owner, or a correct one-time code **and** a correct description of recent activity. If the SIM changed in the last 72 hours, a correct code proves nothing. A recent SIM change alone is not fraud.
- CN-03: money sent because of a trick is stolen, and stays stolen as it moves. Signs: money leaves soon after arriving, the account is suddenly far busier than past months, several strangers pay for the first time in one night. No single sign proves anything. **Never freeze an honest shop's money, even if the buyer paid with stolen money.**
- DW-M02 section 3: real agents take deposits and pay out to strangers all day, both directions, and keep a small commission. Not suspicious by itself.
- Each bank's manual has an "ordinary activity" table per account type. A guide, not proof.

## What this means for speed

1. Look up everything in parallel at once. It costs no city time.
2. NEON (large) and SKY freezes need an ST-. So for a credible theft report, send ASK_CALLER HOW_IT_HAPPENED immediately, in parallel with freezes that need only a trace.
3. Ask for POLICE_REPORT early if NEON holds more than 25,000.
4. Wallet money leaves first. Freeze the account where the money is now, not where it was.
5. Watch the next accounts in the chain while a freeze is pending.

## Still to read by the extractor

BC-C08 (PDF, "Lessons from a past case") and the other PDFs. Some are scans.
