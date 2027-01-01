from pathlib import Path

from app.assess.regression import FEATURES, fit, theft_probability

APP = Path(__file__).parent.parent / "app"


def test_mule_account_looks_likelier_than_an_old_shop():
    mule = theft_probability(
        {"STORY_OF_THEFT", "NEVER_DEALT_BEFORE", "LEFT_QUICKLY", "QUIET_BEFORE"}
    )
    shop = theft_probability({"STORY_OF_THEFT", "NEVER_DEALT_BEFORE", "ESTABLISHED_SHOP"})
    assert mule > 0.8
    assert shop < 0.4


def test_no_number_without_known_signals():
    assert theft_probability(set()) is None
    assert theft_probability({"REGULAR_SENDER"}) is None


def test_fit_learns_the_direction_of_a_signal():
    cases = [({"LEFT_QUICKLY"}, True), ({"LONG_HISTORY"}, False)] * 20
    _, weights = fit(cases, steps=50)
    assert weights["LEFT_QUICKLY"] > 0 > weights["LONG_HISTORY"]
    assert set(weights) == set(FEATURES)


def test_a_sim_change_says_nothing_about_theft():
    """City Notice 2: a recent SIM change alone is not a sign of fraud."""
    names = {"STORY_OF_THEFT", "NEVER_DEALT_BEFORE"}
    assert "SIM_CHANGED" not in FEATURES
    assert theft_probability({*names, "SIM_CHANGED"}) == theft_probability(names)
    assert theft_probability({"SIM_CHANGED"}) is None


def test_only_the_portal_shows_it_and_no_decision_uses_it():
    users = {
        path.relative_to(APP).as_posix()
        for path in APP.rglob("*.py")
        if "assess.regression" in path.read_text(encoding="utf-8")
    }
    assert users <= {"portal/case_file.py", "assess/regression.py"}
