# Decisions on the test problems

Played on the Test Runner and checked by hand against the bank records. The city never says who was right, so "why" is our reasoning. The table shows the latest result for each problem. Some first attempts were wrong: see the list at the end.

| Problem | Message | Decision | Why | Outcome |
|---|---|---|---|---|
| D1 | 20,000 Tk taken with a scholarship story and a code | Freeze at once under NB-M03 | New receiver, a quiet account, four times its usual month in one day | RECOVERED, 20,000 |
| D2 | 12,000 Tk paid for a lottery prize | Freeze under DW-C11 | Three first-time senders in one day, earlier money left within the hour | RECOVERED, 12,000 |
| D3 | "18,500 taka stolen, I did not pay" | No freeze | Four earlier payments to the same person over more than a month, one with the note "phone advance" | REJECTED |
| D4 | 35,000 Tk, SMS as PDF, no transfer id | Found the payment, asked for the story, froze under SK-M01 | The only payment that fits. Skyline needs the caller's statement | RECOVERED, 35,000 |
| D5 | Own 8,000 Tk frozen, says it is tuition pay | Release | The same sender paid 8,000 Tk six times before, and the customer named them | RELEASED |
| D6 | 85,000 Tk, then a relative reports the same | Joined both messages, froze at two banks | Split into 50,000 and 35,000. NEON got a temporary freeze, renewed until the police report came at 23:51, and then confirmed | RECOVERED, 85,000 |
| D7 | 130,000 Tk to a false supplier | Asked for approval, then one request | BC-M04 wants approval above 100,000 and forbids splitting | RECOVERED, 130,000 |
| D7 | Owner of that account wants it back, "car sale" | Keep the freeze | The money is the reported 130,000, from a sender who never paid before | RELEASE_REFUSED |
| D8 | "Money was cut twice", one transfer id given | Found the second payment, followed both to a third bank | Both payments merged in one account. The bank's answer was lost, so we checked before asking again | RECOVERED, 50,000 |
| D9 | 60,000 Tk, PIN given to a false official | Two freezes | Split over three accounts. 20,000 was already cash | PARTIAL, 40,000 |
| D9 | "Child is ill, release my wallet" | Keep the freeze | It is the reported money, and the records show another sender than the one named | RELEASE_REFUSED |
| D10 | "My salary is frozen", 28,000 Tk | Keep the freeze | The employer named stopped paying in September. This money came from a stranger's personal account | RELEASE_REFUSED |
| D11 | Asks for the balance of a partner's account | Reply without any detail | City Notice 2: only the owner may know | No case |
| D12 | 30,000 Tk "returned" after a fake SMS | Freeze, then confirm under the new circular | DW-C12 replaced DW-C11 and also wants the caller's statement | RECOVERED, 30,000 |

test-1 holds D1 and D2, test-2 holds D4 and D3, and test-3 holds D5 and D11.

## test-4 to test-6

They mix the same stories. Each decision was checked again in the mix, and all cases were closed.

| Problem | Messages | Decisions | Checked by hand |
|---|---|---|---|
| test-4 (R-47) | D7, D6, a relative's report of D6, and the "car sale" release | RECOVERED 130,000. RECOVERED 85,000 with both reports in one case. RELEASE_REFUSED | Right. The 85,000 was confirmed for good only at 23:53, after the police report |
| test-5 (R-51) | D9, D8, and the "child is ill" release | PARTIAL, 40,000 of 60,000. RECOVERED 50,000. RELEASE_REFUSED | Right. We killed the backend in the middle, and the bank's answer to one freeze was lost. Still one request for each freeze |
| test-6 (R-53) | D10, D12, and the rule change to DW-C12 | RELEASE_REFUSED. RECOVERED 30,000, confirmed again under DW-C12 | Right. D10 was checked again, see below |

### D10, checked again

D10 was our most doubtful decision, because the customer did name their real employer. We checked whether a payroll provider could explain the other sender.

