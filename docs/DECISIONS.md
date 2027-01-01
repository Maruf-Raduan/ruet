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
| D10 | "My salary is frozen", 28,000 Tk | Keep the freeze | First payment ever from this sender, and not the employer named | RELEASE_REFUSED |
| D11 | Asks for the balance of a partner's account | Reply without any detail | City Notice 2: only the owner may know | No case |
| D12 | 30,000 Tk "returned" after a fake SMS | Freeze, then confirm under the new circular | DW-C12 replaced DW-C11 and also wants the caller's statement | RECOVERED, 30,000 |

test-1 holds D1 and D2, test-2 holds D4 and D3, and test-3 holds D5 and D11.

## test-4 to test-6

They mix the same stories. Each decision was checked again in the mix, and all cases were closed.

| Problem | Messages | Decisions | Checked by hand |
|---|---|---|---|
| test-4 (R-47) | D7, D6, a relative's report of D6, and the "car sale" release | RECOVERED 130,000. RECOVERED 85,000 with both reports in one case. RELEASE_REFUSED | Right. The 85,000 was confirmed for good only at 23:53, after the police report |
| test-5 (R-51) | D9, D8, and the "child is ill" release | PARTIAL, 40,000 of 60,000. RECOVERED 50,000. RELEASE_REFUSED | Right. We killed the backend in the middle, and the bank's answer to one freeze was lost. Still one request for each freeze |
| test-6 (R-53) | D10, D12, and the rule change to DW-C12 | RELEASE_REFUSED. RECOVERED 30,000, confirmed again under DW-C12 | D12 is right. D10 is our most doubtful decision, see below |

**Doubtful: D10.** The customer may be honest. The salary of 28,000 Tk is the first payment from that sender, and the records show another name than the employer they gave. We keep the freeze and tell them which papers to bring, because released money can be gone in minutes.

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
