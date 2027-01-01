# Step 1: foundation

Build only the foundation. No fraud logic yet.

1. Monorepo: `backend/` (Python, FastAPI, SQLAlchemy, Postgres), `frontend/` (empty React + Vite), `docker-compose.yml` with db and app.
2. `POST /events`: check the bearer key, save to `inbox_events` with a unique constraint, return 200 at once. Also `GET /health`.
3. Our own run row per run, so a repeated R-1 never mixes with old records.
4. Typed async city client: limit of 10 requests a second per run, timeouts, correct 503 and 504 handling, Idempotency-Key.
5. Worker: events of one case in order, cases in parallel. It connects banks on BANK_JOINED, and on startup catches up through `/inbox`.
6. A `steps` table and a recorder used by every module.

Listen on 0.0.0.0:9000. From inside a container, the Test Runner on the same computer is at host.docker.internal:12027, not localhost.

Done when:
- "Check connection" passes, test-1 is started through the API, all banks connect, and every event is stored once.
- The backend is restarted mid-run and catches up.
- It is committed, and the structure is explained in 10 lines.