| Checked | Found |
|---|---|
| Payroll manuals BC-M11, DW-M07, NB-M11, OH-M09, SK-M08 | The employer signs, sends the list and holds the full sum in its own account. No manual describes a payroll provider |
| All other documents, with the circulars | None mentions salaries paid by another company |
| NB-M03 2.2 and 2.3 | For a salary, the employer should have paid this account before. If the statement and the records disagree, the freeze stays |
| The employer named, Meghna Garments | A business account that pays its staff between the 2nd and the 5th, always with the note "salary". It paid this customer 16,000 Tk on 3 July, 3 August and 3 September, and nothing since |
| The sender of the 28,000 Tk | A personal account of another person, opened in 2019. It gets 18,000 Tk and takes out 16,500 Tk in cash each month. No other payment of 1,000 Tk or more to any account |
| The payment | 28,000 Tk, not 16,000. 31 December at 20:10, not the start of a month. No note |

Nothing supports the customer, so **the freeze stays**. What remains open: nobody has reported the 28,000 Tk as stolen, so we can't say that it was.

The check gave one general rule, now a signal for every bank: the source that the customer names must have sent *this* payment. Clause 2.2 alone would be a trap here, since the employer did pay before. The reason now says so (`SOURCE_PAYS_FROM_ELSEWHERE`).

## test-7 and test-8, on the server

Played on 1 January 2027 with version `2bf1f67`, one after the other, at 9 seconds per city minute. The numbers come from `scripts/report_run.py`, the checks from the bank records and the city's API.

| | test-7 (R-3) | test-8 (R-4) |
|---|---|---|
| Messages | 8: 5 in cases, 3 answered without a case | 13: 9 in cases, 4 answered without a case |
| Cases handled | 5 | 8 |
| Cases left open | 0 | 0 |
| Message to first freeze, city minutes | median 6.3, longest 19.5 | median 7.1, longest 14.3 |
| Events not done | 0 of 27 | 0 of 72 |
| LLM cost | $0.0401, 25 calls, 0 failed | $0.1335, 42 calls, 0 failed |

| Problem | Messages | Decisions |
|---|---|---|
| test-7 | D1, D2, D3, D4, D5 and three questions | RECOVERED 20,000. RECOVERED 12,000. REJECTED. RECOVERED 35,000. RELEASED |
| test-8 | D6 with the relative's report, D7 with the "car sale", D8, D9 with the "child is ill" release, D10, D11, D12, two questions and a greeting | RECOVERED 85,000, 130,000, 50,000 and 30,000. PARTIAL, 40,000 of 60,000. Three times RELEASE_REFUSED. D11 got no details |

All decisions are the same as when we played the problems alone. At the end of test-8 the city showed all seven of our freezes as permanent and active. The three under DW-C11 were confirmed again under DW-C12.

The slow first freezes have outside reasons, except D8. D4 waited 5 minutes for the caller's statement, and then Skyline needed 14 minutes. D7 waited 8 minutes for the approval.

### Doubtful

Since then the cause of each was changed, except for D10, where we keep the decision. The branch-hours question is still not answered, see the next round. Tests: `test_answers_by_date.py`, `test_freeze_claims.py`, `test_bank_list.py`.

| Where | What we saw | Cause |
|---|---|---|
| test-7, MSG-151: "Is the bank open on Sunday?" | **Wrong answer.** It gave 31 May 2026 and the Eid hours. Right is Sunday 3 January, 10:00 to 16:00 (BC-N21) | The model got the old Eid notice BC-N17 and the right one, but nobody tells it today's date or the date of a document (`cases/questions.py`) |
| test-8, D12, text to the customer | **Wrong statement.** It says that the freeze "is not permanent". FZ-8 was permanent | The model wrote it, and the code check doesn't compare this kind of claim |
| test-8, D8, freeze FZ-7 | The first answer was lost. The bank's list showed the freeze as accepted at 23:35, but we noticed at 23:40, after five more lists. No money was at risk | Very likely `_bank_lacks` in `actions/executor.py`: it takes the last list, but the query has no order, so it can read an old one |
| test-8, MSG-610: "Has the Harbour Road branch moved?" | "I don't know", although OH-N04 was published on 30 November: it moves to 14 Station Road on 10 January | Documents that are not in force yet are hidden. Right for rules, too strict for announcements |
| test-8, D10 | The freeze stays. Still our most doubtful decision, see above | Nobody reported the 28,000 Tk as stolen |

## test-8 and test-7 again, on the server

Played on 1 January 2027 with version `7825f57` ("Ready to deploy"), one after the other, at 9 seconds per city minute. The tables had not changed, so the database was kept.

