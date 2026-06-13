"""Layer-3 publish bridge: ENGINE results.jsonl -> SITE snapshot contract JSON.

`gev publish --primitive web_search --snapshot <id> --out <path>` reads the
scored web-search run (``data/results/results.jsonl``) plus the split metadata
(``data/splits/splits.jsonl``), reuses the existing reporting helpers
(``reporting.report`` for the Wilson leaderboard / tied bands / primary-pair
McNemar and ``reporting.slices`` for the per-slice wins matrix), and emits a JSON
payload whose keys match the public SITE data contract
(``bench/api/web_search-2026-q3.json``) EXACTLY so the bench generator can consume
it without reshaping.

Status honesty (the whole point of this bridge):
  - The payload is ``status="illustrative"`` and carries the prototype disclaimer
    UNLESS a real scored run clears VERIFY_GATE (see ``decide_status``).
  - With the current data — 4 vendors, ~62 public rows each, hit@1/hit@5 scored
    but cost/latency/retrievability not yet collected — the gate is NOT met
    (coverage is not reconciled because cost_per_correct is absent), so it
    correctly emits ``illustrative``. The verified-flip code path exists and is
    unit-tested with tiny synthetic results in ``tests/test_publish.py``.

Integrity rules carried over from the engine:
  - Holdout rows are EXCLUDED from every published aggregate.
  - The HMAC salt / any private verify material is never read here or emitted.
  - A missing metric cell is ``null`` (rendered ``—`` on the site), NEVER 0.
"""
from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from pathlib import Path

from .reporting.report import _load_scored, _row_vendor_hit, tied_bands
from .reporting.stats import mcnemar_pair, wilson
from .shared.storage import RESULTS, SPLITS, read_jsonl
from .slices import SLICES

RESULTS_FILE = RESULTS / "results.jsonl"
SPLIT_FILE = SPLITS / "splits.jsonl"

LICENSE = "CC-BY-4.0"
LICENSE_URL = "https://creativecommons.org/licenses/by/4.0/"
METHODOLOGY_URL = "https://arlenkumar.com/bench/methodology"

DASH_SEMANTICS = (
    "A null value (rendered — on the site) means the metric is undefined or "
    "the vendor returned no coverage. It is never zero, and is excluded from "
    "ranking and from aggregates."
)
ILLUSTRATIVE_DISCLAIMER = (
    "Prototype — illustrative data. No verified vendor run has been "
    "published yet. Every figure on this surface is a placeholder and must NOT "
    "be cited as a measured result about any vendor. Figures are replaced with "
    "scored numbers when a snapshot's first full run lands; until then this "
    "status field reads 'illustrative' on every row and claim."
)
VERIFIED_DISCLAIMER = (
    "Verified — figures are aggregates of a real, deterministic scored run against "
    "hand-verified golden truth; raw per-row responses (public split) and the run "
    "script are published for reproduction."
)

DISPLAY_NAMES = {
    "exa": "Exa", "tavily": "Tavily", "serper": "Serper", "brave": "Brave",
    "firecrawl": "Firecrawl", "serpapi": "SerpAPI", "jina": "Jina",
}

# Metric catalogue for the web_search primitive — same keys/order/wording as the
# SITE contract's `metrics[]` block so the published JSON is byte-compatible.
# `engine_metric` names the field this bridge can score from results.jsonl today;
# None means "not yet collected by the engine" -> the cell publishes null (—).
WEB_SEARCH_METRICS = [
    {"key": "hit_at_1", "unit": "percent", "direction": "higher_better",
     "statistic": "proportion", "engine_metric": "hit@1",
     "description": "Share of golden queries whose normalized golden URL appears in the vendor's top 1 result."},
    {"key": "hit_at_5", "unit": "percent", "direction": "higher_better",
     "statistic": "proportion", "engine_metric": "hit@5",
     "description": "Share of golden queries whose normalized golden URL appears in the vendor's top 5 results."},
    {"key": "fresh_lt_30d", "unit": "percent", "direction": "higher_better",
     "statistic": "proportion", "engine_metric": "fresh_hit@5",
     "description": "hit@5 restricted to queries whose golden page was published in the last 30 days."},
    {"key": "retrievability_h", "unit": "hours", "direction": "lower_better",
     "statistic": "km_median", "engine_metric": None,
     "description": "Kaplan-Meier median hours from sentinel-page publication to first appearance in vendor results.",
     "dash_semantics": "vendor returns no timestamped freshness signal; excluded from ranking, never scored 0."},
    {"key": "cost_per_correct", "unit": "usd", "direction": "lower_better",
     "statistic": "ratio", "engine_metric": None,
     "description": "Billed spend on the disclosed pinned plan divided by verified-correct answers.",
     "dash_semantics": "zero correct answers; cost-per-correct is undefined, not infinite."},
    {"key": "p50_latency_ms", "unit": "ms", "direction": "lower_better",
     "statistic": "quantile", "engine_metric": None,
     "description": "Median end-to-end response latency over the cohort."},
]

