# Golden Hour

One service for five banks. It reads customer messages, traces stolen money and asks the right bank to freeze it. Built for the RUET Byte City hackathon, Mission 02.

**Status:** step 1, the foundation. Events are received, stored once and worked through, and banks connect. There is no fraud logic yet.

## Run it

1. Start the Test Runner: `docker run --rm -p 127.0.0.1:12027:12027 --add-host=host.docker.internal:host-gateway naim145/byte-city-test-runner`
2. Register on http://localhost:12027 with the event URL `http://host.docker.internal:9000/events`.
3. Copy `.env.example` to `.env` and set `CITY_KEY` to the key you get.
4. Run `docker compose up -d --build`, then press "Check connection".
5. Start a problem: `docker compose exec app python -m scripts.start_run test-1 --speed 9`

An optional `.env.local` overrides `.env`. A new Test Runner container gives a new key.

Restart the backend with `docker compose restart app`. It continues where it stopped.

## Tests

    docker compose up -d db
    cd backend
    uv run pytest

Test files can run side by side if each process has its own `TEST_DATABASE`.

## Layout

- `backend/`: Python, FastAPI, Postgres, asyncio worker
- `frontend/`: React and Vite, served by the backend
- `docs/`: [brief](docs/BRIEF.md), [city notes](docs/CITY_NOTES.md), [architecture](docs/ARCHITECTURE.md)

## Credits

- AI tools: Claude Code with Claude Opus 5.6 wrote code, tests and docs, with the Superpowers plugin's skills
- Models used by the service: none yet
- Backend: FastAPI, Uvicorn, SQLAlchemy, asyncpg, HTTPX, Pydantic, pytest, pytest-asyncio, Ruff, uv
- Frontend: React, Vite, TypeScript
- Infrastructure: Docker, PostgreSQL
