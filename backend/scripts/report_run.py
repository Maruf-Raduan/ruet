"""Numbers of finished runs: cases, open cases, minutes to the first freeze, and LLM cost.

docker compose exec app python -m scripts.report_run R-2 R-3
"""

import argparse
import asyncio
from datetime import datetime
from statistics import median

from sqlalchemy import select

from app.config import Settings
from app.db import create_engine, create_sessions
from app.models import Action, Case, CaseMessage, Freeze, InboxEvent, LlmCall, Message, Run


def minutes(start: datetime, end: datetime | None) -> float | None:
    return None if end is None else round((end - start).total_seconds() / 60, 1)


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runs", nargs="+", help="city run ids; the newest run with that id")
    options = parser.parse_args()
    engine = create_engine(Settings().database_url)
    async with create_sessions(engine)() as session:

        async def rows(table: type, run: Run) -> list:
            return list(await session.scalars(select(table).where(table.run_id == run.id)))

        for name in options.runs:
            run = await session.scalar(
                select(Run).where(Run.city_run_id == name).order_by(Run.id.desc()).limit(1)
            )
            if run is None:
                print(f"{name}: unknown")
                continue
            messages = {m.message_id: m for m in await rows(Message, run)}
            links = await rows(CaseMessage, run)
            actions, freezes = await rows(Action, run), await rows(Freeze, run)
            cases, calls = await rows(Case, run), await rows(LlmCall, run)
            events = await rows(InboxEvent, run)
            replied = [m for m in messages.values() if m.reply]
            in_cases = {link.message_id for link in links}
            print(f"\n=== {name}: {run.status}, {run.seconds_per_minute} s per city minute")
            unhandled = len(set(messages) - in_cases) - len(replied)
            print(
                f"messages {len(messages)}: {len(in_cases)} in cases, "
                f"{len(replied)} answered without a case, {unhandled} unhandled"
            )
            left = [case.city_case_id for case in cases if case.closed_at is None]
            print(f"cases {len(cases)}, left open {len(left)} {left or ''}")
            waits = []
            for case in cases:
                start = min(
                    messages[link.message_id].city_time for link in links if link.case_id == case.id
                )
                requests = [
                    a for a in actions if a.case_id == case.id and a.type == "REQUEST_FREEZE"
                ]
                asked = min((a.planned_at for a in requests), default=None)
                frozen = min((f.made_at for f in freezes if f.case_id == case.id), default=None)
                if frozen:
                    waits.append(minutes(start, frozen))
                print(f"  {case.city_case_id} {case.kind} {case.outcome}: first request after "
                      f"{minutes(start, asked)}, first freeze after {minutes(start, frozen)}, "
                      f"closed after {minutes(start, case.closed_at)} city minutes")  # fmt: skip
            if waits:
                print(f"message to first freeze: median {median(waits)}, longest {max(waits)}")
            failed = [e for e in events if e.status != "DONE"]
            bad_calls = [call for call in calls if call.status != "OK"]
            print(f"events {len(events)}, not done {len(failed)}")
            print(f"LLM ${float(sum(c.cost_usd for c in calls)):.4f}, {len(calls)} calls, "
                  f"{len(bad_calls)} failed")  # fmt: skip
    await engine.dispose()


asyncio.run(main())
