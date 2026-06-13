"""Fetch a golden URL and extract main-content text for truth-token checking.

The truth token must appear in MAIN CONTENT, not site-wide boilerplate
(plan must-fix #4): we strip nav/header/footer/script/style before matching,
so a date or id living only in a footer does not count as a verified hit.
"""
from __future__ import annotations

from dataclasses import dataclass

import httpx
from selectolax.parser import HTMLParser

from ..shared.config import get_settings
from ..shared.http import BROWSER_UA, get_with_retry, make_client
from ..shared.urls import registrable_domain

_BOILERPLATE = ("script", "style", "nav", "header", "footer", "aside", "noscript")


@dataclass
class FetchResult:
    final_url: str
    status: int
    main_text: str
    canonical_link: str | None
    redirect_chain: list[str]
    soft_404: bool


def extract_main_text(html: str) -> str:
    tree = HTMLParser(html)
    for tag in _BOILERPLATE:
        for node in tree.css(tag):
            node.decompose()
    body = tree.body or tree.root
    return body.text(separator=" ", strip=True) if body else ""


def _canonical_link(html: str) -> str | None:
    tree = HTMLParser(html)
    node = tree.css_first('link[rel="canonical"]')
    if node:
        return node.attributes.get("href")
    return None


def _looks_soft_404(text: str, status: int) -> bool:
    if status == 200 and len(text) < 200:
        lowered = text.lower()
        return any(s in lowered for s in ("not found", "page doesn't exist", "404"))
    return False


def _user_agent_for(url: str) -> str:
    # SEC mandates its descriptive "name email" UA and 403s a browser UA; other
    # registries (e.g. federalregister.gov) 403 a non-browser UA. Pick per host.
    if registrable_domain(url) == "sec.gov":
        return get_settings().sec_edgar_user_agent
    return BROWSER_UA


async def fetch(url: str) -> FetchResult:
    async with make_client({"User-Agent": _user_agent_for(url)}) as client:
        try:
            resp = await get_with_retry(client, url)
        except httpx.HTTPError:
            return FetchResult(url, 0, "", None, [url], soft_404=False)
        chain = [str(r.url) for r in resp.history] + [str(resp.url)]
        html = resp.text if "html" in resp.headers.get("content-type", "") else ""
        text = extract_main_text(html) if html else resp.text
        return FetchResult(
            final_url=str(resp.url),
            status=resp.status_code,
            main_text=text,
            canonical_link=_canonical_link(html) if html else None,
            redirect_chain=chain,
            soft_404=_looks_soft_404(text, resp.status_code),
        )
