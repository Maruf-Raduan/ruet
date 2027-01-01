"""Plain facts about how an account behaves, taken from bank records. No judgement here."""

from dataclasses import dataclass
from datetime import date, datetime, timedelta

from app.assess import weights as limits
from app.city.schemas import AccountTransfer, FullAccount, LimitedAccount

AnyAccount = FullAccount | LimitedAccount


@dataclass(frozen=True)
class Behaviour:
    """One account with its transfers, newest first, seen at one moment."""

    account: AnyAccount
    transfers: list[AccountTransfer]
    now: datetime

    @property
    def _recent_start(self) -> datetime:
        return self.now - timedelta(hours=limits.RECENT_HOURS)

    @property
    def recent_in(self) -> int:
        return sum(t.amount for t in self.transfers if t.dir == "IN" and t.at > self._recent_start)

    @property
    def recent_out(self) -> int:
        return sum(t.amount for t in self.transfers if t.dir == "OUT" and t.at > self._recent_start)

    @property
    def past_months(self) -> list[tuple[int, int, int]]:
        """(in, out, count) of each full month before this one."""
        this_month = self.now.strftime("%Y-%m")
        return [
            (m.money_in, m.money_out, m.count) for m in self.account.monthly if m.month < this_month
        ]

    @property
    def usual_month_in(self) -> float:
        months = self.past_months
        return sum(month[0] for month in months) / len(months) if months else 0.0

    @property
    def active_months(self) -> int:
        return sum(1 for month in self.past_months if month[2] >= limits.ACTIVE_MONTH_COUNT)

    @property
    def was_quiet(self) -> bool:
        """Hardly used before: on average fewer than three transfers a month."""
        months = self.past_months
        return sum(month[2] for month in months) < 3 * max(len(months), 6)

    @property
    def age_days(self) -> int:
        return (self.now.date() - date.fromisoformat(self.account.opened[:10])).days

    def quick_exit(self) -> tuple[AccountTransfer, float] | None:
        """The notable recent payment that left the account fastest, with the share that left."""
        best: tuple[AccountTransfer, float] | None = None
        oldest_first = self.transfers[::-1]
        for index, arrival in enumerate(oldest_first):
            if arrival.dir != "IN" or arrival.amount < 2 * limits.NOTABLE_AMOUNT:
                continue
            if arrival.at <= self._recent_start:
                continue
            until = arrival.at + timedelta(minutes=limits.QUICK_MINUTES)
            left = sum(
                t.amount for t in oldest_first[index + 1 :] if t.dir == "OUT" and t.at <= until
            )
            share = min(1.0, left / arrival.amount)
            if share >= limits.QUICK_SHARE and (best is None or share > best[1]):
                best = (arrival, share)
        return best

    def new_senders(self) -> list[AccountTransfer]:
        """One notable recent payment from each sender who never dealt with this account."""
        known = {t.other for t in self.transfers if t.at <= self._recent_start and t.other}
        found: dict[str, AccountTransfer] = {}
        for t in self.transfers:
            recent = t.dir == "IN" and t.at > self._recent_start
            if not recent or t.amount < limits.NOTABLE_AMOUNT or t.other_bank == "CASH":
                continue
            # A bank that isn't connected hides the sender, but says if they dealt before.
            is_new = t.dealt_before is False if t.other is None else t.other not in known
            if is_new:
                found.setdefault(t.other or t.ref, t)
        return list(found.values())

    def dealings_with(self, other: str, before: datetime) -> list[AccountTransfer]:
        return [t for t in self.transfers if t.other == other and t.at < before]

    @property
    def is_in_line(self) -> bool:
        """The last day brought no more than a busy month of this account."""
        months = self.past_months
        return bool(months) and self.recent_in <= 1.5 * max(month[0] for month in months)

    @property
    def is_established_shop(self) -> bool:
        return (
            self.account.type == "BUSINESS"
            and self.age_days >= limits.ESTABLISHED_DAYS
            and self.active_months >= limits.ACTIVE_MONTHS
            and self.is_in_line
            and self.quick_exit() is None
        )

    @property
    def is_steady_agent(self) -> bool:
        """A real agent takes deposits and pays out all the time and keeps little."""
        months = self.past_months
        balanced = sum(1 for m in months if m[0] and m[1] and 0.6 <= m[1] / m[0] <= 1.6)
        return (
            self.account.type == "AGENT"
            and self.age_days >= limits.ESTABLISHED_DAYS
            and self.active_months >= limits.ACTIVE_MONTHS
            and balanced >= limits.ACTIVE_MONTHS
            and self.is_in_line
        )


def is_regular(dealings: list[AccountTransfer]) -> bool:
    """Several payments, spread over more than a month."""
    if len(dealings) < limits.REGULAR_DEALINGS:
        return False
    times = [t.at for t in dealings]
    return max(times) - min(times) >= timedelta(days=limits.REGULAR_DAYS)
