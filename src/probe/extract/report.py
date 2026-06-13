"""Extraction leaderboard: per-vendor token-survival rate with Wilson intervals."""
from __future__ import annotations

from collections import defaultdict

from ...shared.storage import RESULTS, read_jsonl
from ...reporting.stats import wilson

EXTRACTION_FILE = RESULTS / "extraction.jsonl"


def run() -> list[dict]:
    by_vendor: dict[str, list[int]] = defaultdict(list)
    errors: dict[str, int] = defaultdict(int)
    for r in read_jsonl(EXTRACTION_FILE):
        if "hit" in r:
            by_vendor[r["vendor"]].append(r["hit"])
        if "error" in r:
            errors[r["vendor"]] += 1

    # Every vendor that was attempted appears, even if it ONLY errored
    # (nothing silently dropped).
    board = []
    for vendor in sorted(set(by_vendor) | set(errors)):
        hits = by_vendor.get(vendor, [])
        ci = wilson(sum(hits), len(hits)) if hits else None
        board.append({
            "vendor": vendor, "n": len(hits),
            "token_survival": round(ci.point, 4) if ci else None,
            "wilson_low": round(ci.low, 4) if ci else None,
            "wilson_high": round(ci.high, 4) if ci else None,
            "errors": errors.get(vendor, 0),
        })
    board.sort(key=lambda x: (x["token_survival"] is None, -(x["token_survival"] or 0)))
    print("[extract-report] token-survival rate by vendor:")
    for row in board:
        if row["token_survival"] is None:
            print(f"  {row['vendor']:>11}  --no scored rows--  (errors={row['errors']})")
        else:
            print(f"  {row['vendor']:>11}  {row['token_survival']:.3f}  "
                  f"[{row['wilson_low']:.3f}, {row['wilson_high']:.3f}]  "
                  f"(n={row['n']}, errors={row['errors']})")
    return board
