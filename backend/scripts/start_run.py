"""Play problems on the Test Runner, two at a time, with the key from the environment.

docker compose exec app python -m scripts.start_run test-1 D1 D2 --speed 9 --wait
"""

import argparse
import asyncio

import httpx

from app.config import Settings

AT_ONCE = 2  # The city allows two active runs


async def play(client: httpx.AsyncClient, problem: str, team_url: str, speed: int) -> str:
    body = {"problem": problem, "team_url": team_url, "seconds_per_minute": speed}
    response = await client.post("/v1/runs", json=body)
    response.raise_for_status()
    run = response.json()["run_id"]
    print(f"{problem} is {run}", flush=True)
    return run


async def wait_for_end(client: httpx.AsyncClient, run: str) -> None:
    while (await client.get(f"/v1/runs/{run}")).json().get("status") != "ENDED":
        await asyncio.sleep(2)


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("problems", nargs="+", help="test-1 to test-8, or D1 to D12")
    parser.add_argument("--speed", type=int, default=9, help="real seconds for one city minute")
    parser.add_argument("--team-url", default="http://host.docker.internal:9000/events")
    parser.add_argument("--wait", action="store_true", help="return only when all have ended")
    options = parser.parse_args()
    settings = Settings()
    headers = {"Authorization": f"Bearer {settings.city_key.get_secret_value()}"}
    slots = asyncio.Semaphore(AT_ONCE)

    async with httpx.AsyncClient(base_url=settings.city_url, headers=headers, timeout=20) as client:

        async def one(problem: str) -> None:
            async with slots:
                run = await play(client, problem, options.team_url, options.speed)
                if options.wait or len(options.problems) > AT_ONCE:
                    await wait_for_end(client, run)

        await asyncio.gather(*[one(problem) for problem in options.problems])


if __name__ == "__main__":
    asyncio.run(main())
