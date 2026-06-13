"""Publish a sentinel page (truth by construction).

A sentinel is a page the bench itself publishes, so its content, golden URL and
publish time are known with certainty before the world has ever seen it. We mint
a fresh page with a random truth token, write it under sentinel/pages/, and emit
a matching candidate row. The git commit time of the page file is the
authoritative publish timestamp (recorded by the publishing CI job).

Path scheme is varied per page (must-fix #6) so vendors cannot fingerprint a
single obvious URL pattern as "bench-owned".
"""
from __future__ import annotations

import secrets
import sys
from pathlib import Path

from src.shared.config import get_settings
from src.shared.models import Candidate
from src.shared.storage import CANDIDATES, write_jsonl

PAGES = Path("sentinel/pages")
COHORT_SIZE = 5      # pages minted per nightly run (the cohort)
TEMPLATE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<title>{title}</title>
<link rel="canonical" href="{url}"></head>
<body><main>
<h1>{title}</h1>
<p>This is a benchmark sentinel page. Verification token:</p>
<p id="truth-token">{token}</p>
<p>Published for index-freshness measurement by arlen/bench.</p>
</main></body></html>
"""

# A few unrelated path shapes so the URL scheme is not a giveaway.
_SHAPES = ("notes/{slug}", "ref/{slug}", "docs/a/{slug}", "k/{slug}/index")


def mint(published_at: str, base_url: str | None = None) -> Candidate:
    s = get_settings()
    base = (base_url or s.sentinel_base_url).rstrip("/")
    token = "SENT-" + secrets.token_hex(8).upper()
    slug = secrets.token_hex(6)
    shape = _SHAPES[secrets.randbelow(len(_SHAPES))].format(slug=slug)
    rel = f"{shape}.html"
    url = f"{base}/{rel}"
    title = f"Sentinel {token}"

    PAGES.mkdir(parents=True, exist_ok=True)
    path = PAGES / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(TEMPLATE.format(title=title, url=url, token=token), encoding="utf-8")

    cand = Candidate(
        query=f"Benchmark sentinel page with verification token {token}",
        golden_url=url,
        truth_token=token,
        authoritative_timestamp=published_at,
        stratum="sentinel",
        source="sentinel",
    )
    write_jsonl(CANDIDATES / "candidates.jsonl", [cand.to_dict()], append=True)
    return cand


def mint_cohort(published_at: str, n: int = COHORT_SIZE,
                base_url: str | None = None) -> list[Candidate]:
    """Mint a COHORT of `n` distinct sentinel pages in one run.

    Each page gets its own random token, slug and path shape (via mint()), so the
    cohort is a set of independent, unfingerprintable sentinels published at the
    same authoritative timestamp.

    Why a cohort and not staggered horizons: the index-lag CURVE emerges naturally
    because the nightly cron ACCUMULATES cohorts over time. On any given probe run,
    the live sentinel pool contains pages of many real ages
    (age = probe_time − authoritative_timestamp), spanning hours-old to weeks-old.
    So we need neither baked-in horizons nor any schema change — just keep minting
    a fresh cohort every night and let calendar time spread the ages for us.
    """
    return [mint(published_at, base_url=base_url) for _ in range(max(0, n))]


if __name__ == "__main__":
    # publish.py <ISO8601 publish timestamp from CI> [n]
    ts = sys.argv[1] if len(sys.argv) > 1 else ""
    n = int(sys.argv[2]) if len(sys.argv) > 2 else COHORT_SIZE
    cohort = mint_cohort(ts, n)
    for c in cohort:
        print(f"[sentinel] minted {c.golden_url} token={c.truth_token}")
