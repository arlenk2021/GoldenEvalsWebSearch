"""Search scoring: rank, miss taxonomy, and cross-domain mirror auto-promotion."""
from src.probe import scoring
from src.probe.main import _classify_miss
from src.shared.urls import EquivalenceClass
from src.verify.fetcher import FetchResult


def test_first_correct_rank():
    eq = EquivalenceClass("https://nvd.nist.gov/vuln/detail/CVE-2026-1")
    urls = ["https://x.com/a", "https://nvd.nist.gov/vuln/detail/CVE-2026-1"]
    assert scoring.first_correct_rank(urls, eq) == 2
    assert scoring.first_correct_rank(["https://x.com/a"], eq) == -1


def test_classify_miss_ranked_below_k():
    eq = EquivalenceClass("https://g.gov/doc")
    urls = [f"https://x{i}.com" for i in range(5)] + ["https://g.gov/doc"]  # correct at rank 6
    assert _classify_miss(urls, eq, promoted=False) == "ranked_below_k"


def test_classify_miss_not_found():
    eq = EquivalenceClass("https://g.gov/doc")
    assert _classify_miss(["https://x.com/a", "https://y.com/b"], eq, promoted=False) == "not_found"


async def test_find_promotions_cross_domain(monkeypatch):
    # a search answer can legitimately live on a different registrable domain;
    # the token-on-page gate is what admits it.
    eq = EquivalenceClass("https://nvd.nist.gov/vuln/detail/CVE-2026-1")

    async def fake_fetch(url):
        text = "page about CVE-2026-1 here" if "cve.org" in url else "unrelated content"
        return FetchResult(url, 200, text, None, [url], False)

    monkeypatch.setattr(scoring, "fetch", fake_fetch)
    urls = ["https://cve.org/CVE-2026-1", "https://other.com/x"]
    proms = await scoring.find_promotions(urls, eq, "CVE-2026-1", depth=5)
    assert [p[0] for p in proms] == ["https://cve.org/CVE-2026-1"]
