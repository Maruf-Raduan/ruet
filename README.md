# Golden Hour

One service for five banks. It reads customer messages, traces stolen money and asks the right bank to freeze it. Built for the RUET Byte City hackathon, Mission 02.

**Status:** see [docs/PROGRESS.md](docs/PROGRESS.md).

## Run it

1. Start the Test Runner: `docker run --rm -p 127.0.0.1:12027:12027 --add-host=host.docker.internal:host-gateway naim145/byte-city-test-runner`
2. Register on http://localhost:12027 with the event URL `http://host.docker.internal:9000/events`.
3. Copy `.env.example` to `.env` and set `CITY_KEY` to the key you get.
4. Run `docker compose up -d --build`, then press "Check connection". The portal is on http://localhost:8080 (change it with `WEB_PORT`).
5. Read the bank documents once: `docker compose exec app python -m scripts.prepare_rules`. This takes about a minute and $1, and prints every difference from our reading by hand.
6. Start a problem: `docker compose exec app python -m scripts.start_run test-1 --speed 9`. Several names play two at a time.
7. See what was decided and why: `docker compose exec app python -m scripts.show_run R-1 --steps`

An optional `.env.local` overrides `.env`. A new Test Runner container gives a new key.

Restart the backend with `docker compose restart app`. It continues where it stopped.

## Tests

    docker compose up -d db
    cd backend
    uv run python scripts/check.py

This lints and runs every test file side by side, each with its own test database. To check both LLM providers with real calls: `docker compose exec app python -m scripts.check_llm`

## Work on the front end

    cd frontend
    npm ci
    npm run dev

Open http://localhost:3000. `/api` goes to the backend on port 9000; set `BACKEND_URL` for another address.

## Layout

- `backend/`: Python, FastAPI, Postgres, asyncio worker
- `frontend/`: Next.js pages, which call the backend's `/api`
- `Caddyfile`: sends each path to the backend or the front end
- `docs/`: [brief](docs/BRIEF.md), [city notes](docs/CITY_NOTES.md), [architecture](docs/ARCHITECTURE.md)

## Credits

- AI tools: Claude Code with Claude Opus 5.6 wrote code, tests and docs, with the Superpowers plugin's skills
- Models used by the service: Claude Haiku 5.5 and Claude Sonnet 5.6, with GPT-6 Luna and GPT-6.2 Sol as fallback
- Backend: FastAPI, Uvicorn, SQLAlchemy, asyncpg, HTTPX, Pydantic, Anthropic SDK, OpenAI SDK, pypdf, pytest, pytest-asyncio, Ruff, uv
- Frontend: Next.js, React, TypeScript, Tailwind CSS, shadcn/ui with Base UI, TanStack Query, React Flow, react-markdown with remark-gfm, Lucide icons, Anek Bangla typeface
- Infrastructure: Docker, PostgreSQL, Caddy
