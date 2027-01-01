"""Start a problem on the Test Runner, with the key from the environment.

Example: docker compose exec app python -m scripts.start_run test-1 --speed 9
"""

import argparse

import httpx

from app.config import Settings

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("problem", help="test-1 to test-8, or D1 to D12")
parser.add_argument("--speed", type=int, default=9, help="real seconds for one city minute")
parser.add_argument("--team-url", default="http://host.docker.internal:9000/events")
options = parser.parse_args()

settings = Settings()
response = httpx.post(
    f"{settings.city_url}/v1/runs",
    headers={"Authorization": f"Bearer {settings.city_key.get_secret_value()}"},
    json={
        "problem": options.problem,
        "team_url": options.team_url,
        "seconds_per_minute": options.speed,
    },
)
print(response.status_code, response.text)
