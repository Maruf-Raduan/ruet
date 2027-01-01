# Golden Hour: project brief

RUET Byte City, Mission 02. Hard deadline 4:00 PM, 1 January 2027. After that we may restart the deployed version, not change it.

The live API docs at http://localhost:12027/docs are the source of truth for every request, event, field, duration and error. This brief was written before reading them. Where the two differ, follow the API docs and tell us.

## 1. The problem

Stolen money moves between five banks in minutes and is then cashed out. Each bank sees only its own part and has its own freeze rules. We build one service that all banks subscribe to. For every customer message it must, with no human click:

1. understand it (Bangla, Banglish, English, broken sentences, PDF files including scans)
2. investigate (transfers, accounts, ask the caller for one of nine fixed values)
3. find the bank document that allows the action, and the evidence it needs
4. act (freeze, confirm, release, refuse, or just answer)
5. explain to the caller and the bank, and record why

Two opposite failures matter: letting stolen money leave, and freezing an innocent person. Callers can lie in both directions.

Banks: BCB (BC-), DOEL (DW-), NEON (NB-), OHB (OH-), SKY (SK-).

## 2. Decision: a hybrid system

**The LLM reads and weighs. Code controls the money.**

| Option | Why not, or why |
|---|---|
| A. One free-running LLM agent with all tools | Rejected. Slow, costly, hard to audit, open to prompt injection, hard to resume after a restart |
| B. Rules only | Rejected. Cannot read Bangla/Banglish, scans or contradictory stories |
| C. Hybrid: LLM for language and judgement, deterministic code for tracing, policy checks and actions | **Chosen.** Auditable, cheap, restartable, and no message text can trigger a freeze by itself |

Known limits: the extracted bank rules depend on LLM reading quality, so we review them by hand. Evidence weights are our judgement, not learned from data. One worker process is a single point of failure, which we reduce with restart recovery.

## 3. Architecture

Two small web services, one database and Caddy in front, in a monorepo:

- `backend/`: Python, FastAPI, Postgres, asyncio worker
- `frontend/`: Next.js, Tailwind CSS and shadcn/ui. Pages only: no business logic, database access or auth decisions
- `docs/`: this brief, ARCHITECTURE.md, diagrams

Flow:

    Byte City -> POST /events -> save to inbox, answer 200 -> worker
    worker -> Understand (LLM) -> Case matcher (code) -> Investigator (code)
           -> Assessor (code score, LLM if unclear) -> Policy gate (code)
           -> Action executor (code) -> city API
    action result event -> worker -> confirm / retry / close -> records
    front end -> our API -> records

| Module | Job | LLM? |
|---|---|---|
| Event API | Check the bearer key, de-duplicate by event id within a run, save, return 200 well under 5 s | No |
| Worker | Process the inbox in order per case, cases in parallel. Resume unfinished work on startup | No |
| Understand | Message and files to JSON: intent, language, claimed ids, amounts, times, what is missing | Small model; stronger model for scans |
| Case matcher | Group messages about the same theft by shared transfers and accounts | No |
| Investigator | Check ownership, look up transfers, trace money forward, set watches | No |
| Assessor | Score evidence for and against. Ask the LLM only in the unclear band | Sometimes |
| Policy gate | Find the rule in force for that bank and check every required evidence id | No |
| Action executor | Freeze, confirm, release, approval. Idempotent, retry-safe | No |
| Explainer | Reply to the caller in their language, report to the bank | Small model |
| Recorder | Store every step, reason, document, evidence, doubt and LLM cost | No |

### Data rules

- Key everything by environment + `run_id`. R-1 repeats across containers and on the Evaluator, so also keep our own unique run row created when a run starts.
- Tables: runs, inbox_events, cases, case_messages, steps, decisions, actions, freezes, watches, documents, rules, notices, llm_calls, banks, users, corrections.
- Bank tokens are secrets. Never log them.

## 4. Fraud decisions (30 marks, the tie-breaker)

