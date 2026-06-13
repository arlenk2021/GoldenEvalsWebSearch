"""Vendor adapter protocol.

Each adapter turns a query into a ranked list of result URLs. Adapters raise
VendorUnavailable when their key is unset so the harness can skip them cleanly
(and record the skip) rather than charging a vendor a miss it never had a
chance at.
"""
from __future__ import annotations

from typing import Protocol


class VendorUnavailable(Exception):
    """Raised when a vendor cannot be queried (missing key, etc.)."""


class Vendor(Protocol):
    name: str

    async def search(self, query: str, k: int) -> list[str]:
        """Return up to k result URLs in rank order."""
        ...
