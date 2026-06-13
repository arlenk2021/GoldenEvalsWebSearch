"""Web-extraction vendor adapters.

Each adapter takes a URL and returns the extracted page text (markdown or plain).
The web_extraction benchmark then asks: does the row's truth token survive the
vendor's extraction? That is the natural extension of the golden-row truth-token
contract to the extraction primitive.

Adapters raise VendorUnavailable when their key is unset so the harness skips
them cleanly rather than scoring a miss they never had a chance at.
"""
from __future__ import annotations

from ...shared.config import get_settings
from ...shared.http import make_client
from ..vendors.base import VendorUnavailable

# Extraction (esp. Apify's crawler) can be slow; give these calls more room.
EXTRACT_TIMEOUT = 120.0


def _need(value: str, name: str) -> str:
    if not value:
        raise VendorUnavailable(f"{name} key unset")
    return value


class Firecrawl:
    name = "firecrawl"

    async def extract(self, url: str) -> str:
        key = _need(get_settings().firecrawl_api_key, self.name)
        async with make_client({"Authorization": f"Bearer {key}"}) as c:
            r = await c.post(
                "https://api.firecrawl.dev/v1/scrape",
                json={"url": url, "formats": ["markdown"], "onlyMainContent": True},
                timeout=EXTRACT_TIMEOUT,
            )
            r.raise_for_status()
            data = r.json().get("data", {}) or {}
            return data.get("markdown") or data.get("content") or ""


class Jina:
    name = "jina"

    async def extract(self, url: str) -> str:
        key = _need(get_settings().jina_api_key, self.name)
        # Jina Reader proxies the URL and returns cleaned markdown in the body.
        async with make_client({"Authorization": f"Bearer {key}"}) as c:
            r = await c.get(f"https://r.jina.ai/{url}", timeout=EXTRACT_TIMEOUT)
            r.raise_for_status()
            return r.text


class _ExaContents:
    """Exa /contents. `livecrawl` decides cached-index vs forced live fetch.

    Running both modes disentangles "Exa's index lags fresh docs" (cached fails,
    live succeeds) from "Exa is broken / param confound" (both fail).
    """

    livecrawl = "always"

    async def extract(self, url: str) -> str:
        key = _need(get_settings().exa_api_key, self.name)
        async with make_client({"x-api-key": key}) as c:
            r = await c.post(
                "https://api.exa.ai/contents",
                json={"urls": [url], "text": True, "livecrawl": self.livecrawl},
                timeout=EXTRACT_TIMEOUT,
            )
            r.raise_for_status()
            results = r.json().get("results", [])
            return (results[0].get("text") or "") if results else ""


class ExaLive(_ExaContents):
    name = "exa_live"
    livecrawl = "always"        # force a live fetch


class ExaCached(_ExaContents):
    name = "exa_cached"
    livecrawl = "never"         # pure index, no live fetch


class TavilyExtract:
    name = "tavily"

    async def extract(self, url: str) -> str:
        key = _need(get_settings().tavily_api_key, self.name)
        async with make_client() as c:
            r = await c.post(
                "https://api.tavily.com/extract",
                json={"api_key": key, "urls": [url]},
                timeout=EXTRACT_TIMEOUT,
            )
            r.raise_for_status()
            results = r.json().get("results", [])
            return (results[0].get("raw_content") or "") if results else ""


class Apify:
    name = "apify"

    async def extract(self, url: str) -> str:
        s = get_settings()
        key = _need(s.apify_api_key, self.name)
        actor_path = s.apify_actor.replace("/", "~")
        endpoint = (
            f"https://api.apify.com/v2/acts/{actor_path}/run-sync-get-dataset-items"
            f"?token={key}"
        )
        async with make_client() as c:
            r = await c.post(
                endpoint,
                json={"startUrls": [{"url": url}], "maxCrawlPages": 1, "maxCrawlDepth": 0},
                timeout=EXTRACT_TIMEOUT,
            )
            r.raise_for_status()
            items = r.json()
            if not items:
                return ""
            item = items[0]
            return item.get("text") or item.get("markdown") or ""


class BrightData:
    name = "brightdata"

    async def extract(self, url: str) -> str:
        key = _need(get_settings().brightdata_api_key, self.name)
        # Web Unlocker request API. Zone name is account-specific; default "web_unlocker".
        async with make_client({"Authorization": f"Bearer {key}"}) as c:
            r = await c.post(
                "https://api.brightdata.com/request",
                json={"zone": "web_unlocker", "url": url, "format": "raw"},
                timeout=EXTRACT_TIMEOUT,
            )
            r.raise_for_status()
            return r.text


# BrightData excluded: Web Unlocker zone is account-specific and the endpoint
# 400s without it. The adapter class is kept above for future use but is not
# registered, so `--vendor all` will not attempt it.
ALL = [Firecrawl, Jina, ExaLive, ExaCached, TavilyExtract, Apify]
REGISTRY = {v.name: v for v in ALL}