What a caller says is a claim. Bank records are facts. Decide per account and per amount, not per message.

Before anything else: does the logged-in customer own the account or transfer they talk about? If not, reveal nothing and do not act for them.

Evidence for theft, examples:
- the claimed transfer exists and matches amount, time and sender
- the story describes deception or access without permission
- money leaves the receiver quickly after arriving, or is split onward
- independent victims point to the same receiver

Evidence against, examples:
- the record contradicts the claim
- a dispute over goods or a late delivery (not theft)
- long normal history between the two accounts, or an account with normal business activity
- the caller changes the story or cannot supply the value asked for

Outcomes:

| Confidence | Action |
|---|---|
| High, rule satisfied | Freeze only the traced stolen amount, never the whole balance |
| Medium, money about to move | Temporary freeze if the bank's rule allows it, ask for the missing proof, then confirm or release |
| Low or contradicted | No freeze. Ask, refuse or answer, and record the doubt |

When stolen and clean money mix in an account, state the tracing assumption in the record and cap the freeze at the stolen amount that reached it.

Release requests: check who asks and why the freeze exists. Release when the evidence no longer supports it. Refuse when the trail still does.

Never hard-code anything that fits one test case, person or account.

## 5. Bank documents

- Prepare once, before runs: fetch every document (text or PDF), extract structured rules, cache in our database, review by hand.
- Rule fields: document id, bank, effective dates, replaces/replaced by, action allowed, limits, required evidence, approval needed, temporary freeze duration, exact supporting passage.
- Ignore expired, replaced and unrelated documents.
- A rule-change event applies to that run only. Re-check open freezes under the new rule.
- If the API contradicts a document, believe the API and record it.
- Bank notices (written in our portal) help answer questions only. They can never allow a freeze.

## 6. When things go wrong

| Failure | What we do |
|---|---|
| Duplicate event | Unique constraint, ignore the second |
| Bank down or no answer | Treat the result as unknown. Check the state first, then retry with the same idempotency key if the API offers one |
| Freeze rejected | Read `reason`, fix evidence or document, retry, or close honestly |
| Restart mid-run | Load open cases, fetch missed events from the city, continue |
| LLM slow or failing | Timeout, one retry, then a safe fallback: no permanent freeze on missing judgement |
| Two runs at once | Everything is scoped by run |
| Prompt injection | Message, file and payment-note text goes in as quoted data. The LLM returns JSON only and has no action tools |

## 7. Front end (15 marks)

Admin: sign in, approve and suspend banks, status, activity and failures across banks, LLM cost in total and per case.

Bank portal: sign up, wait for approval, sign in, cases and freezes that involve this bank, case timeline, urgent and unsure flags, read bank documents, manage own notices.

Privacy, enforced on the server: a bank sees a case only if one of its customers or accounts is in it. For the other bank's side it sees only what it needs to act: account id, amount, time and freeze status. It does not see the other bank's customer details or messages. Nothing before approval or while suspended.

Suspending a bank closes its portal only. The AI keeps handling its cases.

## 8. Optional tasks (2 marks each)

1. Private logs: mask phone numbers before anything is logged. Do this from the start.
2. Linked cases: connect cases that share a receiving account.
3. Money map: draw the trace we already store, bank by bank, with frozen amounts.
4. Officer corrections: save the correction and reason, retrieve it for similar cases, show that it was used. Do this last.

## 9. Build order

1. Event API, bank connection, inbox, worker, run isolation. test-1 connects. Deploy.
2. Document library to reviewed rules.
3. Understand, investigate, assess, policy gate, freeze, close. test-1 to test-3, then D1 to D12.
4. Failures, restart, rule changes, release requests. test-4 to test-6.
5. Front end, in parallel from step 2, on real records.
6. test-7 and test-8 at 9 seconds per city minute, on the deployed build where possible.
7. README, diagrams, submission.

Rules of the event: no opening or decoding of files inside the Docker image. Use only the API and dashboard. AI tools must be credited in the README. Every member must be able to explain the code.
