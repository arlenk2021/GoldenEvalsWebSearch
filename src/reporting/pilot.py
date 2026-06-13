"""Pilot sizing: read probe results, measure discordance for the top pair, and
report the n required to power the observed gap. Run this BEFORE freezing the
cohort size (the design doc's n=500 is not assumed — it is derived here).
"""
from __future__ import annotations

from .report import _load_scored, _row_vendor_hit, leaderboard
from .stats import mcnemar_power, required_n


def size_cohort(k: int = 5, power: float = 0.8) -> dict:
    board = leaderboard(k)
    if len(board) < 2:
        return {"error": "need >=2 vendors with results"}
    a, b = board[0]["vendor"], board[1]["vendor"]
    rv = _row_vendor_hit(_load_scored(), k)
    rows = {rid for (rid, _) in rv}
    b_only = c_only = n = 0
    for rid in rows:
        ha, hb = rv.get((rid, a)), rv.get((rid, b))
        if ha is None or hb is None:
            continue
        n += 1
        if ha and not hb:
            b_only += 1
        elif hb and not ha:
            c_only += 1
    if n == 0:
        return {"error": "no paired rows"}
    b_rate, c_rate = b_only / n, c_only / n
    need = required_n(b_rate, c_rate, power=power)
    out = {
        "pair": f"{a} vs {b}", "pilot_n": n,
        "discordance": round(b_rate + c_rate, 4),
        "gap_pp": round((b_rate - c_rate) * 100, 2),
        "required_n_for_power": need,
        "power_at_pilot_n": round(mcnemar_power(n, b_rate, c_rate), 3),
        "target_power": power,
    }
    print(f"[pilot] {out}")
    return out
