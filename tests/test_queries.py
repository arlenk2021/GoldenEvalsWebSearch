"""Query-form construction: the descriptive form must not leak the identifier."""
from src.probe.queries import build_variants, strip_token


def test_strip_token_removes_identifier():
    assert "CVE-2026-1" not in strip_token("About CVE-2026-1 in foo", "CVE-2026-1")


def test_strip_token_loose_punctuation():
    # token with internal '-' should also be removed when spelled with spaces
    assert "2026" not in strip_token("CVE 2026 1 details", "CVE-2026-1")


def test_build_variants_descriptive_has_no_token():
    v = build_variants(
        descriptive="NVD record: heap overflow CVE-2026-1 in libfoo",
        token="CVE-2026-1", token_phrase="CVE-2026-1",
    )
    assert "CVE-2026-1" not in v["descriptive"]      # honest discriminator
    assert "CVE-2026-1" in v["token_in_query"]        # easy navigational form
    assert v["descriptive"] != v["token_in_query"]
