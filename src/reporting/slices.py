"""Per-slice leaderboards + a slice->winner matrix.

Turns one ranking into many: for each slice (query intent), rank vendors and call
a winner only when the top Wilson interval clears the runner-up's — otherwise a
TIE band. This is what lets the benchmark say "Firecrawl wins government_registry,
Exa wins semantic docs, Brave wins broad freshness" instead of "Vendor A is #1".

Works for either primitive:
  extraction -> data/results/extraction.jsonl, metric = token survival
  search     -> data/results/results.jsonl,  metric = hit@5 (descriptive form)
"""
from __future__ import annotations

from collections import defaultdict
from pathlib import Path

from ..shared.storage import RESULTS, SPLITS, read_jsonl
from ..slices import SLICES
from .stats import wilson

SPLIT_FILE = SPLITS / "splits.jsonl"
MIN_SLICE_N = 8        # below this a slice cell prints n but is flagged thin


def _load_meta() -> dict[str, dict]:
    return {r["row_id"]: r for r in read_jsonl(SPLIT_FILE)}


def _load_outcomes(primitive: str) -> dict[tuple[str, str], int]:
    """{(row_id, vendor): hit} best-over-reps for the chosen primitive."""
    acc: dict[tuple[str, str], int] = {}
    if primitive == "search":
        path, key, form = RESULTS / "results.jsonl", "hit@5", "descriptive"
        for r in read_jsonl(path):
            if key not in r or r.get("query_form") != form:
                continue
            k = (r["row_id"], r["vendor"])
            acc[k] = max(acc.get(k, 0), r[key])
    else:
        path = RESULTS / "extraction.jsonl"
        for r in read_jsonl(path):
            if "hit" not in r:
                continue
            k = (r["row_id"], r["vendor"])
            acc[k] = max(acc.get(k, 0), r["hit"])
    return acc


def _winner_band(rates: list[tuple[str, float, float, float, int]]) -> list[str]:
    """rates sorted desc by point; tie band = vendors whose CI overlaps the top's."""
    if not rates:
        return []
    _, top_p, top_lo, top_hi, _ = rates[0]
    band = []
    for v, p, lo, hi, n in rates:
        if hi >= top_lo:        # overlaps the leader's interval
            band.append(v)
        else:
            break
    return band


def build(primitive: str = "extraction", out_path: str = "reports/slices.md") -> Path:
    meta = _load_meta()
    outcomes = _load_outcomes(primitive)
    vendors = sorted({v for (_, v) in outcomes})

    # rows per slice
    slice_rows: dict[str, set[str]] = defaultdict(set)
    for rid, m in meta.items():
        for s in m.get("slices", []):
            slice_rows[s].add(rid)

    L: list[str] = []
    L.append(f"# Per-slice leaderboards — {primitive}\n")
    L.append("_A winner is named only when its Wilson interval clears the runner-up's; "
             "otherwise a TIE band._\n")

    wins: list[tuple[str, int, list[str], str]] = []   # (slice, n, band, detail)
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
            rates.append((v, ci.point, ci.low, ci.high, len(covered)))
        if not rates:
            continue
        rates.sort(key=lambda x: -x[1])
        band = _winner_band(rates)
        n = max(r[4] for r in rates)
        detail = ", ".join(f"{v} {p*100:.0f}%" for v, p, *_ in rates)
        wins.append((s, n, band, detail))

        L.append(f"## {s}  (n≈{n}{'  ⚠️ thin' if n < MIN_SLICE_N else ''})\n")
        L.append("| Vendor | rate | 95% Wilson | n |")
        L.append("|---|---|---|---|")
        for v, p, lo, hi, nn in rates:
            star = " 🏆" if len(band) == 1 and v == band[0] else ""
            L.append(f"| {v}{star} | {p*100:.1f}% | [{lo*100:.1f}%, {hi*100:.1f}%] | {nn} |")
        verdict = (f"**Winner: {band[0]}**" if len(band) == 1
                   else f"**TIE: {', '.join(band)}**")
        L.append(f"\n{verdict}\n")

    # ---- wins matrix ----
    L.append("## Wins matrix\n")
    L.append("| Slice | n | Winner / tie band | Excluded (loses here) |")
    L.append("|---|---|---|---|")
    for s, n, band, detail in wins:
        verdict = f"🏆 {band[0]}" if len(band) == 1 else f"TIE: {', '.join(band)}"
        losers = [v for v in vendors if v not in band and any(
            (rid, v) in outcomes for rid in slice_rows[s])]
        L.append(f"| {s} | {n} | {verdict} | {', '.join(losers) or '—'} |")
    L.append("")

    single = [(s, band[0]) for s, _, band, _ in wins if len(band) == 1]
    if single:
        L.append("> Headline: " + "; ".join(f"**{v} wins {s}**" for s, v in single) + ".\n")
    else:
        L.append("> No slice yet has a *single* clear winner — every slice resolves to a tie "
                 "band. The signal so far is **divergence**: a vendor that ties on most slices "
                 "but is excluded on others. See the 'Excluded' column — e.g. a vendor blocked "
                 "on one source loses exactly the slices that source dominates, while staying "
                 "competitive elsewhere. Single-winner slices need more diverse vendors/sources "
                 "(and the search primitive).\n")

    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(L), encoding="utf-8")
    print(f"[slices] wrote {out}: {len(wins)} slices with data ({primitive})")
    return out
