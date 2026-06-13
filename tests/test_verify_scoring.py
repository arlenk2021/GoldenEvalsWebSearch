"""Truth-token main-content extraction, no-leak rule, and hit@k scoring."""
from src.probe.scoring import hit_at_k
from src.verify.fetcher import extract_main_text
from src.verify.main import query_leaks_url


def test_token_not_counted_in_footer():
    html = """<html><body>
      <main><p>Filing body text here</p></main>
      <footer>Accession 0000000000-26-000001</footer>
    </body></html>"""
    text = extract_main_text(html)
    assert "Filing body text" in text
    assert "0000000000-26-000001" not in text  # footer stripped


def test_token_in_main_counts():
    html = "<html><body><main><p>CVE-2026-1234 details</p></main></body></html>"
    assert "CVE-2026-1234" in extract_main_text(html)


def test_query_leak_detection():
    assert query_leaks_url("see https://sec.gov/a/b for this", "https://sec.gov/a/b")
    assert not query_leaks_url("Official SEC filing for Acme 10-K", "https://sec.gov/a/b")


def test_hit_at_k_set_membership():
    members = ["https://nvd.nist.gov/vuln/detail/CVE-2026-1"]
    returned = ["https://other.com/x", "https://www.nvd.nist.gov/vuln/detail/CVE-2026-1/"]
    h = hit_at_k(returned, members, (1, 5, 10))
    assert h[1] == 0 and h[5] == 1 and h[10] == 1
