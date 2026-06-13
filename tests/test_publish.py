"""Publish bridge: contract shape + the illustrative/verified status-flip rule.

Both branches of the status gate are exercised with tiny synthetic results so the
verified-flip code path is covered even though current real data is illustrative.
"""
from __future__ import annotations

import json

import src.publish as P
from src.publish import (
    SLICE_USE_CASE_MAP,
    VERIFY_GATE,
    build_contract,
    content_hash,
    decide_status,
)


def _vendors(n: int, all_scored: bool) -> dict:
    """Synthetic vendor blocks. all_scored=True populates every ranking metric."""
    metrics = {"hit_at_1": {"value": 60.0}, "hit_at_5": {"value": 80.0},
               "fresh_lt_30d": {"value": 70.0}}
    if all_scored:
        metrics |= {"retrievability_h": {"value": 9.0}, "cost_per_correct": {"value": 0.005},
                    "p50_latency_ms": {"value": 400.0}}
    else:
        metrics |= {"retrievability_h": {"value": None}, "cost_per_correct": {"value": None},
                    "p50_latency_ms": {"value": None}}
    return {"exa": {"n": n, "metrics": metrics}}


def test_decide_status_illustrative_when_n_too_low():
    v = _vendors(n=VERIFY_GATE["min_vendor_n"] - 1, all_scored=True)
    assert decide_status(v, coverage_reconciled=True) == "illustrative"


def test_decide_status_illustrative_when_coverage_not_reconciled():
    v = _vendors(n=VERIFY_GATE["min_vendor_n"] + 10, all_scored=False)
    assert decide_status(v, coverage_reconciled=False) == "illustrative"


def test_decide_status_flips_verified_when_gate_met():
    v = _vendors(n=VERIFY_GATE["min_vendor_n"] + 10, all_scored=True)
    assert decide_status(v, coverage_reconciled=True) == "verified"


def test_decide_status_empty_is_illustrative():
    assert decide_status({}, coverage_reconciled=True) == "illustrative"


def test_content_hash_excludes_hash_field_and_is_stable():
    c = {"a": 1, "b": [2, 3], "content_hash": "ignored"}
    h1 = content_hash(c)
    c2 = dict(c, content_hash="something-else")
    assert h1 == content_hash(c2)            # hash field itself excluded
    assert h1 != content_hash({"a": 1, "b": [2, 4]})  # payload change moves it


def test_slice_map_targets_are_known_use_case_slugs():
    known = {"ai-agents", "rag-ingestion", "cost-sensitive", "fresh-content", None}
    for s, uc in SLICE_USE_CASE_MAP.items():
        assert uc["for_page"] in known
        assert uc.get("accuracy")


def test_slice_map_matches_site_mirror():
    """The SITE build_api.py keeps a local mirror of the engine slice->use-case
    map (ENGINE_SLICE_USE_CASE_MAP). Assert task/for_page agree slice-for-slice so
    the two surfaces never drift. Skips cleanly if the SITE repo isn't present."""
    import importlib.util
    from pathlib import Path

    site = Path("/Users/remokumar/ArlenKumar /bench/build/build_api.py")
    if not site.exists():
        import pytest
        pytest.skip("SITE repo not present")
    src = site.read_text()
    # extract the mirror dict literal without importing the SITE's `data` dep
    import ast
    tree = ast.parse(src)
    mirror = None
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
                getattr(t, "id", None) == "ENGINE_SLICE_USE_CASE_MAP" for t in node.targets):
            mirror = ast.literal_eval(node.value)
    assert mirror is not None, "ENGINE_SLICE_USE_CASE_MAP not found in SITE build_api.py"
    for slc, uc in SLICE_USE_CASE_MAP.items():
        assert slc in mirror, f"{slc} missing from SITE mirror"
        assert mirror[slc]["task"] == uc["task"]
        assert mirror[slc]["for_page"] == uc["for_page"]


# --- end-to-end build_contract over synthetic results (both branches) ---------

_META = {
    "r1": {"slices": ["company_lookup", "citation_needed"], "stratum": "fresh"},
    "r2": {"slices": ["company_lookup"], "stratum": "fresh"},
    "r3": {"slices": ["technical_docs"], "stratum": "fresh"},
}


def _scored_rows(n_per_vendor: int):
    rows = []
    for v in ("exa", "tavily"):
        for i in range(n_per_vendor):
            rid = f"row{i}"
            rows.append({"row_id": rid, "vendor": v, "split": "public",
                         "query_form": "descriptive", "hit@1": 1, "hit@5": 1})
            _META.setdefault(rid, {"slices": ["company_lookup"], "stratum": "fresh"})
    return rows


def _patch(monkeypatch, rows, meta):
    monkeypatch.setattr(P, "_public_scored", lambda: rows)
    monkeypatch.setattr(P, "_load_meta", lambda: meta)


def test_build_contract_illustrative_branch(monkeypatch):
    # small n -> gate not met -> illustrative; unscored metrics emit null (never 0)
    rows = _scored_rows(n_per_vendor=5)
    _patch(monkeypatch, rows, {r["row_id"]: _META[r["row_id"]] for r in rows})
    c = build_contract("web_search-test")
    assert c["status"] == "illustrative"
    assert c["disclaimer"].startswith("Prototype")
    exa = c["vendors"]["exa"]
    assert exa["status"] == "illustrative"
    assert exa["metrics"]["cost_per_correct"]["value"] is None  # null, not 0
    assert "dash_semantics" in exa["metrics"]["cost_per_correct"]
    assert exa["metrics"]["hit_at_5"]["ci_method"] == "wilson_score_95"
    # contract carries the SITE keys
    for k in ("snapshot_id", "metrics", "vendors", "dash_semantics", "content_hash",
              "cohort_size", "holdout_fraction", "license", "slice_breakdowns", "recommend"):
        assert k in c
    assert c["content_hash"] == content_hash(c)


def test_build_contract_verified_branch(monkeypatch):
    # large n AND every ranking metric scored -> coverage reconciled -> verified.
    rows = _scored_rows(n_per_vendor=VERIFY_GATE["min_vendor_n"] + 5)
    meta = {r["row_id"]: _META[r["row_id"]] for r in rows}
    _patch(monkeypatch, rows, meta)
    # force the gate's metric population: monkeypatch the metric catalogue so all
    # ranking metrics are 'scored' (the engine would supply these on a real run).
    full_metrics = [dict(m, engine_metric="x") for m in P.WEB_SEARCH_METRICS]
    monkeypatch.setattr(P, "WEB_SEARCH_METRICS", full_metrics)
    # also make the scoring populate the currently-unscored cells: patch _metric_cell
    orig = P._metric_cell

    def _filled(metric, hits, n, status):
        if hits is None:
            return {"value": 1.0, "unit": metric["unit"], "status": status,
                    "ci95": None}
        return orig(metric, hits, n, status)

    monkeypatch.setattr(P, "_metric_cell", _filled)
    c = build_contract("web_search-test")
    assert c["status"] == "verified"
    assert c["disclaimer"].startswith("Verified")
    assert c["vendors"]["exa"]["status"] == "verified"
    assert c["provenance"]["coverage_reconciled"] is True


def test_contract_is_json_serializable(monkeypatch):
    rows = _scored_rows(n_per_vendor=5)
    _patch(monkeypatch, rows, {r["row_id"]: _META[r["row_id"]] for r in rows})
    c = build_contract("web_search-test")
    json.dumps(c)  # must not raise