# ---------------------------------------------------------------------------
# ENGINE slice  ->  SITE use-case / recommender-task map (the "question layer").
#
# Engine slices (src/slices.py SLICES) describe a query's intent. The SITE
# answers user questions through two surfaces: api/recommend.json (task x budget
# x region) and the /bench/for/<slug> decision pages. This constant is the single
# documented bridge between them: each engine slice maps to the SITE task it
# should drive and the /for page it surfaces on. `recommend.json`'s web_search
# tasks are populated from the `task` field here; the per-slice wins matrix is
# carried on the published snapshot so the /for pages can cite slice winners.
#
# `accuracy` is the snapshot metric the task ranks on (lower_better flagged so
# freshness/retrievability is ranked correctly). `for_page` is the /bench/for
# slug. Slices with task=None inform the leaderboard but do not (yet) drive a
# standalone recommender task.
# ---------------------------------------------------------------------------
SLICE_USE_CASE_MAP = {
    "company_lookup":      {"task": "agent_web_research",     "accuracy": "hit_at_5",          "for_page": "ai-agents"},
    "citation_needed":     {"task": "agent_web_research",     "accuracy": "hit_at_5",          "for_page": "ai-agents"},
    "government_registry": {"task": "agent_web_research",     "accuracy": "hit_at_5",          "for_page": "ai-agents"},
    "fresh_news":          {"task": "fresh_content_monitor",  "accuracy": "retrievability_h",  "accuracy_lower": True, "for_page": "fresh-content"},
    "technical_docs":      {"task": "page_extraction",        "accuracy": "fidelity",          "for_page": "rag-ingestion"},
    "docs_lookup":         {"task": "page_extraction",        "accuracy": "fidelity",          "for_page": "rag-ingestion"},
    "pricing_pages":       {"task": "agent_web_research",     "accuracy": "cost_per_correct",  "accuracy_lower": True, "for_page": "cost-sensitive"},
    "b2b_tools":           {"task": "agent_web_research",     "accuracy": "hit_at_5",          "for_page": "ai-agents"},
    "local_regional":      {"task": None,                     "accuracy": "hit_at_5",          "for_page": None},
    "long_tail":           {"task": None,                     "accuracy": "hit_at_5",          "for_page": None},
}

# Minimum bar a real run must clear before a snapshot may publish status="verified".
VERIFY_GATE = {
    "min_vendor_n": 50,        # at least one vendor with >= this many scored (public) rows
    "require_coverage_reconciled": True,  # every ranking metric must be scored, not null
}


def _load_meta() -> dict[str, dict]:
    return {r["row_id"]: r for r in read_jsonl(SPLIT_FILE)}


def _public_scored() -> list[dict]:
    """Scored web_search rows on the PUBLIC split only (holdout never published)."""
    return [r for r in _load_scored()
            if r.get("split") == "public" and r.get("query_form") == "descriptive"]


def _vendor_hit_rows(records: list[dict], k: int) -> dict[str, list[int]]:
    """{vendor: [per-row majority-vote hit@k]} over the supplied records."""
    rv = _row_vendor_hit(records, k)
    agg: dict[str, list[int]] = defaultdict(list)
    for (_rid, vendor), hit in rv.items():
        agg[vendor].append(hit)
    return agg


def _metric_cell(metric: dict, hits: int | None, n: int, status: str) -> dict:
    """Render one per-vendor metric cell to the SITE contract shape.

    Proportion metrics carry a Wilson 95% CI; other statistics ship the point
    estimate with ci95=null and a note. A None point estimate -> null + the
    dash_semantics string (never 0)."""
    if hits is None:
        return {"value": None, "unit": metric["unit"], "status": status,
                "dash_semantics": metric.get("dash_semantics", DASH_SEMANTICS)}
    if metric["statistic"] == "proportion":
        ci = wilson(hits, n)
        return {
            "value": round(ci.point * 100, 1), "unit": metric["unit"], "status": status,
            "ci95": [round(ci.low * 100, 1), round(ci.high * 100, 1)],
            "ci_method": "wilson_score_95",
        }
    return {"value": None, "unit": metric["unit"], "status": status, "ci95": None,
            "ci_note": "CIs for non-proportion statistics are published with the per-row scores; not yet released."}


