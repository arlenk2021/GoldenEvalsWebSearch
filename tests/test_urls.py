"""URL normalization + equivalence-class membership rules."""
from src.shared.urls import EquivalenceClass, normalize, registrable_domain, same_registrable_domain


def test_normalize_strips_www_fragment_and_tracking():
    a = normalize("https://www.SEC.gov/path/?utm_source=x&a=1#frag")
    b = normalize("https://sec.gov/path?a=1")
    assert a == b


def test_normalize_trailing_slash_non_root():
    assert normalize("https://x.com/a/") == normalize("https://x.com/a")


def test_registrable_domain():
    assert registrable_domain("https://efts.sec.gov/LATEST") == "sec.gov"
    assert same_registrable_domain("https://www.sec.gov/a", "https://data.sec.gov/b")
    assert not same_registrable_domain("https://sec.gov/a", "https://evil.com/a")


def test_amp_normalization():
    # amp.host, /amp/ path segment, trailing /amp, and ?amp= all map to canonical
    assert normalize("https://amp.example.com/a/amp/") == normalize("https://example.com/a")
    assert normalize("https://example.com/a/amp") == normalize("https://example.com/a")
    assert normalize("https://example.com/a?amp=1") == normalize("https://example.com/a")


def test_equivalence_membership():
    eq = EquivalenceClass("https://nvd.nist.gov/vuln/detail/CVE-2026-1")
    eq.add("https://nvd.nist.gov/vuln/detail/CVE-2026-1/")
    assert eq.contains("https://www.nvd.nist.gov/vuln/detail/CVE-2026-1?utm_source=z")
    assert not eq.contains("https://example.com/CVE-2026-1")
