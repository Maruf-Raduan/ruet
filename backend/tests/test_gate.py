from datetime import date, datetime
from typing import Any

from app.actions.gate import EvidencePool, check_confirm, check_freeze, check_release
from app.rules.schemas import Evidence, Extraction, Topic
from app.rules.select import RuleBook, RuleDocument

NOON = datetime.fromisoformat("2027-01-01T12:00:00+06:00")
LATE = datetime.fromisoformat("2027-01-01T23:45:00+06:00")
FULL = EvidencePool(traces=["TX-1"], account_check="BC-1", statements=["ST-1"])


def rule(topic: Topic, *evidence: Evidence, **fields: Any) -> dict[str, Any]:
    empty = dict.fromkeys(
        ("amount_above", "amount_up_to", "max_per_request", "may_split", "approval_above",
         "minutes", "renewable", "channel", "channel_from", "channel_until", "basis",
         "valid_until")
    )  # fmt: skip
    return {**empty, "section": "1", "conditions": "", "topic": topic, "evidence": list(evidence),
            "passage": "", **fields}  # fmt: skip


def book(*rules: dict[str, Any]) -> RuleBook:
    extraction = Extraction.model_validate(
        {
            "kind": "MANUAL",
            "summary": "",
            "rules": list(rules),
            "usual_activity": [],
            "replaced_sections": [],
        }
    )
    document = RuleDocument("DOC-1", "BCB", "Rules", date(2026, 1, 1), None, extraction)
    return RuleBook([document], date(2027, 1, 1))


def test_ready_request_names_the_rule_and_only_the_proof_it_wants() -> None:
    rules = book(rule(Topic.FREEZE, Evidence.TRACE))
    [request] = check_freeze(rules, "BCB", "BC-1", 900, FULL, NOON).requests
    assert (request.basis, request.evidence, request.channel) == ("DOC-1", ["TX-1"], None)


def test_splits_only_where_the_rule_allows_it() -> None:
    limit = {"max_per_request": 50_000}
    allowed = book(rule(Topic.FREEZE, Evidence.TRACE, may_split=True, **limit))
    parts = check_freeze(allowed, "BCB", "BC-1", 120_000, FULL, NOON).requests
    assert [part.amount for part in parts] == [50_000, 50_000, 20_000]

    forbidden = book(rule(Topic.FREEZE, Evidence.TRACE, may_split=False, **limit))
    parts = check_freeze(forbidden, "BCB", "BC-1", 120_000, FULL, NOON).requests
    assert [part.amount for part in parts] == [50_000]
    again = check_freeze(forbidden, "BCB", "BC-1", 9, FULL, NOON, asked_before=True)
    assert not again.is_ready


def test_large_amount_waits_for_an_approval_that_covers_it() -> None:
    rules = book(rule(Topic.FREEZE, Evidence.TRACE, approval_above=100_000))
    assert check_freeze(rules, "BCB", "BC-1", 100_000, FULL, NOON).is_ready
    assert check_freeze(rules, "BCB", "BC-1", 130_000, FULL, NOON).missing == [Evidence.APPROVAL]
    small = EvidencePool(traces=["TX-1"], approvals={"AP-1": 110_000})
    assert not check_freeze(rules, "BCB", "BC-1", 130_000, small, NOON).is_ready
    enough = EvidencePool(traces=["TX-1"], approvals={"AP-1": 130_000})
    [request] = check_freeze(rules, "BCB", "BC-1", 130_000, enough, NOON).requests
    assert request.evidence == ["TX-1", "AP-1"]


def test_temporary_freeze_bridges_missing_proof_and_unclear_cases() -> None:
    rules = book(
        rule(Topic.FREEZE, Evidence.TRACE, Evidence.POLICE_REPORT),
        rule(Topic.TEMPORARY_FREEZE, Evidence.TRACE, basis="DOC-2"),
    )
    [request] = check_freeze(rules, "BCB", "BC-1", 900, FULL, NOON).requests
    assert request.basis == "DOC-2"

    only_normal = book(rule(Topic.FREEZE, Evidence.TRACE))
    unclear = check_freeze(only_normal, "BCB", "BC-1", 900, FULL, NOON, only_temporary=True)
    assert not unclear.is_ready


def test_channel_depends_on_the_hour_and_goes_past_midnight() -> None:
    rules = book(
        rule(Topic.FREEZE, Evidence.TRACE),
        rule(Topic.CHANNEL, channel="NIGHT", channel_from="23:30", channel_until="06:00"),
    )
    found = [
        check_freeze(rules, "BCB", "BC-1", 9, FULL, at).requests[0].channel for at in (NOON, LATE)
    ]
    assert found == [None, "NIGHT"]
    assert check_freeze(rules, "BCB", "BC-1", 9, FULL, LATE.replace(hour=5)).requests[0].channel


def test_no_rule_means_no_freeze() -> None:
    assert not check_freeze(book(), "BCB", "BC-1", 900, FULL, NOON).is_ready


def test_confirm_uses_the_freeze_rule_when_there_is_no_rule_of_its_own() -> None:
    rules = book(rule(Topic.FREEZE, Evidence.TRACE, Evidence.CALLER_STATEMENT))
    found = check_confirm(rules, "BCB", "FZ-1", 900, FULL).confirm
    assert found and found.evidence == ["TX-1", "ST-1"]
    bare = check_confirm(rules, "BCB", "FZ-1", 900, EvidencePool(traces=["TX-1"]))
    assert bare.missing == [Evidence.CALLER_STATEMENT]


def test_unspecified_proof_falls_back_to_the_freeze_rule() -> None:
    rules = book(rule(Topic.FREEZE, Evidence.TRACE, Evidence.CALLER_STATEMENT), rule(Topic.CONFIRM))
    found = check_confirm(rules, "BCB", "FZ-1", 900, FULL).confirm
    assert found and found.evidence == ["TX-1", "ST-1"]
    no_trace = check_freeze(book(rule(Topic.FREEZE)), "BCB", "BC-1", 900, EvidencePool(), NOON)
    assert no_trace.missing == [Evidence.TRACE]


def test_release_says_what_is_missing() -> None:
    rules = book(rule(Topic.RELEASE, Evidence.ACCOUNT_CHECK, Evidence.CALLER_STATEMENT))
    assert check_release(rules, "BCB", "FZ-1", 9, FULL, "why").release
    nothing = check_release(rules, "BCB", "FZ-1", 9, EvidencePool(), "why")
    assert nothing.missing == [Evidence.ACCOUNT_CHECK, Evidence.CALLER_STATEMENT]
