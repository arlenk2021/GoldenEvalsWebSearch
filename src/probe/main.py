"""web_search probe/scoring harness.

For each golden row in the chosen split:
  1. Liveness gate (batch-wide exclusion, never charged as a miss).
  2. Query each vendor with the chosen QUERY FORM (default: descriptive — the
     honest discriminator; token_in_query is the easy navigational form).
  3. Score hit@{1,5} as set membership against the equivalence class.
  4. On a miss, run mirror AUTO-PROMOTION: any returned URL holding the truth
     token is promoted into the class (logged to adjudication) so an
     unanticipated mirror is not a false miss. Then classify the miss.

Vendors see only the query — never the gold URL or its metadata.
Results -> data/results/results.jsonl. k is PINNED per snapshot (see KS).
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone

from ..shared.config import get_settings
from ..shared.storage import (RESULTS, SPLITS, log_adjudication, log_rejection,
                              read_jsonl, write_jsonl)
from ..shared.urls import EquivalenceClass
from .queries import DEFAULT_FORM
from .scoring import (MISS_NOT_FOUND, MISS_MIRROR_PROMOTED, MISS_RANKED_BELOW_K,
                      SENTINEL_NOT_INDEXED, SENTINEL_RANKED_BELOW_K,
                      find_promotions, first_correct_rank, hit_at_k, liveness_gate)
from .vendors.adapters import REGISTRY
from .vendors.base import VendorUnavailable

SPLIT_FILE = SPLITS / "splits.jsonl"
RESULTS_FILE = RESULTS / "results.jsonl"
KS = (1, 5)                         # PINNED per snapshot; do not vary mid-cohort
PROMOTE_DEPTH = max(KS)            # only fetch/promote within the scored window
DEAD_REASON_ABORT_FRACTION = 0.10


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _query_for(row: dict, form: str) -> str | None:
    variants = row.get("query_variants") or {}
    return variants.get(form) or (row.get("query") if form == DEFAULT_FORM else None)


def _classify_miss(returned: list[str], eq: EquivalenceClass, promoted: bool) -> str:
    rank = first_correct_rank(returned, eq)        # eq already includes promotions
    if promoted and rank != -1 and rank > max(KS):
        return MISS_RANKED_BELOW_K
    if promoted:
        return MISS_MIRROR_PROMOTED                # promoted but still below k
    if rank != -1:
        return MISS_RANKED_BELOW_K
    return MISS_NOT_FOUND                          # not_indexed-or-deeper (needs sentinel)


async def _sentinel_verdict(vendor, row: dict, eq: EquivalenceClass) -> str:
    """Split a sentinel `not_found` miss into its real cause via a SECOND search.

    The bench OWNS the sentinel page and minted a globally-unique truth token, so
    the token_in_query variant is a pure navigational/indexing probe: if even that
    surfaces the canonical URL anywhere in the returned results, the page is
    indexed and the descriptive query just ranked it below k; otherwise the vendor
    has not indexed the page at all. This is ONE extra search — no further retries.
    Vendor errors propagate to the caller, which records them as today.
    """
    token_query = _query_for(row, "token_in_query")
    if not token_query:
        return SENTINEL_NOT_INDEXED
    urls = await vendor.search(token_query, max(KS))
    return SENTINEL_RANKED_BELOW_K if first_correct_rank(urls, eq) != -1 else SENTINEL_NOT_INDEXED


async def _probe_row(row: dict, vendors: list, reps: int, form: str) -> list[dict]:
    query = _query_for(row, form)
    if query is None:
        return []
    # one equivalence class per row, shared across vendors so a mirror promoted
    # by vendor A counts for the rest of the batch.
    members = row["equivalence_members"]
    eq = EquivalenceClass(members[0], members[1:])
    token = row["truth_token"]
    out: list[dict] = []
    for v in vendors:
        for rep in range(reps):
            try:
                urls = await v.search(query, max(KS))
            except VendorUnavailable:
                break
            except Exception as exc:
                out.append({"row_id": row["row_id"], "vendor": v.name, "rep": rep,
                            "query_form": form, "error": repr(exc)[:200], "ts": _now()})
                continue

            h = hit_at_k(urls, eq.members, KS)
            promoted_here: list[str] = []
            if not h[max(KS)]:
                for ret_url, final_url in await find_promotions(urls, eq, token, PROMOTE_DEPTH):
                    eq.add(ret_url)
                    eq.add(final_url)
                    promoted_here.append(ret_url)
                    log_adjudication(row["row_id"], "mirror_promoted",
                                     {"url": ret_url, "final": final_url, "vendor": v.name},
                                     ts=_now())
                if promoted_here:
                    h = hit_at_k(urls, eq.members, KS)  # rescore with the promoted mirror

            miss_reason = None if h[max(KS)] else _classify_miss(urls, eq, bool(promoted_here))
            # Sentinel discriminator (Layer 1): only on a sentinel row whose
            # descriptive probe truly missed (no class member in top-k, nothing
            # promoted), issue ONE token_in_query indexing probe to split the
            # `not_found` miss into not_indexed vs ranked_below_k. `miss_reason`
            # stays `not_found`; sentinel_verdict carries the split. Null for all
            # non-sentinel rows and for any sentinel hit/promotion.
            sentinel_verdict = None
            if (row["stratum"] == "sentinel" and not h[max(KS)]
                    and not promoted_here and form == "descriptive"):
                try:
                    sentinel_verdict = await _sentinel_verdict(v, row, eq)
                except Exception:
                    # token-probe failed; keep the descriptive record honest and
                    # leave the verdict unresolved rather than dropping the row.
                    sentinel_verdict = None
            out.append({
                "row_id": row["row_id"], "stratum": row["stratum"], "split": row["split"],
                "source": row.get("source"), "vendor": v.name, "rep": rep,
                "query_form": form,
                **{f"hit@{k}": h[k] for k in KS},
                "first_rank": first_correct_rank(urls, eq),
                "miss_reason": miss_reason,
                "sentinel_verdict": sentinel_verdict,
                "promoted": promoted_here,
                "n_results": len(urls), "ts": _now(),
            })
    return out


async def run(split: str = "public", vendor: str = "all", limit: int | None = None,
              form: str = DEFAULT_FORM, source: str | None = None,
              reps: int | None = None) -> int:
    s = get_settings()
    reps = reps if reps is not None else s.probe_repetitions
    rows = [r for r in read_jsonl(SPLIT_FILE) if split == "all" or r.get("split") == split]
    if source:
        wanted = {x.strip() for x in source.split(",")}
        rows = [r for r in rows if r.get("source") in wanted]
    if limit:
        rows = rows[:limit]
    names = list(REGISTRY) if vendor == "all" else [x.strip() for x in vendor.split(",")]
    vendors = [REGISTRY[n]() for n in names if n in REGISTRY]

    # 1) liveness gate, batch-wide exclusion
    live_rows, dead_reasons = [], {}
    for r in rows:
        lv = await liveness_gate(r["canonical_url"], r["truth_token"])
        if lv.alive:
            live_rows.append(r)
        else:
            dead_reasons[lv.reason] = dead_reasons.get(lv.reason, 0) + 1
            log_rejection(r["row_id"], f"liveness_{lv.reason}", r["canonical_url"], ts=_now())
    if rows:
        for reason, cnt in dead_reasons.items():
            if cnt / len(rows) > DEAD_REASON_ABORT_FRACTION:
                print(f"[probe] ABORT: {cnt}/{len(rows)} rows failed liveness for "
                      f"'{reason}' (>{DEAD_REASON_ABORT_FRACTION:.0%}); batch biased.")
                return 0

    records: list[dict] = []
    for r in live_rows:
        records.extend(await _probe_row(r, vendors, reps, form))
    write_jsonl(RESULTS_FILE, records, append=True)
    print(f"[probe] {len(live_rows)}/{len(rows)} rows live; form={form}; "
          f"{len(records)} records; dead={dead_reasons}")
    return len(records)


def run_sync(split: str = "public", vendor: str = "all", limit: int | None = None,
             form: str = DEFAULT_FORM, source: str | None = None,
             reps: int | None = None) -> int:
    return asyncio.run(run(split=split, vendor=vendor, limit=limit, form=form,
                           source=source, reps=reps))