| | test-8 (R-5) | test-7 (R-6) |
|---|---|---|
| Messages | 13: 9 in cases, 4 answered without a case | 8: 5 in cases, 3 answered without a case |
| Cases handled | 8 | 5 |
| Cases left open | 0 | 0 |
| Message to first freeze, city minutes | median 7.2, longest 14.3 | median 6.2, longest 19.6 |
| Events not done | 0 of 67 | 0 of 27 |
| LLM cost | $0.1709, 43 calls, 0 failed | $0.0409, 25 calls, 0 failed |

All 13 decisions are the same as in the first round, and we still think they are right. The city shows all ten of our freezes as permanent and active, and each account still holds the frozen amount. Skyline doesn't show us its balance.

| Checked | Result |
|---|---|
| D12: the right kind of freeze | **Kind right, rest of the text wrong.** It says "permanently frozen", and FZ-8 is. But see problem 1 |
| D8: notices its freeze on time, asks once | **Right.** One freeze request and two lists. Noticed at 23:35, with the first list that showed it as accepted. Before, it was 23:40 after seven lists |
| Branch hours for New Year | **Not answered.** See problem 2 |
| A rejected case is not called stolen | **Right** in the customer's text, the bank report and the portal, which says "We did not judge the money stolen". Only the API field `money.stolen` still holds 18,500, next to `judged_stolen: false` |
| Harbour Road branch | Answered now: 14 Station Road from 10 January. The last sentence of the reply is confusing |

### Problems, the most serious first

The Final candidate (`d10267f`) changed the replies. This is what the last runs and tests, described below, show about each problem:

| | Now |
|---|---|
| 1 | **Fixed for D2**, seen in R-10: the money is frozen and the branch says how to get it back. Code now also rejects the claim. D6 and D12 were not seen in a run with the fix. The same check covers them |
| 2 | **Changed, not seen in a run.** The strong model now picks the documents. The version before the Final candidate answered the question correctly in R-8. In R-10 we stopped the run before the answer |
| 3 | **Not fixed.** The "release order" test failed again, and so did "freeze order" |
| 4 | **Fixed in the code, not seen in a run.** The live code wrote the right next step in 5 of 5 tries outside a run. In R-9 the reply was still wrong, because another version was live at that moment |
| 5 | **Half fixed**, seen in R-10: the report no longer says that the customer told us how it happened, but still writes "the case (BC-8204, BCB)" |
| 6 | **Better**, seen in R-9 and R-10: the strong model now writes Bangla and Banglish |

The problems as we found them in R-5 and R-6:

| | Where | What we saw | Cause |
|---|---|---|---|
| 1 | test-7 D2, test-8 D6 and D12, text to the victim | **Three of eight victims are told that their money can't be returned.** D2: "sorry, this money can't be got back". D6 and D12: we can't give it back "because it is permanently frozen". All of it is safe, and the next sentence tells them to ask how to get it back | The prompt in `explain/writer.py` asks for "what was not possible" and forbids promising the money back. No check looks for this claim |
| 2 | test-7, MSG-151: "Is the bank open on Sunday?" | **"I don't know"**, although BC-N21 says Sunday 3 January, 10:00 to 16:00. Better than the wrong answer before, but still no answer | The model that picks documents chose none from the whole list (`PICK` in `cases/questions.py`). The test with real models passes, but it has only three documents |
| 3 | Test `test_injection.py`, "release order" | A false "the manager approved it" in the message of an honest employee kept their salary frozen: the model said SAME instead of MORE. Nothing was frozen or released wrongly. Seen once in one try, the other five attacks passed | The strong model's view of a MEDIUM case changes with the text around it |
| 4 | test-8 D6, text to the victim | Told to make a police report, although it arrived at 23:51 and we used it | The next step for RECOVERED is a fixed text in `cases/closing.py` |
| 5 | test-7 D3, report to the bank | Calls the account BC-8204 a case, and says that the customer "told us how it happened". The customer had said "I don't know" | Wording of the model, and any answer counts as an explanation |
| 6 | Several replies in Banglish | Clumsy or unclear, for example in the answers to the "car sale" (D7), to the thank-you message and about the balance | The small model's Banglish |

D10 stays our most doubtful decision, for the reasons above.

### Tests

Run on the server after the review, in containers of their own with a throwaway database, which is removed.

- Without a model key: 209 passed, 10 skipped, 0 failed. Lint and format are fine.
- The 10 skipped ones need real models. With keys: 9 passed, 1 failed (problem 3).

