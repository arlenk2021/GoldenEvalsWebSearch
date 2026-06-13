"""Export the PUBLIC-split scored data behind a published leaderboard so anyone
can replicate the numbers. Holdout rows and the HMAC salt are never emitted.

Two artifacts per snapshot:
  * <snapshot>-rows.json     the public golden rows that were scored: the query
                             actually sent, the accepted golden-URL equivalence
                             class, the truth token, token depth, stratum, slices.
  * <snapshot>-results.json  the per-(row,vendor) outcomes: hit@k, first_rank,
                             miss_reason, sentinel_verdict, promotions, n_results.

Only rows that were actually scored (appear in results) are exported, so the row
set matches the published n exactly — not the larger un-probed cohort.
"""
from __future__ import annotations

import json
from pathlib import Path

from .shared.storage import SPLITS, RESULTS

SPLIT_FILE = SPLITS / "splits.jsonl"
RESULTS_FILE = RESULTS / "results.jsonl"

# Fields safe + useful for replication. No salt, no split-internal material.
ROW_FIELDS = ("row_id", "query", "query_variants", "canonical_url",
              "equivalence_members", "truth_token", "token_depth",
              "canonical_chars", "stratum", "source", "slices")
RESULT_FIELDS = ("row_id", "vendor", "rep", "query_form", "hit@1", "hit@5",
                 "first_rank", "miss_reason", "sentinel_verdict", "promoted",
                 "n_results", "ts")


def _read(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def export(snapshot_id: str, generated_at: str, out_dir: str | Path) -> dict:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)

    # The scored public set is FROZEN by the results records (each carries the
    # split it was scored under). We export exactly those rows, keyed by row_id,
    # regardless of any later re-split of a grown cohort — so the published row
    # set always matches the board's n. (These rows were already disclosed via
    # the board; the current, never-scored holdout stays withheld.)
    results = [r for r in _read(RESULTS_FILE) if r.get("split") == "public" and "hit@1" in r]
    scored_ids = {r["row_id"] for r in results}
    by_id = {r["row_id"]: r for r in _read(SPLIT_FILE)}

    rows = []
    for rid in sorted(scored_ids):
        src = by_id.get(rid)
        if not src:
            continue
        rows.append({k: src.get(k) for k in ROW_FIELDS})

    res_out = [{k: r.get(k) for k in RESULT_FIELDS} for r in results]

    meta = {
        "snapshot_id": snapshot_id,
        "generated_at": generated_at,
        "license": "CC-BY-4.0",
        "split": "public",
        "holdout_excluded": True,
        "salt_published": False,
        "n_rows": len(rows),
        "n_result_records": len(res_out),
        "methodology": "https://arlenkumar.com/bench/methodology",
        "note": ("Public-split golden rows and per-vendor outcomes behind "
                 f"{snapshot_id}. Replicate: re-issue each row's descriptive "
                 "query to a vendor, normalize URLs, and check set-membership "
                 "against equivalence_members; or audit the recorded results "
                 "directly. Holdout rows are withheld; the HMAC split salt is "
                 "never published."),
    }
    rows_doc = {**meta, "field_descriptions": {
        "query": "the descriptive (token-free) query actually sent to vendors",
        "equivalence_members": "normalized URLs that all count as the one correct answer",
        "truth_token": "identifier that must appear on the fetched page (CVE / FR docnum / SEC accession)",
        "token_depth": "char offset of the truth token in the canonical main content",
    }, "rows": rows}
    results_doc = {**meta, "field_descriptions": {
        "hit@1/hit@5": "1 if a golden URL is in the vendor's top 1 / top 5",
        "first_rank": "1-based rank of the first correct URL, or -1",
        "miss_reason": "ranked_below_k | mirror_not_in_class | not_found (on a miss)",
        "sentinel_verdict": "not_indexed | ranked_below_k (sentinel rows only; else null)",
        "promoted": "URLs auto-promoted into the equivalence class (held the truth token)",
    }, "results": res_out}

    rows_path = out / f"{snapshot_id}-rows.json"
    results_path = out / f"{snapshot_id}-results.json"
    rows_path.write_text(json.dumps(rows_doc, indent=2, ensure_ascii=False), encoding="utf-8")
    results_path.write_text(json.dumps(results_doc, indent=2, ensure_ascii=False), encoding="utf-8")
    return {"rows": str(rows_path), "results": str(results_path),
            "n_rows": len(rows), "n_results": len(res_out)}
