"""Stats: Wilson, McNemar, and the pilot power/sizing helpers."""
from src.reporting.stats import mcnemar_pair, mcnemar_power, required_n, wilson


def test_wilson_bounds():
    ci = wilson(50, 100)
    assert ci.low < 0.5 < ci.high
    assert 0 <= ci.low and ci.high <= 1


def test_mcnemar_symmetric_is_nonsignificant():
    _, p = mcnemar_pair(10, 10)
    assert p > 0.5


def test_mcnemar_lopsided_is_significant():
    _, p = mcnemar_pair(20, 2)
    assert p < 0.05


def test_required_n_grows_with_discordance():
    # For a FIXED marginal gap, McNemar n scales as discordance/gap^2:
    # higher discordance (vendors disagree more) => larger n. n=500 powers a
    # ~3.6pp gap only when discordance is LOW (<~0.08).
    gap = 0.036
    low_disc = required_n((0.08 + gap) / 2, (0.08 - gap) / 2)   # discordance 0.08
    high_disc = required_n((0.40 + gap) / 2, (0.40 - gap) / 2)  # discordance 0.40
    assert low_disc < high_disc
    assert low_disc <= 500 < high_disc
    assert mcnemar_power(low_disc, (0.08 + gap) / 2, (0.08 - gap) / 2) >= 0.79
