"""Backfill / refresh slice tags on existing rows in place.

Slices are deterministic from a row's source + metadata, so they can be assigned
without re-fetching. Rewrites data/golden/golden.jsonl and data/splits/splits.jsonl
with current slice assignments. Safe to re-run whenever the taxonomy changes.
"""
from __future__ import annotations

from .probe.queries import build_variants
from .shared.storage import GOLDEN, SPLITS, read_jsonl, write_jsonl
from .slices import assign_slices

GOLDEN_FILE = GOLDEN / "golden.jsonl"
SPLIT_FILE = SPLITS / "splits.jsonl"


def _reslice_file(path) -> dict[str, int]:
    rows = list(read_jsonl(path))
    if not rows:
        return {}
    counts: dict[str, int] = {}
    for r in rows:
        r["slices"] = assign_slices(r)
        # backfill query forms for rows verified before query_variants existed,
        # deriving the descriptive (token-free) form from the stored query.
        if not r.get("query_variants"):
            r["query_variants"] = build_variants(
                descriptive=r.get("query", ""), token=r.get("truth_token", ""))
        for s in r["slices"]:
            counts[s] = counts.get(s, 0) + 1
    write_jsonl(path, rows)
    return counts


def run() -> dict[str, int]:
    _reslice_file(GOLDEN_FILE)
    counts = _reslice_file(SPLIT_FILE)
    print(f"[reslice] slice row-counts: {dict(sorted(counts.items(), key=lambda x: -x[1]))}")
    return counts


if __name__ == "__main__":
    run()
