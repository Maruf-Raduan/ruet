"""Show what we decided in the latest runs, for checking by hand.

docker compose exec app python -m scripts.show_run R-2 R-3 [--steps]
"""

import argparse
import asyncio
from datetime import datetime
from zoneinfo import ZoneInfo

from sqlalchemy import func, select

from app.config import Settings
from app.db import create_engine, create_sessions
from app.masking import mask_text
from app.models import Case, Decision, Freeze, InboxEvent, LlmCall, Message, Run, Statement, Step


def clock(at: datetime | None) -> str:
    return at.astimezone(ZoneInfo("Asia/Dhaka")).strftime("%H:%M") if at else "-"


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runs", nargs="+", help="city run ids; the newest run with that id")
    parser.add_argument("--steps", action="store_true", help="also show every step")
    options = parser.parse_args()
    engine = create_engine(Settings().database_url)
    async with create_sessions(engine)() as session:

        async def rows(table: type, run: Run) -> list:
            found = select(table).where(table.run_id == run.id).order_by(table.id)
            return list(await session.scalars(found))

        for name in options.runs:
            run = await session.scalar(
                select(Run).where(Run.city_run_id == name).order_by(Run.id.desc()).limit(1)
            )
            if run is None:
                print(f"{name}: unknown")
                continue
            cost = await session.scalar(
                select(func.sum(LlmCall.cost_usd)).where(LlmCall.run_id == run.id)
            )
            print(f"\n=== {name} {run.status}, LLM ${float(cost or 0):.4f}")
            messages = await rows(Message, run)
            for m in messages:
                print(f"{m.message_id} {clock(m.city_time)} [{m.bank}] {m.text}")
                if m.reply:
                    print(f"  REPLY: {m.reply}")
            decisions, freezes = await rows(Decision, run), await rows(Freeze, run)
            statements = await rows(Statement, run)
            for case in await rows(Case, run):
                ids = [m.message_id for m in messages if m.case_id == case.id]
                print(
                    f"  CASE {case.city_case_id} {ids} {case.kind} -> {case.outcome} "
                    f"at {clock(case.closed_at)}"
                )
                for s in statements:
                    if s.case_id == case.id:
                        print(f"    SAID {clock(s.city_time)} {s.info} {s.status}: {s.text}")
                for d in decisions:
                    if d.case_id == case.id:
                        view = (d.model_view or {}).get("view", "")
                        print(f"    {clock(d.city_time)} {d.subject} {d.decision} {d.band or ''} "
                              f"{d.score or 0} {view}: {d.reason}")  # fmt: skip
                for f in freezes:
                    if f.case_id == case.id:
                        print(f"    {f.freeze_id} {f.account_id} {f.amount} {f.kind} {f.status}"
                              f" {f.basis} from {clock(f.made_at)}")  # fmt: skip
                print(f"    CALLER: {case.message_to_caller}")
            steps = await rows(Step, run)
            for step in steps:
                if options.steps or step.status == "FAILED":
                    print(mask_text(f"  {clock(step.city_time)} {step.status} {step.name}: "
                                    f"{step.summary}"))  # fmt: skip
            late = [e for e in await rows(InboxEvent, run) if e.status != "DONE"]
            for event in late:
                print(f"  NOT DONE: n={event.n} {event.kind} {event.status} {event.error}")
    await engine.dispose()


asyncio.run(main())