def _fresh_hits(records: list[dict], meta: dict[str, dict], k: int) -> dict[str, tuple[int, int]]:
    """{vendor: (fresh_hits, fresh_n)} restricted to rows in the 'fresh' stratum."""
    fresh_ids = {rid for rid, m in meta.items() if m.get("stratum") == "fresh"}
    rv = _row_vendor_hit([r for r in records if r["row_id"] in fresh_ids], k)
    out: dict[str, list[int]] = defaultdict(list)
    for (_rid, vendor), hit in rv.items():
        out[vendor].append(hit)
    return {v: (sum(h), len(h)) for v, h in out.items()}


def build_slice_breakdowns(records: list[dict], meta: dict[str, dict], k: int = 5) -> dict:
    """Per-slice vendor wins matrix carried on the published snapshot.

    Mirrors reporting.slices logic (Wilson interval, tie band when CIs overlap)
    but emits JSON the SITE use-case pages can consume directly:
      slice -> {n, winner (or None on a tie), tie_band, vendors[], task, for_page}
    """
    outcomes: dict[tuple[str, str], int] = {}
    for r in records:
        key = (r["row_id"], r["vendor"])
        outcomes[key] = max(outcomes.get(key, 0), r[f"hit@{k}"])
    vendors = sorted({v for (_rid, v) in outcomes})

    slice_rows: dict[str, set[str]] = defaultdict(set)
    for rid, m in meta.items():
        for s in m.get("slices", []):
            slice_rows[s].add(rid)

    breakdowns: dict[str, dict] = {}
    for s in SLICES:
        rids = slice_rows.get(s, set())
        if not rids:
            continue
        rates = []
        for v in vendors:
            covered = [rid for rid in rids if (rid, v) in outcomes]
            if not covered:
                continue
            hits = sum(outcomes[(rid, v)] for rid in covered)
            ci = wilson(hits, len(covered))
            rates.append({"vendor": v, "display_name": DISPLAY_NAMES.get(v, v.title()),
                          "rate": round(ci.point * 100, 1),
                          "ci95": [round(ci.low * 100, 1), round(ci.high * 100, 1)],
                          "n": len(covered)})
        if not rates:
            continue
        rates.sort(key=lambda x: -x["rate"])
        top_lo = rates[0]["ci95"][0]
        band = [r["vendor"] for r in rates if r["ci95"][1] >= top_lo]
        uc = SLICE_USE_CASE_MAP.get(s, {})
        breakdowns[s] = {
            "n": max(r["n"] for r in rates),
            "winner": band[0] if len(band) == 1 else None,
            "tie_band": band,
            "vendors": rates,
            "task": uc.get("task"),
            "for_page": uc.get("for_page"),
        }
    return breakdowns


def build_recommend_block(vendors: dict, slice_breakdowns: dict, status: str) -> dict:
    """A `recommend` block the SITE can consume to drive web_search recommender
    tasks. Keyed by SITE task; each task names the engine slices feeding it, the
    accuracy metric, the current per-budget leader, and the snapshot status so the
    answer stays honestly illustrative until a verified run."""
    # group slices by the task they drive
    task_slices: dict[str, list[str]] = defaultdict(list)
    for s, uc in SLICE_USE_CASE_MAP.items():
        if uc.get("task") and s in slice_breakdowns:
            task_slices[uc["task"]].append(s)

    def _rank(metric_key: str, lower: bool):
        scored = []
        for vid, v in vendors.items():
            cell = v["metrics"].get(metric_key, {})
            val = cell.get("value")
            if val is None:
                continue
            scored.append((val, vid))
        scored.sort(key=lambda t: t[0], reverse=not lower)
        return scored

    tasks: dict[str, dict] = {}
    for task, slices_for in task_slices.items():
        # all web_search tasks here share the snapshot; pick the task's accuracy metric
        acc = next(SLICE_USE_CASE_MAP[s] for s in slices_for)
        ranked = _rank(acc["accuracy"], acc.get("accuracy_lower", False))
        leader = ranked[0] if ranked else None
        runner = ranked[1] if len(ranked) > 1 else None
        tasks[task] = {
            "task": task,
            "primitive": "web_search",
            "status": status,
            "accuracy_metric": acc["accuracy"],
            "for_page": acc.get("for_page"),
            "engine_slices": sorted(slices_for),
            "leader": ({"vendor": leader[1], "display_name": DISPLAY_NAMES.get(leader[1], leader[1].title()),
                        "value": leader[0]} if leader else None),
            "runner_up": ({"vendor": runner[1], "display_name": DISPLAY_NAMES.get(runner[1], runner[1].title())}
                          if runner else None),
        }
    return {
        "status": status,
        "note": ("Drives the SITE web_search recommender tasks and /for pages from the engine "
                 "slice->use-case map. Leaders are illustrative until the snapshot status flips to "
                 "'verified' through the contract."),
        "tasks": tasks,
    }


