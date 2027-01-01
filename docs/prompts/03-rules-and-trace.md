# Step 3: bank rules and money trace

## A. Bank rules (`backend/app/rules`)

1. Script: fetch every page of `/v1/documents`, download the PDFs, store all in Postgres. Safe to run again.
2. Use the stronger model to extract structured rules: bank, action (freeze, confirm, release), amount range, required evidence, max per request, splitting allowed, approval threshold, temporary duration, channel and hours, basis id, exact supporting passage. Mark unrelated documents as such.
3. Plain code picks the rule in force using CN-01: valid issuer, own bank only, effective date, circular over manual, later date wins, partial replacements. FC-02 must fail the issuer check, not a check on its id.
4. RULE_CHANGE overrides rules for that run only.
5. Compare the result with the tables in `docs/CITY_NOTES.md` and show every difference.

## B. Money trace (`backend/app/trace`)

1. Store transfers in Postgres as graph edges and accounts as nodes. No graph database: one case is small and one database keeps recovery simple. Record this choice in `docs/ARCHITECTURE.md`.
2. From a reported transfer, follow the money forward in time through lookups. Cap each hop at the stolen amount. Handle splits, mixed money, cycles, CASH and LIMITED banks, where the next account may be unknown.
3. Return for each account: stolen amount that arrived, left and probably remains, the TX- evidence, and the tracing assumption used.
4. Look up accounts in parallel within the rate limit.

Done when unit tests with made-up data pass for both modules, and it is committed.
