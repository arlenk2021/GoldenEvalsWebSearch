"""Statistics for the leaderboard — built to the critique's corrected stance.

- Wilson score intervals everywhere (never normal-approx on proportions).
- McNemar on a PRE-REGISTERED primary pair (not blanket Holm across 15 pairs,
  which silently destroys the power the n target assumes).
- A global Cochran–Mantel–Haenszel across vendors as the omnibus test.
- Discordance + post-hoc power helpers so n is DERIVED from a pilot, not assumed.
- CUSUM on a stable anchor set for overfit/regression detection.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

from scipy import stats
from statsmodels.stats.contingency_tables import StratifiedTable, mcnemar
from statsmodels.stats.proportion import proportion_confint


@dataclass
class Interval:
    point: float
    low: float
    high: float


def wilson(hits: int, n: int, alpha: float = 0.05) -> Interval:
    if n == 0:
        return Interval(0.0, 0.0, 0.0)
    low, high = proportion_confint(hits, n, alpha=alpha, method="wilson")
    return Interval(hits / n, low, high)


def mcnemar_pair(b: int, c: int) -> tuple[float, float]:
    """Paired test on discordant counts b (A hit, B miss) and c (A miss, B hit).

    Returns (statistic, p_value). Uses exact binomial for small discordance.
    """
    table = [[0, b], [c, 0]]
    exact = (b + c) < 25
    res = mcnemar(table, exact=exact, correction=not exact)
    return float(res.statistic), float(res.pvalue)


def discordance_rate(b: int, c: int, n: int) -> float:
    return (b + c) / n if n else 0.0


def mcnemar_power(n: int, b_rate: float, c_rate: float, alpha: float = 0.05) -> float:
    """Approximate power of McNemar's test (Connor 1987 normal approx).

    b_rate, c_rate are the two discordant-cell probabilities (b_rate+c_rate is
    the discordance). Use the pilot's observed rates to size the real cohort.
    """
    psi = b_rate + c_rate
    if psi == 0:
        return 0.0
    diff = abs(b_rate - c_rate)
    z_a = stats.norm.ppf(1 - alpha / 2)
    # noncentrality under the alternative
    num = diff * math.sqrt(n) - z_a * math.sqrt(psi)
    return float(stats.norm.cdf(num / math.sqrt(psi - diff**2)) if psi > diff**2 else 1.0)


def required_n(b_rate: float, c_rate: float, power: float = 0.8, alpha: float = 0.05) -> int:
    """Smallest n reaching `power` for McNemar given pilot discordant rates."""
    psi = b_rate + c_rate
    diff = abs(b_rate - c_rate)
    if diff == 0:
        return math.inf  # type: ignore[return-value]
    z_a = stats.norm.ppf(1 - alpha / 2)
    z_b = stats.norm.ppf(power)
    n = ((z_a * math.sqrt(psi) + z_b * math.sqrt(psi - diff**2)) / diff) ** 2
    return math.ceil(n)


def cmh_global(tables: list[list[list[int]]]) -> tuple[float, float]:
    """Cochran–Mantel–Haenszel omnibus across strata/vendors. Returns (stat, p)."""
    st = StratifiedTable(tables)
    res = st.test_null_odds()
    return float(res.statistic), float(res.pvalue)


def cusum(values: list[float], target: float, k: float = 0.5) -> list[float]:
    """One-sided upper CUSUM of (value - target). Run on the anchor set only."""
    out, acc = [], 0.0
    for v in values:
        acc = max(0.0, acc + (v - target - k))
        out.append(acc)
    return out
