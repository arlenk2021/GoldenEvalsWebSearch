"""Registry-delta pump orchestrator.

Polls one or all sources, de-dupes by row_id against rows already seen, and
appends candidate rows to data/candidates/candidates.jsonl. No verification
happens here — that is src/verify's job.
"""
from __future__ import annotations

import asyncio
from datetime import datetime

from ..shared.models import Candidate
from ..shared.storage import CANDIDATES, read_jsonl, write_jsonl
from .apis.base import since_default
from .apis.fed_register import FederalRegisterAdapter
from .apis.github_releases import GithubReleasesAdapter
from .apis.nvd_cve import NvdAdapter
from .apis.sec_edgar import SecEdgarAdapter

ADAPTERS = {
    "fed_register": FederalRegisterAdapter,
    "nvd_cve": NvdAdapter,
    "github_releases": GithubReleasesAdapter,
    "sec_edgar": SecEdgarAdapter,
}

CANDIDATES_FILE = CANDIDATES / "candidates.jsonl"


def _existing_ids() -> set[str]:
    return {r["row_id"] for r in read_jsonl(CANDIDATES_FILE)}


async def run(source: str = "all", since: datetime | None = None, limit: int = 100,
              days: int = 2) -> int:
    since = since or since_default(days)
    names = list(ADAPTERS) if source == "all" else [source]
    seen = _existing_ids()
    fresh: list[Candidate] = []
    for name in names:
        adapter = ADAPTERS[name]()
        try:
            cands = await adapter.fetch(since, limit)
        except Exception as exc:  # one source failing must not sink the batch
            print(f"[pump] {name} failed: {exc!r}")
            continue
        for c in cands:
            if c.row_id not in seen:
                seen.add(c.row_id)
                fresh.append(c)
        print(f"[pump] {name}: {len(cands)} fetched")
    if fresh:
        write_jsonl(CANDIDATES_FILE, (c.to_dict() for c in fresh), append=True)
    print(f"[pump] {len(fresh)} new candidates appended")
    return len(fresh)


def run_sync(source: str = "all", limit: int = 100, days: int = 2) -> int:
    return asyncio.run(run(source=source, limit=limit, days=days))