def decide_status(vendors: dict, coverage_reconciled: bool) -> str:
    """Status-flip rule. Returns 'verified' ONLY when a real scored run clears
    VERIFY_GATE: at least one vendor with n >= min_vendor_n AND (if required)
    coverage reconciled (every ranking metric scored, not null). Otherwise
    'illustrative' — the honest default that keeps the prototype banner up."""
    if not vendors:
        return "illustrative"
    max_n = max(v["n"] for v in vendors.values())
    if max_n < VERIFY_GATE["min_vendor_n"]:
        return "illustrative"
    if VERIFY_GATE["require_coverage_reconciled"] and not coverage_reconciled:
        return "illustrative"
    return "verified"


def _coverage_reconciled(vendors: dict) -> bool:
    """A run's coverage is reconciled for publication only when every ranking
    (proportion / accuracy) metric is actually scored for the ranked vendors —
    i.e. no holes that would silently drop a vendor from an aggregate. With the
    current engine data cost/latency/retrievability are unscored, so this is
    False and the gate correctly holds the snapshot at 'illustrative'."""
    ranking_keys = [m["key"] for m in WEB_SEARCH_METRICS
                    if m["statistic"] == "proportion" or m["direction"] == "lower_better"]
    for v in vendors.values():
        for k in ranking_keys:
            if v["metrics"].get(k, {}).get("value") is None:
                return False
    return True


