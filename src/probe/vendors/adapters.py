"""Concrete vendor adapters.

One small class per vendor, all behind the same `search(query, k) -> [url]`
interface. Endpoint shapes follow each vendor's documented response as of 2026;
adjust field paths here if a vendor revises its schema. Keys come from settings.
"""
from __future__ import annotations

import asyncio
import json
import os
import shutil

from ...shared.config import get_settings
from ...shared.http import get_with_retry, make_client
from .base import VendorUnavailable


def _need(value: str, name: str) -> str:
    if not value:
        raise VendorUnavailable(f"{name} key unset")
    return value


class Exa:
    name = "exa"

    async def search(self, query: str, k: int) -> list[str]:
        key = _need(get_settings().exa_api_key, self.name)
        async with make_client({"x-api-key": key}) as c:
            r = await c.post(
                "https://api.exa.ai/search",
                json={"query": query, "numResults": k, "type": "auto"},
            )
            r.raise_for_status()
            return [h["url"] for h in r.json().get("results", []) if h.get("url")][:k]


class Brave:
    name = "brave"

    async def search(self, query: str, k: int) -> list[str]:
        key = _need(get_settings().brave_search_api_key, self.name)
        async with make_client({"X-Subscription-Token": key, "Accept": "application/json"}) as c:
            r = await get_with_retry(
                c, "https://api.search.brave.com/res/v1/web/search",
                params={"q": query, "count": k},
            )
            r.raise_for_status()
            results = (r.json().get("web", {}) or {}).get("results", [])
            return [x["url"] for x in results if x.get("url")][:k]


class Tavily:
    name = "tavily"

    async def search(self, query: str, k: int) -> list[str]:
        key = _need(get_settings().tavily_api_key, self.name)
        async with make_client() as c:
            r = await c.post(
                "https://api.tavily.com/search",
                json={"api_key": key, "query": query, "max_results": k},
            )
            r.raise_for_status()
            return [x["url"] for x in r.json().get("results", []) if x.get("url")][:k]


class GoogleCSE:
    name = "google_cse"

    async def search(self, query: str, k: int) -> list[str]:
        s = get_settings()
        key = _need(s.google_cse_key, self.name)
        cx = _need(s.google_cse_engine_id, self.name)
        async with make_client() as c:
            r = await get_with_retry(
                c, "https://www.googleapis.com/customsearch/v1",
                params={"key": key, "cx": cx, "q": query, "num": min(k, 10)},
            )
            r.raise_for_status()
            return [x["link"] for x in r.json().get("items", []) if x.get("link")][:k]


class Bing:
    name = "bing"

    async def search(self, query: str, k: int) -> list[str]:
        key = _need(get_settings().bing_search_key, self.name)
        async with make_client({"Ocp-Apim-Subscription-Key": key}) as c:
            r = await get_with_retry(
                c, "https://api.bing.microsoft.com/v7.0/search",
                params={"q": query, "count": k},
            )
            r.raise_for_status()
            vals = (r.json().get("webPages", {}) or {}).get("value", [])
            return [x["url"] for x in vals if x.get("url")][:k]


class SerpAPI:
    name = "serpapi"

    async def search(self, query: str, k: int) -> list[str]:
        key = _need(get_settings().serpapi_key, self.name)
        async with make_client() as c:
            r = await get_with_retry(
                c, "https://serpapi.com/search",
                params={"engine": "google", "q": query, "num": k, "api_key": key},
            )
            r.raise_for_status()
            return [x["link"] for x in r.json().get("organic_results", []) if x.get("link")][:k]


class Perplexity:
    name = "perplexity"

    async def search(self, query: str, k: int) -> list[str]:
        key = _need(get_settings().perplexity_api_key, self.name)
        async with make_client({"Authorization": f"Bearer {key}"}) as c:
            r = await c.post(
                "https://api.perplexity.ai/chat/completions",
                json={
                    "model": "sonar",
                    "messages": [{"role": "user", "content": query}],
                    "return_citations": True,
                },
            )
            r.raise_for_status()
            data = r.json()
            cites = data.get("citations") or data.get("search_results") or []
            urls = [c if isinstance(c, str) else c.get("url") for c in cites]
            return [u for u in urls if u][:k]


class You:
    name = "you"

    async def search(self, query: str, k: int) -> list[str]:
        key = _need(get_settings().you_api_key, self.name)
        async with make_client({"X-API-Key": key}) as c:
            r = await get_with_retry(
                c, "https://api.ydc-index.io/search", params={"query": query}
            )
            r.raise_for_status()
            hits = r.json().get("hits", [])
            return [h["url"] for h in hits if h.get("url")][:k]


class Webscour:
    """Keyless local CLI adapter backed by `wsc` (https://crates.io/crates/webscour)."""

    name = "webscour"

    async def search(self, query: str, k: int) -> list[str]:
        binary = os.getenv("WSC_BIN", "wsc")
        if shutil.which(binary) is None:
            raise VendorUnavailable(f"{self.name} binary '{binary}' not found on PATH")
        proc = await asyncio.create_subprocess_exec(
            binary,
            "search",
            query,
            "--limit",
            str(k),
            "--json",
            "--no-cache",
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        out, err = await proc.communicate()
        if proc.returncode == 2 and b"no results" in err.lower():
            return []
        if proc.returncode != 0:
            msg = err.decode(errors="replace").strip()[:200]
            raise RuntimeError(f"wsc exited {proc.returncode}: {msg}")
        rows = json.loads(out or b"[]")
        if not isinstance(rows, list):
            return []
        return [r["url"] for r in rows if isinstance(r, dict) and r.get("url")][:k]


ALL = [Exa, Brave, Tavily, GoogleCSE, Bing, SerpAPI, Perplexity, You, Webscour]
REGISTRY = {v.name: v for v in ALL}