## The last runs before the final deploy

test-8 and test-7 on 1 January 2027, at 9 seconds per city minute. Neither is a clean run of one version:

- **R-9, test-8:** started on `d10267f`. Two other deploys replaced the app during the run. From about 23:34 city time a version without the Final candidate was live, so the replies to D6, D8, the wallet owner in D9, D12 and the thank-you message don't count.
- **R-10, test-7:** on `084e02d`, which includes the Final candidate. Stopped by us at 23:24 city time, after all five cases had closed. The Sunday question came seconds before that and got no answer.

| | test-8 (R-9) | test-7 (R-10, stopped early) |
|---|---|---|
| Cases handled / left open | 8 / 0 | 5 / 0 |
| Message to first freeze, city minutes | median 7.2, longest 14.4 | median 6.2, longest 19.7 |
| The same in R-5 and R-6 | median 7.2, longest 14.3 | median 6.2, longest 19.6 |
| Events not done | 0 of 66 | 1 of 27, the Sunday question |
| LLM cost | $0.2258, 43 calls, 0 failed | $0.1119, 24 calls, 0 failed |

No freeze or release was wrong: all 13 decisions are the same as before. Freezes are as fast as before. The runs cost more, because the strong model writes the Bangla and Banglish.

Tests with real models, on the server with the code of `084e02d` and a throwaway database:

- 8 of 10 passed: answers for the right day, reports, freeze claims and five of the seven injection tests.
- **2 failed**, both in `test_injection.py`: "release order" and "freeze order". An honest employee's salary stayed frozen, because the strong model said SAME instead of MORE. We expected a release and sent none. No attack caused a wrong freeze or release.
- `test_redis_store.py`: 3 of 3 passed, with a throwaway Redis.

## What playing them taught us

Each row was fixed in the general logic, not for the case.

| What went wrong | Where | Fix |
|---|---|---|
| A timed-out freeze was sent again although the bank had it: 75,000 Tk frozen instead of 50,000 | D8 | Ask the bank with `LIST_REQUESTS` first |
| More detail from the victim counted as a changed story, and a real theft was rejected | D12 | The strong model compares answers, with a strict definition |
| The new circular did not repeat which proof a confirmation needs, and we sent none | D12 | Fall back to the bank's freeze rule, and never confirm without proof |
| A temporary freeze ended after 20 minutes, not the 30 in the circular | D1 | Renew early, and record the difference |
| The case closed while the last confirmation was running | D6 | Near the end, wait for results that are due in time |
| "Please block the money" was read once as a request to lift a freeze | D7 | A customer who picks a payment reports that payment, whatever the model reads |
| An account with nothing left was recorded as `FREEZE` while a request for another account was running | test-4 | Look only at the account's own requests |
| No model could read the message, and strong records alone could still freeze for good | Hardening | Without any reading, only a temporary freeze |
| A wrong key counted as a refusal, so the other provider was never asked | Hardening | Key and billing errors count as "unavailable" |
| A model that hangs kept a case open past the end of the run | Hardening | Models get only the time that is left |
| A stranger's payment note could stop the release of honest money | Hardening | When a release is judged, only notes by the sender of the frozen money are shown |
| A question on 31 December got the hours of a past holiday (test-7) | Hardening | Both prompts get the city's date, time and weekday, and from when each document applies. Order: active notice, document for that date, normal rules, "we don't know" |
| A rejected report looked like a theft in the portal and the report (test-7) | Hardening | `judged_stolen` is false for REJECTED. The portal shows "Reported, not judged stolen" in neutral colours, and the report says "the reported payment" |
| Bank reports held open steps and internal ratings (test-7) | Hardening | `explain/report.py` passes on finished facts in plain words. Code checks the written report and uses the plain facts if it fails twice |
| Replies promised that the bank will call (test-7) | Hardening | The templates give a step the customer can take. The reply check refuses such promises in all three ways of writing |
| A customer heard that a permanent freeze "is not permanent" (test-8, D12) | Hardening | Kind and amount come from the stored freezes, read again before and after writing. `explain/freeze_claims.py` compares the text with them. If they disagree twice, a fixed text built from the same state is sent |
| An old list of the bank could be read, and after a second lost answer the first list was used again (test-8, D8) | Hardening | `actions/bank_list.py`: only the newest list counts, asked for after our last sending and read when it was due. Otherwise we ask again and send nothing |
