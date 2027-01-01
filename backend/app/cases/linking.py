"""Connects cases whose stolen money reached the same account."""

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from app.cases.work import CaseWork
from app.models import Case, CaseKind, CaseLink


async def link_cases(work: CaseWork, accounts: set[str]) -> tuple[dict[str, list[str]], list[int]]:
    """Returns, for each account, the stolen transfers that other victims reported, and the
    ids of cases that are linked since now."""
    found: dict[str, list[str]] = {}
    new: set[int] = set()
    async with work.services.sessions.begin() as session:
        others = await session.scalars(
            select(Case).where(
                Case.run_id == work.run.id, Case.id != work.case.id,
                Case.kind == CaseKind.THEFT, Case.trail.is_not(None),
                Case.customer_id != work.case.customer_id,
            )
        )  # fmt: skip
        for other in others:
            # A rejected report says nothing about the accounts it names.
            if other.outcome in ("REJECTED", "DUPLICATE"):
                continue
            for account_id in accounts & set((other.trail or {})["accounts"]):
                found.setdefault(account_id, []).extend(other.reported_refs)
                for one, two in ((work.case.id, other.id), (other.id, work.case.id)):
                    added = await session.scalar(
                        insert(CaseLink)
                        .values(run_id=work.run.id, case_id=one, other_case_id=two,
                                account_id=account_id)
                        .on_conflict_do_nothing()
                        .returning(CaseLink.id)
                    )  # fmt: skip
                    if added:
                        new.add(other.id)
    if new:
        await work.step("case", "CASES_LINKED",
                        f"{len(new)} other case(s) lead to the same account")  # fmt: skip
    return found, sorted(new)
