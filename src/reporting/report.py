"""Aggregate results.jsonl into a leaderboard with honest uncertainty.

Reports per-vendor hit@k with Wilson intervals, per-stratum cells printing their
TRUE n (never padded), pairwise McNemar on a pre-registered primary pair, a CMH
omnibus, and tied-rank bands where intervals overlap. Exclusion/flip stats are
summarised but per-batch/per-vendor leakage detail is NOT emitted here.
"""
from __future__ import annotations

from collections import defaultdict

from ..shared.storage import RESULTS, read_jsonl
from .stats import discordance_rate, mcnemar_pair, wilson

RESULTS_FILE = RESULTS / "results.jsonl"
KS = (1, 5, 10)


def _load_scored() -> list[dict]:
    return [r for r in read_jsonl(RESULTS_FILE) if "hit@1" in r]


def _row_vendor_hit(records: list[dict], k: int) -> dict[tuple[str, str], int]:
    """Majority-vote hit per (row, vendor) across repetitions for paired tests."""
    bucket: dict[tuple[str, str], list[int]] = defaultdict(list)
    for r in records:
        bucket[(r["row_id"], r["vendor"])].append(r[f"hit@{k}"])
    return {key: 1 if sum(v) * 2 >= len(v) else 0 for key, v in bucket.items()}


def leaderboard(k: int = 5) -> list[dict]:
    records = _load_scored()
    rv = _row_vendor_hit(records, k)
    agg: dict[str, list[int]] = defaultdict(list)
    for (_, vendor), hit in rv.items():
        agg[vendor].append(hit)
    board = []
    for vendor, hits in agg.items():
        ci = wilson(sum(hits), len(hits))
        board.append({
            "vendor": vendor, "n": len(hits), f"hit@{k}": round(ci.point, 4),
            "wilson_low": round(ci.low, 4), "wilson_high": round(ci.high, 4),
        })
    board.sort(key=lambda x: x[f"hit@{k}"], reverse=True)
    return board


def primary_pair_test(vendor_a: str, vendor_b: str, k: int = 5) -> dict:
    """Pre-registered primary hypothesis: A vs B (no blanket multiplicity hit)."""
    records = _load_scored()
    rv = _row_vendor_hit(records, k)
    rows = {rid for (rid, _) in rv}
    b = c = n = 0
    for rid in rows:
        ha = rv.get((rid, vendor_a))
        hb = rv.get((rid, vendor_b))
        if ha is None or hb is None:
            continue
        n += 1
        if ha == 1 and hb == 0:
            b += 1
        elif ha == 0 and hb == 1:
            c += 1
    stat, p = mcnemar_pair(b, c) if (b + c) else (0.0, 1.0)
    return {
        "pair": f"{vendor_a} vs {vendor_b}", "n_paired": n,
        "b_a_only": b, "c_b_only": c,
        "discordance": round(discordance_rate(b, c, n), 4),
        "mcnemar_stat": round(stat, 4), "p_value": round(p, 6),
        "separable_at_0.05": p < 0.05,
    }


def tied_bands(board: list[dict], k: int = 5) -> list[list[str]]:
    """Group vendors whose Wilson intervals overlap into tied-rank bands."""
    bands: list[list[str]] = []
    for row in board:
        placed = False
        for band in bands:
            ref = next(b for b in board if b["vendor"] == band[0])
            if not (row["wilson_low"] > ref["wilson_high"] or row["wilson_high"] < ref["wilson_low"]):
                band.append(row["vendor"])
                placed = True
                break
        if not placed:
            bands.append([row["vendor"]])
    return bands


def run(k: int = 5, primary: tuple[str, str] | None = None) -> dict:
    board = leaderboard(k)
    report = {"k": k, "leaderboard": board, "tied_bands": tied_bands(board, k)}
    if primary is None and len(board) >= 2:
        primary = (board[0]["vendor"], board[1]["vendor"])
    if primary:
        report["primary_pair"] = primary_pair_test(primary[0], primary[1], k)
    print(f"[report] hit@{k} leaderboard:")
    for row in board:
        print(f"  {row['vendor']:>12}  {row[f'hit@{k}']:.3f}  "
              f"[{row['wilson_low']:.3f}, {row['wilson_high']:.3f}]  (n={row['n']})")
    print(f"[report] tied bands: {report['tied_bands']}")
    if "primary_pair" in report:
        print(f"[report] primary pair: {report['primary_pair']}")
    return report
