"""Adapter protocol for registry-delta sources."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Protocol

from ...shared.models import Candidate


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def since_default(days: int = 2) -> datetime:
    return utcnow() - timedelta(days=days)


class RegistryAdapter(Protocol):
    """Each source polls for items published since `since` and emits Candidates.

    Implementations MUST NOT place the golden URL inside the query text
    (no-answer-leakage rule). The query is a templated natural-language ask;
    the golden URL, truth token and authoritative timestamp come from the
    registry record itself.
    """

    name: str

    async def fetch(self, since: datetime, limit: int) -> list[Candidate]: ...
