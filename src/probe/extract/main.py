"""web_extraction probe.

For each golden row, hand the canonical URL to each extraction vendor and score
hit = (truth token survives extraction). Same liveness contract as web_search:
a row whose own gold page no longer carries the token in main content is excluded
batch-wide, never charged to a vendor.

Results -> data/results/extraction.jsonl. Token match is whitespace-normalized
substring; FR doc numbers / CVE IDs / accession numbers are exact strings.
"""
from __future__ import annotations

import asyncio
import re
from datetime import datetime, timezone

from ...shared.storage import RESULTS, SPLITS, log_rejection, read_jsonl, write_jsonl
from ..scoring import liveness_gate
from .adapters import REGISTRY
from ..vendors.base import VendorUnavailable

SPLIT_FILE = SPLITS / "splits.jsonl"
EXTRACTION_FILE = RESULTS / "extraction.jsonl"
_WS = re.compile(r"\s+")

# Anti-bot / access-wall interstitials. A miss because the vendor got one of
# these is a DIFFERENT capability gap (bot-blocking) than extracting real content
# that happened to lack the token — so we classify it separately.
_BLOCK_SIGNATURES = (
    "request access", "aggressive automated scraping", "just a moment",
    "attention required", "verify you are human", "are you a robot",
    "captcha", "access denied", "enable javascript", "cloudflare",
    "unusual traffic", "403 forbidden",
)


def classify_miss(text: str) -> str:
    if not text or not text.strip():
        return "empty"
    low = text.lower()
    if any(sig in low for sig in _BLOCK_SIGNATURES):
        return "blocked"
    return "token_absent"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def token_locate(token: str, text: str) -> tuple[int, int]:
    """Return (offset, total_len) of the token in whitespace-normalized text.

    offset is the char index where the token first appears, or -1 if absent.
    Recording the offset lets us separate "token survived" from "token survived
    only because it sat in the title/first snippet" — CVE IDs live at offset ~0
    (title/URL) and survive any truncation, while FR doc numbers live deep in the
    body and die under truncation. Depth-conditional survival defuses that confound.
    """
    if not text:
        return -1, 0
    norm = _WS.sub(" ", text)
    idx = norm.find(token)
    if idx < 0:
        # tolerate internal-whitespace differences; offset then unknown -> 0-len marker
        if _WS.sub("", token) in _WS.sub("", text):
            return 0, len(norm)
        return -1, len(norm)
    return idx, len(norm)


def token_survives(token: str, text: str) -> bool:
    return token_locate(token, text)[0] >= 0


async def _extract_row(row: dict, vendors: list, reps: int) -> list[dict]:
    out: list[dict] = []
    token = row["truth_token"]
    for v in vendors:
        for rep in range(reps):
            try:
                text = await v.extract(row["canonical_url"])
            except VendorUnavailable:
                break  # no key — skip this vendor entirely
            except Exception as exc:
                out.append({"row_id": row["row_id"], "vendor": v.name, "rep": rep,
                            "error": repr(exc)[:200], "ts": _now()})
                continue
            offset, norm_len = token_locate(token, text)
            hit = int(offset >= 0)
            out.append({
                "row_id": row["row_id"], "stratum": row["stratum"], "split": row["split"],
                "vendor": v.name, "rep": rep,
                "hit": hit,
                "token_offset": offset,        # -1 absent; ~0 = title/snippet zone
                "miss_reason": None if hit else classify_miss(text),
                "chars": len(text), "norm_chars": norm_len, "ts": _now(),
            })
    return out


async def run(split: str = "public", vendor: str = "all",
              limit: int | None = None, reps: int | None = None,
              source: str | None = None) -> int:
    rows = [r for r in read_jsonl(SPLIT_FILE) if split == "all" or r.get("split") == split]
    if source:
        wanted = {s.strip() for s in source.split(",")}
        rows = [r for r in rows if r.get("source") in wanted]
    if limit:
        rows = rows[:limit]
    # accept "all", a single name, or a comma-separated subset
    names = list(REGISTRY) if vendor == "all" else [v.strip() for v in vendor.split(",")]
    vendors = [REGISTRY[n]() for n in names if n in REGISTRY]
    reps = reps if reps is not None else 1  # extraction is deterministic-ish; default 1

    live: list[dict] = []
    for r in rows:
        lv = await liveness_gate(r["canonical_url"], r["truth_token"])
        if lv.alive:
            live.append(r)
        else:
            log_rejection(r["row_id"], f"liveness_{lv.reason}", r["canonical_url"], ts=_now())

    records: list[dict] = []
    for r in live:
        records.extend(await _extract_row(r, vendors, reps))
    write_jsonl(EXTRACTION_FILE, records, append=True)
    scored = [x for x in records if "hit" in x]
    print(f"[extract] {len(live)}/{len(rows)} rows live; {len(scored)} extraction results")
    return len(scored)


def run_sync(split: str = "public", vendor: str = "all",
             limit: int | None = None, reps: int | None = None,
             source: str | None = None) -> int:
    return asyncio.run(run(split=split, vendor=vendor, limit=limit, reps=reps, source=source))
