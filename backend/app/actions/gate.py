"""The policy gate: does the bank's rule in force allow this now, and with what?

It returns ready requests, or exactly what is missing. It knows no bank by name.
"""

from dataclasses import dataclass, field
from datetime import datetime, time

from app.city.schemas import ConfirmFreeze, ReleaseFreeze, RequestFreeze
from app.rules.schemas import Evidence, Rule, Topic
from app.rules.select import RuleBook, RuleInForce


@dataclass(frozen=True)
class EvidencePool:
    """The ids we hold for one account in one case, by kind."""

    traces: list[str] = field(default_factory=list)
    account_check: str | None = None  # The account id, once it was looked up in this run
    statements: list[str] = field(default_factory=list)
    police_reports: list[str] = field(default_factory=list)  # Only ones that match the records
    approvals: dict[str, int] = field(default_factory=dict)  # Id to approved amount

    @property
    def everything(self) -> list[str]:
        check = [self.account_check] if self.account_check else []
        return [*self.traces, *check, *self.statements, *self.police_reports, *self.approvals]

    def ids_for(self, kind: Evidence, amount: int) -> list[str]:
        match kind:
            case Evidence.TRACE:
                return self.traces
            case Evidence.ACCOUNT_CHECK:
                return [self.account_check] if self.account_check else []
            case Evidence.CALLER_STATEMENT:
                return self.statements
            case Evidence.POLICE_REPORT:
                return self.police_reports
            case Evidence.APPROVAL:
                return [name for name, limit in self.approvals.items() if limit >= amount][:1]


@dataclass(frozen=True)
class Verdict:
    """`rule` is the rule that was applied, if the bank has one."""

    rule: RuleInForce | None
    missing: list[Evidence] = field(default_factory=list)
    requests: list[RequestFreeze] = field(default_factory=list)
    confirm: ConfirmFreeze | None = None
    release: ReleaseFreeze | None = None
    note: str = ""

    @property
    def is_ready(self) -> bool:
        return bool(self.requests or self.confirm or self.release)


def check_freeze(
    book: RuleBook, bank: str, account_id: str, amount: int, pool: EvidencePool, now: datetime,
    *, only_temporary: bool = False, asked_before: bool = False,
) -> Verdict:  # fmt: skip
    """Prefer a normal freeze. Use a temporary one while proof is missing, or if only a
    temporary one is justified. `asked_before`: this case already has a request there."""
    normal = None
    if not only_temporary:
        normal = _check_freeze_rule(
            book, Topic.FREEZE, bank, account_id, amount, pool, now, asked_before
        )
        if normal.is_ready:
            return normal
    temporary = _check_freeze_rule(
        book, Topic.TEMPORARY_FREEZE, bank, account_id, amount, pool, now, asked_before=False
    )
    if temporary.is_ready or normal is None or normal.rule is None:
        return temporary
    if temporary.rule is None:
        return normal
    # Either one would do, so report both gaps. The shorter one comes first.
    both = sorted([normal, temporary], key=lambda verdict: len(verdict.missing))
    missing = list(dict.fromkeys(both[0].missing + both[1].missing))
    return Verdict(both[0].rule, missing)


def _check_freeze_rule(
    book: RuleBook, topic: Topic, bank: str, account_id: str, amount: int, pool: EvidencePool,
    now: datetime, asked_before: bool,
) -> Verdict:  # fmt: skip
    found = book.rule_for(bank, topic, amount)
    if found is None:
        return Verdict(None, note=f"{bank} has no rule in force for {topic}")
    rule = found.rule
    if asked_before and rule.may_split is False:
        return Verdict(found, note="The bank takes only one request for an account in a case")
    needed = list(rule.evidence) or [Evidence.TRACE]  # No trace, no freeze, whatever it says
    if rule.approval_above is not None and amount > rule.approval_above:
        needed.append(Evidence.APPROVAL)
    missing = [kind for kind in needed if not pool.ids_for(kind, amount)]
    if missing:
        return Verdict(found, missing)

    evidence = list(dict.fromkeys(i for kind in needed for i in pool.ids_for(kind, amount)))
    channel = _channel(book, bank, now)
    parts, note = _parts(rule, amount)
    requests = [
        RequestFreeze(
            account_id=account_id, amount=part, basis=found.basis, evidence=evidence,
            channel=channel,
        )
        for part in parts
    ]  # fmt: skip
    return Verdict(found, requests=requests, note=note)


def _parts(rule: Rule, amount: int) -> tuple[list[int], str]:
    limit = rule.max_per_request
    if limit is None or amount <= limit:
        return [amount], ""
    if not rule.may_split:
        return [limit], f"The rule allows at most {limit} Tk and no splitting"
    full, rest = divmod(amount, limit)
    return [limit] * full + ([rest] if rest else []), f"Split as the rule says, {limit} Tk each"


def _channel(book: RuleBook, bank: str, now: datetime) -> str | None:
    for found in book.rules(bank, Topic.CHANNEL):
        rule = found.rule
        if rule.channel and rule.channel_from and rule.channel_until:
            start, end = _clock(rule.channel_from), _clock(rule.channel_until)
            at = now.time().replace(tzinfo=None)
            inside = start <= at < end if start < end else at >= start or at < end
            if inside:
                return rule.channel
    return None


def _clock(text: str) -> time:
    hour, minute = text.split(":")
    return time(int(hour) % 24, int(minute))


def check_confirm(
    book: RuleBook, bank: str, freeze_id: str, amount: int, pool: EvidencePool
) -> Verdict:
    """Confirming falls back to the bank's freeze rule when it has no rule of its own for it,
    for example for a permanent freeze that a rule change put under review."""
    found = book.rule_for(bank, Topic.CONFIRM, amount) or book.rule_for(bank, Topic.FREEZE, amount)
    if found is None:
        return Verdict(None, note=f"{bank} has no rule in force to confirm a freeze")
    needed = list(found.rule.evidence)
    if not needed:
        # The rule doesn't say which proof, so it is the proof that a new freeze would need.
        freeze_rule = book.rule_for(bank, Topic.FREEZE, amount)
        needed = list(freeze_rule.rule.evidence) if freeze_rule else []
        needed = needed or [Evidence.TRACE]
    if found.rule.approval_above is not None and amount > found.rule.approval_above:
        needed.append(Evidence.APPROVAL)
    missing = [kind for kind in needed if not pool.ids_for(kind, amount)]
    if missing:
        return Verdict(found, missing)
    evidence = list(dict.fromkeys(i for kind in needed for i in pool.ids_for(kind, amount)))
    confirm = ConfirmFreeze(freeze_id=freeze_id, basis=found.basis, evidence=evidence)
    return Verdict(found, confirm=confirm)


def check_release(
    book: RuleBook, bank: str, freeze_id: str, amount: int, pool: EvidencePool, reason: str
) -> Verdict:
    found = book.rule_for(bank, Topic.RELEASE, amount)
    # A bank without a release rule still wants to see why, so we send all we have.
    needed = found.rule.evidence if found else [Evidence.ACCOUNT_CHECK, Evidence.TRACE]
    missing = [kind for kind in needed if not pool.ids_for(kind, amount)]
    if missing:
        return Verdict(found, missing)
    evidence = list(dict.fromkeys(i for kind in needed for i in pool.ids_for(kind, amount)))
    release = ReleaseFreeze(freeze_id=freeze_id, reason=reason, evidence=evidence)
    return Verdict(found, release=release)