def build_contract(snapshot_id: str, generated_at: str = "2026-06-12",
                   force_status: str | None = None) -> dict:
    """Assemble the full SITE-shaped web_search snapshot contract from the engine
    artifacts. `force_status` (for tests) overrides the computed gate decision."""
    records = _public_scored()
    meta = _load_meta()

    hits1 = _vendor_hit_rows(records, 1)
    hits5 = _vendor_hit_rows(records, 5)
    fresh5 = _fresh_hits(records, meta, 5)
    vendor_ids = sorted(hits5, key=lambda v: -(sum(hits5[v]) / len(hits5[v]) if hits5[v] else 0))
    cohort_size = max((len(h) for h in hits5.values()), default=0)

    # provisional status decided after cells exist; metric cells first stamped
    # illustrative, then re-stamped once status is known (keeps row status == snapshot status)
    metric_hit_counts = {
        "hit_at_1": {v: (sum(h), len(h)) for v, h in hits1.items()},
        "hit_at_5": {v: (sum(h), len(h)) for v, h in hits5.items()},
        "fresh_lt_30d": fresh5,
    }

    def _vendor_block(vid: str, rank: int, status: str) -> dict:
        n = len(hits5.get(vid, []))
        metrics = {}
        for m in WEB_SEARCH_METRICS:
            counts = metric_hit_counts.get(m["key"])
            if counts is not None and vid in counts:
                h, nn = counts[vid]
                metrics[m["key"]] = _metric_cell(m, h, nn, status)
            else:
                # not scored by the engine yet -> null cell (—), never 0
                metrics[m["key"]] = _metric_cell(m, None, n, status)
        return {
            "vendor": vid,
            "display_name": DISPLAY_NAMES.get(vid, vid.title()),
            "rank": rank,
            "n": n,
            "status": status,
            "agent_ready": False,  # onboarding not tested in this engine run
            "overfit_gap_pp": None,
            "metrics": metrics,
        }

    # build once with placeholder status to evaluate the gate, then finalize
    draft = {vid: _vendor_block(vid, i + 1, "illustrative")
             for i, vid in enumerate(vendor_ids)}
    coverage = _coverage_reconciled(draft)
    status = force_status or decide_status(draft, coverage)
    vendors = {vid: _vendor_block(vid, i + 1, status)
               for i, vid in enumerate(vendor_ids)}

    slice_breakdowns = build_slice_breakdowns(records, meta, 5)
    recommend = build_recommend_block(vendors, slice_breakdowns, status)

    # primary-pair separability on the top two vendors (carried as provenance)
    primary_pair = None
    if len(vendor_ids) >= 2:
        a, b = vendor_ids[0], vendor_ids[1]
        rv = _row_vendor_hit(records, 5)
        rows = {rid for (rid, _) in rv}
        bb = cc = npaired = 0
        for rid in rows:
            ha, hb = rv.get((rid, a)), rv.get((rid, b))
            if ha is None or hb is None:
                continue
            npaired += 1
            if ha and not hb:
                bb += 1
            elif hb and not ha:
                cc += 1
        stat, p = mcnemar_pair(bb, cc) if (bb + cc) else (0.0, 1.0)
        board = [{"vendor": v, "wilson_low": wilson(sum(hits5[v]), len(hits5[v])).low,
                  "wilson_high": wilson(sum(hits5[v]), len(hits5[v])).high} for v in vendor_ids]
        primary_pair = {
            "pair": f"{a} vs {b}", "n_paired": npaired,
            "b_a_only": bb, "c_b_only": cc,
            "mcnemar_stat": round(stat, 4), "p_value": round(p, 6),
            "separable_at_0.05": p < 0.05,
        }
        bands = tied_bands([{"vendor": r["vendor"], "wilson_low": r["wilson_low"],
                             "wilson_high": r["wilson_high"]} for r in board], 5)
    else:
        bands = [[v] for v in vendor_ids]

    contract = {
        "snapshot_id": snapshot_id,
        "primitive": "web_search",
        "status": status,
        "disclaimer": VERIFIED_DISCLAIMER if status == "verified" else ILLUSTRATIVE_DISCLAIMER,
        "generated_at": generated_at,
        "license": LICENSE,
        "methodology": METHODOLOGY_URL,
        "cohort_size": cohort_size,
        "cohort_unit": "verified queries",
        "holdout_fraction": 0.30,
        "content_hash": None,  # filled after canonicalization below
        "dash_semantics": DASH_SEMANTICS,
        "metrics": [
            {k: m[k] for k in ("key", "description", "direction", "unit", "statistic")}
            | ({"dash_semantics": m["dash_semantics"]} if "dash_semantics" in m else {})
            for m in WEB_SEARCH_METRICS
        ],
        "agent_ready": [],
        "vendors": vendors,
        "exclusions": [],
        "slice_breakdowns": slice_breakdowns,
        "recommend": recommend,
        "provenance": {
            "source": "GoldenEvalWebSearch engine: data/results/results.jsonl (public split, descriptive form)",
            "holdout_excluded": True,
            "scored_metrics": [m["key"] for m in WEB_SEARCH_METRICS if m["engine_metric"]],
            "unscored_metrics": [m["key"] for m in WEB_SEARCH_METRICS if not m["engine_metric"]],
            "coverage_reconciled": coverage,
            "verify_gate": VERIFY_GATE,
            "primary_pair": primary_pair,
            "tied_bands": bands,
        },
    }
    contract["content_hash"] = content_hash(contract)
    return contract


def content_hash(contract: dict) -> str:
    """sha256 of the canonicalized payload (excluding the hash field itself)."""
    payload = {k: v for k, v in contract.items() if k != "content_hash"}
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def publish(primitive: str, snapshot_id: str, out_path: str,
            generated_at: str = "2026-06-12") -> Path:
    if primitive != "web_search":
        raise ValueError(f"publish currently supports primitive=web_search, got {primitive!r}")
    contract = build_contract(snapshot_id, generated_at=generated_at)
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(contract, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    n_scored = sum(1 for m in WEB_SEARCH_METRICS if m["engine_metric"])
    print(f"[publish] {primitive} -> {out}")
    print(f"[publish] snapshot_id={snapshot_id} status={contract['status']} "
          f"vendors={len(contract['vendors'])} cohort_size={contract['cohort_size']} "
          f"scored_metrics={n_scored}/{len(WEB_SEARCH_METRICS)}")
    print(f"[publish] content_hash={contract['content_hash']}")
    if contract["status"] == "illustrative":
        print("[publish] status is 'illustrative' (verify gate not met) — "
              "prototype banner stays up. This is correct with current engine data.")
    return out
