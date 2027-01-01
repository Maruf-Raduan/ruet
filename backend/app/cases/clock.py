"""City time now. The city sends whole minutes, so we count on between two readings."""

import time
from datetime import datetime, timedelta

from app.city.client import CityClient
from app.models import Run

READ_AGAIN_SECONDS = 20


class CityClock:
    def __init__(self, city: CityClient) -> None:
        self._city = city
        self._readings: dict[int, tuple[datetime, float]] = {}

    async def now(self, run: Run) -> datetime:
        reading = self._readings.get(run.id)
        if reading is None or time.monotonic() - reading[1] > READ_AGAIN_SECONDS:
            state = await self._city.get_run(run.city_run_id)
            counted = self._count_on(run, reading) if reading else state.at
            # Never go back, and never run more than a minute ahead of the city.
            at = min(max(state.at, counted), state.at + timedelta(minutes=1))
            reading = (at, time.monotonic())
            self._readings[run.id] = reading
        now = self._count_on(run, reading)
        return min(now, run.ends_at) if run.ends_at else now

    @staticmethod
    def _count_on(run: Run, reading: tuple[datetime, float]) -> datetime:
        at, read_at = reading
        return at + timedelta(minutes=(time.monotonic() - read_at) / (run.seconds_per_minute or 9))
