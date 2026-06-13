"""Slice assignment: deterministic, source-driven, with content rules."""
from src.slices import SLICES, assign_slices


def test_source_defaults():
    assert "company_lookup" in assign_slices({"source": "sec_edgar", "query": "x"})
    assert "technical_docs" in assign_slices({"source": "nvd_cve", "query": "x"})
    assert "government_registry" in assign_slices({"source": "fed_register", "query": "x"})


def test_content_rule_pricing():
    tags = assign_slices({"source": "github_releases",
                          "query": "Acme pricing plans $20/mo subscription cost"})
    assert "pricing_pages" in tags


def test_long_tail_proxy_for_short_query():
    assert "long_tail" in assign_slices({"source": "x", "query": "short obscure query"})
    long_q = "a" * 80
    assert "long_tail" not in assign_slices({"source": "x", "query": long_q})


def test_deterministic_and_in_vocab():
    row = {"source": "sec_edgar", "query": "Official SEC EDGAR filing index for 10-K: Acme"}
    a = assign_slices(row)
    assert a == assign_slices(row)            # deterministic
    assert all(s in SLICES for s in a)        # only known slices
