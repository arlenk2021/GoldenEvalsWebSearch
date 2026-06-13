"""Sentinel instrument (Layer 1): discriminator truth table + cohort minting.

No network: a fake in-test vendor returns canned URL lists, and the liveness
gate / mirror-promotion fetch are not exercised here because _probe_row's
promotion only fetches when the top-k window misses AND the token query is not
relevant — we keep canonical out of top-k and avoid token-bearing decoys.
"""
from __future__ import annotations

import pytest

from src.probe import main as probe_main
from src.probe.main import _probe_row
from src.probe.scoring import SENTINEL_NOT_INDEXED, SENTINEL_RANKED_BELOW_K
from sentinel import publish


CANON = "https://sentinel.arlenkumar.com/notes/abc.html"
TOKEN = "SENT-DEADBEEF01234567"


class FakeVendor:
    """Returns canned results keyed by which query form is asked.

    `descriptive_urls` answers the descriptive probe; `token_urls` answers the
    second (token_in_query) indexing probe. We detect the token probe by the
    presence of the truth token in the query string.
    """

    def __init__(self, descriptive_urls, token_urls):
        self.name = "fake"
        self._descriptive = descriptive_urls
        self._token = token_urls
        self.calls: list[str] = []

    async def search(self, query: str, k: int) -> list[str]:
        self.calls.append(query)
        urls = self._token if TOKEN in query else self._descriptive
        return list(urls[:k])


def _sentinel_row(**over) -> dict:
    row = {
        "row_id": "rid-sentinel",
        "stratum": "sentinel",
        "split": "public",
        "source": "sentinel",
        "canonical_url": CANON,
        "equivalence_members": [CANON],
        "truth_token": TOKEN,
        "query_variants": {
            "descriptive": "benchmark sentinel page for index freshness",
            "token_in_query": f"benchmark sentinel page ({TOKEN})",
        },
    }
    row.update(over)
    return row


async def _run(row, vendor):
    # reps=1, descriptive form. No fetch should be needed (no promotion path).
    return await _probe_row(row, [vendor], reps=1, form="descriptive")


@pytest.fixture(autouse=True)
def _no_promotions(monkeypatch):
    """Stub mirror promotion: none of our decoy URLs hold the truth token, so
    promotion finds nothing. This also keeps the test off the network (the real
    find_promotions fetches each non-member URL)."""
    async def no_promos(returned_urls, eq, truth_token, depth):
        return []
    monkeypatch.setattr(probe_main, "find_promotions", no_promos)


async def test_descriptive_hit_verdict_null():
    # canonical at rank 1 -> hit, no miss, verdict null.
    v = FakeVendor(descriptive_urls=[CANON, "https://x.com/a"], token_urls=[])
    rec = (await _run(_sentinel_row(), v))[0]
    assert rec["hit@1"] == 1
    assert rec["miss_reason"] is None
    assert rec["sentinel_verdict"] is None
    assert len(v.calls) == 1  # no second probe on a hit


async def test_descriptive_miss_token_finds_ranked_below_k():
    # descriptive misses entirely; token probe surfaces the canonical -> indexed.
    v = FakeVendor(
        descriptive_urls=["https://x.com/a", "https://y.com/b"],
        token_urls=["https://z.com/c", CANON],
    )
    rec = (await _run(_sentinel_row(), v))[0]
    assert rec["hit@5"] == 0
    assert rec["miss_reason"] == "not_found"
    assert rec["sentinel_verdict"] == SENTINEL_RANKED_BELOW_K
    assert len(v.calls) == 2 and TOKEN in v.calls[1]


async def test_descriptive_miss_token_also_misses_not_indexed():
    # neither query surfaces the canonical -> the vendor hasn't indexed it.
    v = FakeVendor(
        descriptive_urls=["https://x.com/a"],
        token_urls=["https://z.com/c", "https://w.com/d"],
    )
    rec = (await _run(_sentinel_row(), v))[0]
    assert rec["hit@5"] == 0
    assert rec["miss_reason"] == "not_found"
    assert rec["sentinel_verdict"] == SENTINEL_NOT_INDEXED
    assert len(v.calls) == 2


async def test_non_sentinel_miss_verdict_null():
    row = _sentinel_row(stratum="fresh", source="nvd_cve")
    v = FakeVendor(
        descriptive_urls=["https://x.com/a"],
        token_urls=["https://z.com/c"],  # would say ranked_below_k IF consulted
    )
    rec = (await _run(row, v))[0]
    assert rec["miss_reason"] == "not_found"
    assert rec["sentinel_verdict"] is None
    assert len(v.calls) == 1  # never issues the token probe for non-sentinel


def test_mint_cohort_distinct(tmp_path, monkeypatch):
    # redirect candidate ledger + pages dir into a temp area; no network.
    monkeypatch.setattr(publish, "PAGES", tmp_path / "pages")
    written: list[dict] = []

    def fake_write(path, rows, append=False):
        written.extend(rows)

    monkeypatch.setattr(publish, "write_jsonl", fake_write)

    cohort = publish.mint_cohort("2026-06-12T00:00:00Z", n=4,
                                 base_url="https://sentinel.example.com")
    assert len(cohort) == 4
    tokens = {c.truth_token for c in cohort}
    urls = {c.golden_url for c in cohort}
    assert len(tokens) == 4 and len(urls) == 4
    assert all(c.stratum == "sentinel" for c in cohort)
    assert all(c.truth_token.startswith("SENT-") for c in cohort)
    assert len(written) == 4  # one candidate row appended per page
    # pages actually written to disk
    assert list((tmp_path / "pages").rglob("*.html"))
