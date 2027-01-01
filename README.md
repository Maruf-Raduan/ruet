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
8. Sum up one or more runs (cases, cases left open, time to first freeze, model cost): `docker compose exec app python -m scripts.report_run R-1`

An optional `.env.local` overrides `.env`. A new Test Runner container gives a new key.

Restart the backend with `docker compose restart app`. It continues where it stopped.

## Deploy

The service runs on one Linux server: https://52-77-23-152.sslip.io. Deploy the newest `main` from your computer, in Git Bash:

    bash deploy/deploy.sh

It sends the committed files, builds, restarts, waits for `/health` and clears unused images. Add a branch or commit to deploy that instead. `SSH_KEY` is the path of your key file, if it isn't `/e/ruet_hackathon.pem`.

The app doesn't add columns to existing tables. If a new version changed the tables, the deploy saves a backup in `~/golden-hour/backups`, recreates the database and loads the documents and rules from a dump, without LLM calls. Runs and portal changes start empty then. Make the last deploy with:

    bash deploy/deploy.sh --final

From then on no deploy can recreate the database: it stops and leaves the old version running. The same holds while `CITY_URL` is not the server's own Test Runner.

On the server, `dc` is Docker Compose with the right settings:

    ssh -i <key> ubuntu@52.77.23.152
    cd ~/golden-hour/src/deploy
    ./dc stop                # stop everything
    ./dc up -d               # start again, also after a change of .env
    ./dc restart app         # restart the backend
    ./dc logs -f app         # follow the log
    ./dc ps                  # what is running

Never run `./dc down -v`: it deletes the data.

Settings are in `~/golden-hour/.env` on the server only. To switch to the Evaluator, set `CITY_URL` and `CITY_KEY` there and run `./dc up -d`. The documents and rules stay valid. To stop the practice city as well, remove `test` from `COMPOSE_PROFILES` and run `./dc stop test-runner`.

The server has its own Test Runner, which the internet can't reach. Open its dashboard through an SSH tunnel, on http://localhost:12028:

    ssh -i <key> -N -L 12028:127.0.0.1:12027 ubuntu@52.77.23.152

Start a problem on the server:

    ./dc exec app python -m scripts.start_run test-1 --speed 9 --team-url https://52-77-23-152.sslip.io/events

## Tests

    docker compose up -d db
    cd backend
    uv run python scripts/check.py

This lints and runs every test file side by side, each with its own test database. To check both LLM providers with real calls: `docker compose exec app python -m scripts.check_llm`. To attack the real models with orders in messages and payment notes (about $1, no Docker): `uv run --env-file ../.env pytest -s tests/test_injection.py`

## Work on the front end

    cd frontend
    npm ci
    npm run dev

Open http://localhost:3000. `/api` goes to the backend on port 9000; set `BACKEND_URL` for another address.

## Layout

- `backend/`: Python, FastAPI, Postgres, asyncio worker
- `frontend/`: Next.js pages, which call the backend's `/api`
- `Caddyfile`: sends each path to the backend or the front end
- `deploy/`: the server's Compose file, Caddy settings and deploy command
- `docs/`: [brief](docs/BRIEF.md), [city notes](docs/CITY_NOTES.md), [architecture](docs/ARCHITECTURE.md)

## Credits

- AI tools: Claude Code with Claude Opus 5.6 wrote code, tests and docs, with the Superpowers plugin's skills
- Models used by the service: Claude Haiku 5.5 and Claude Sonnet 5.6, with GPT-6 Luna and GPT-6.2 Sol as fallback
- Backend: FastAPI, Uvicorn, SQLAlchemy, asyncpg, HTTPX, Pydantic, Anthropic SDK, OpenAI SDK, pypdf, pytest, pytest-asyncio, Ruff, uv, Redis (optional)
- Frontend: Next.js, React, TypeScript, Tailwind CSS, shadcn/ui with Base UI, TanStack Query, React Flow, react-markdown with remark-gfm, Lucide icons, Plus Jakarta Sans and Noto Sans Bengali typefaces
- Infrastructure: Docker, PostgreSQL, Caddy, sslip.io
