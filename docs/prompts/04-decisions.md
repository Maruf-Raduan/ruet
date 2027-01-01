# Step 4: fraud decisions and case handling

This is the heart of the project (30 marks). Build it in the order below. Commit after each part.

## Core idea: re-plan on every event

Do not write one long script per message. Keep the full case state in Postgres. On every event for a case (message, action result, caller update, transfer seen, freeze lapsed, rule change) and on a timer, call one function: `advance(case)`. It reads the stored state, works out what is still missing, and starts only the actions that were not started before.

- One lock per case. Different cases run in parallel.
- Every action has a stable key made from our run, case, type, account and purpose. It is saved before the call and used as the Idempotency-Key.
- So a duplicate event or a restart is harmless: `advance` sees what was already done.

## A. Understand (`backend/app/understand`)

Small model, JSON only: intent (THEFT_REPORT, RELEASE_REQUEST, QUESTION, ACCOUNT_INFO_REQUEST, TRADE_DISPUTE, SPAM, OTHER), language, whose money it is (own or someone else's), claimed transfer ids, amounts, times, accounts, recipient, a one-line summary, what is missing, what is unclear. Handle Bangla digits, "85 hajar", "1 lakh". PDFs go to the stronger model and give structured facts that are compared with bank records.

## B. Match messages to cases (`backend/app/cases`)

- Same theft (same transfer, or the same victim account and matching amount and time): add the message to the open case. If that case is already closed, open one and close it as DUPLICATE.
- Different victims, same receiving account: separate cases, stored as linked.
- Questions and spam: reply only, no case.

## C. Verify the claim

1. Use `transfer_ref` if given, but check it: does the record show this sender, amount and time?
2. Without it, search recent outgoing transfers of the customer's own accounts. Use one only if it is the single clear match. Otherwise ask TRANSACTION_ID or AMOUNT_AND_TIME.
3. Someone may report a theft from another person's account. We may act on it, but we tell them only that the report was received and what to do next.

## D. Assess (`backend/app/assess`)

Judge every account on the trail separately, not only the first. Each signal has a direction, a weight from config, a plain reason and evidence ids.

For theft: caller describes a trick or access without permission; money left soon after arriving; account far busier than its own past months or its type's usual range; several first-time senders tonight; other victims name the same account; no earlier dealings between the two accounts.

Against: record contradicts the claim; dispute over goods or delay; long regular history between the two accounts; established shop selling normally; real agent with steady flow in both directions; caller changes the story.

Rules:
- No single signal is enough for a freeze.
- No verified transfer means no freeze.
- Never freeze an honest shop, even if the buyer's money was stolen.
- Bands HIGH, MEDIUM, LOW come from the score. Only MEDIUM goes to the stronger model, which can move it by one band at most and must give reasons and doubts. Record both the code's score and the model's view.

## E. Plan and act (`backend/app/actions`)

- Amount: the traced stolen money that probably remains in that account. Cap it at the unfrozen balance when we can see it. Never the whole balance.
- The policy gate takes the rule in force and returns either "ready" with basis and evidence, or exactly what is missing.
- Start together, do not wait in line: all freezes whose proof is ready, ASK_CALLER HOW_IT_HAPPENED for a credible theft report, ESCALATE where approval is needed, and WATCH_ACCOUNT on accounts where stolen money still sits.
- Ask POLICE_REPORT early if the rule will need it. Ask each thing once.
- Never split a request to get around a limit. Split only where the rule allows it.
- HIGH: freeze. MEDIUM: temporary freeze only if that bank's rule has one, then get the missing proof and confirm or release. LOW: no freeze; ask, refuse or answer.
- A temporary freeze: confirm it before it ends if the proof is there. Renew it if the theft is still credible and the proof is on its way. Otherwise release it or let it end, and record why.
- TRANSFER_SEEN: extend the trace and re-plan at once.

Rejection reasons: INSUFFICIENT_BALANCE means look again, trace where the money went, then freeze what remains. EVIDENCE_MISSING, POLICE_REPORT_REQUIRED, OVER_LIMIT, WRONG_CHANNEL: re-check the rule, fix the request, try once more. BASIS_INVALID: pick the rule again. DUPLICATE_REQUEST: check the earlier request with LIST_REQUESTS. Believe the API over the document and record it.

## F. Release requests

1. Full check first: the customer owns the account, or gives the right one-time code and describes recent activity correctly. If the SIM changed in the last 72 hours, the code proves nothing.
2. Ask SOURCE_OF_MONEY. Compare it with the records: has this sender paid before, does the amount fit?
3. Trace the frozen payment backwards. Is it stolen money?
4. Release with the evidence the rule needs, or close as RELEASE_REFUSED with the reason. If our own freeze was wrong, say so, release it and record the mistake.

## G. Questions

The small model picks relevant documents of the customer's own bank by title, then answers from their text and from that bank's active notices. Notices can never allow a freeze. Answer about an account only for its owner. If we don't know, say so.

## H. Close and explain

- Code sets the outcome from the numbers: RECOVERED, PARTIAL, LOST, REJECTED, DUPLICATE, RELEASED, RELEASE_REFUSED. Count only freezes that are really active, and mention one that is only temporary.
- Before closing, look for stolen money that is still moving.
- Close every open case before the run ends. Use `ends_at` and keep a safe margin.
- The small model writes the caller's message in the caller's language and the bank report, from facts that code gives it. Code checks that the caller's message has no other person's name, phone, balance or account.
- Save for each decision: score, signals, documents, evidence, doubts, alternatives rejected, LLM cost.

## Check

Run test-1, then D1 to D12 one at a time, then test-2 and test-3. At most two runs can be active. For each, show a table: message, our decision, why, outcome. We review the decisions by hand, because the city never says who was right. Fix causes in general logic, never for one case.
