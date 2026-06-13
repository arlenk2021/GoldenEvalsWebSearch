"""Freeze a release snapshot.

Writes the PUBLIC split to Parquet plus a SHA256 manifest. The holdout rows and
the HMAC salt are never included, so the published artifact cannot be used to
recover holdout membership. Per-cell counts print their true n.
"""
from __future__ import annotations

import hashlib
import json
from collections import Counter
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from .shared.storage import SNAPSHOTS, SPLITS, read_jsonl

SPLIT_FILE = SPLITS / "splits.jsonl"


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    h.update(path.read_bytes())
    return h.hexdigest()


def freeze(version: str) -> Path:
    rows = list(read_jsonl(SPLIT_FILE))
    public = [r for r in rows if r.get("split") == "public"]
    if not public:
        raise RuntimeError("no public rows to freeze; run split first")

    out_dir = SNAPSHOTS / version
    out_dir.mkdir(parents=True, exist_ok=True)

    # Drop nothing that's needed for scoring; the salt is never in these rows.
    table = pa.Table.from_pylist(public)
    parquet_path = out_dir / "public.parquet"
    pq.write_table(table, parquet_path)

    counts = Counter(r["stratum"] for r in public)
    manifest = {
        "version": version,
        "license": "CC-BY-4.0",
        "n_public": len(public),
        "n_per_stratum": dict(counts),  # true n per cell, never padded
        "files": {parquet_path.name: _sha256(parquet_path)},
        "note": "holdout rows and HMAC salt are intentionally excluded",
    }
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"[snapshot] froze {len(public)} public rows -> {out_dir}")
    print(f"[snapshot] per-stratum n: {dict(counts)}")
    return out_dir
