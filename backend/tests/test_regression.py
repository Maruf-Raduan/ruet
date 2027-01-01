from app.assess.regression import FEATURES, fit, theft_probability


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
