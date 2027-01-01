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
