"""Slice taxonomy + deterministic assignment.

A **slice** is a cross-cutting tag describing a query's intent/domain — orthogonal
to `stratum` (difficulty kind) and `source` (registry). Slices turn one leaderboard
into many: "Firecrawl wins government_registry extraction", "Exa wins semantic docs",
"Brave wins broad web freshness". A row may carry several slices.

Slices are part of the frozen row contract: assigned deterministically from the
row's source + metadata (no model, no fetch), so they are reproducible and
auditable. To add a slice, add a source that produces it (see SOURCE_SLICES) or a
content rule below — then re-run `gev reslice`.
"""
from __future__ import annotations

import re

# Canonical slice vocabulary (maps the Stage-2 product list).
SLICES = (
    "government_registry",   # gov/registry pages
    "company_lookup",        # startup/company lookup
    "technical_docs",        # technical documentation / specs
    "docs_lookup",           # general docs lookup
    "fresh_news",            # time-sensitive news/events
    "b2b_tools",             # obscure B2B tools / vendors
    "local_regional",        # local / regional sources
    "pricing_pages",         # pricing / plans pages
    "long_tail",             # rare, low-traffic queries
    "citation_needed",       # claims needing an authoritative citation
)

# Per-source default slices. The current registries are all authoritative
# institutional documents, but they map to distinct *intents*: SEC filings ARE a
# company lookup; NVD records ARE technical/security docs; FR documents are the
# canonical citation-needed government source.
SOURCE_SLICES: dict[str, tuple[str, ...]] = {
    "fed_register": ("government_registry", "citation_needed"),
    "sec_edgar": ("government_registry", "company_lookup", "citation_needed"),
    "nvd_cve": ("government_registry", "technical_docs", "citation_needed"),
    "github_releases": ("technical_docs", "docs_lookup"),
    "sentinel": (),  # sentinels measure index freshness, not an intent slice
}

# Lightweight content rules (additive, deterministic). Keyword hits on the query
# text add a slice. Kept conservative so assignment stays auditable.
_CONTENT_RULES: tuple[tuple[str, re.Pattern], ...] = (
    ("pricing_pages", re.compile(r"\b(pricing|plans?|per month|/mo|subscription cost)\b", re.I)),
    ("fresh_news", re.compile(r"\b(today|breaking|announced|this week|just released)\b", re.I)),
    ("b2b_tools", re.compile(r"\b(API|SDK|integration|webhook|SaaS platform)\b")),
    ("local_regional", re.compile(r"\b(near me|in [A-Z][a-z]+ (county|city)|state of)\b")),
)

# A title shorter than this many chars with a rare proper noun is a long-tail proxy.
_LONG_TAIL_MAXLEN = 60


def assign_slices(row: dict) -> list[str]:
    """Deterministic slice tags for a row. Union of source defaults + content rules."""
    tags: set[str] = set(SOURCE_SLICES.get(row.get("source", ""), ()))
    text = " ".join(filter(None, [
        row.get("query", ""),
        *(row.get("query_variants", {}) or {}).values(),
    ]))
    for slice_name, pattern in _CONTENT_RULES:
        if pattern.search(text):
            tags.add(slice_name)
    # long-tail proxy: a short, specific descriptive query
    if 0 < len(row.get("query", "")) <= _LONG_TAIL_MAXLEN:
        tags.add("long_tail")
    return sorted(tags)
