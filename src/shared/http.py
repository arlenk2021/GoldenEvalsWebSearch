"""Robust async HTTP client factory + a polite rate limiter.

Centralises redirect handling, retries, timeouts and the per-host courtesy
limits the registries require (SEC: 10 req/s; NVD: 5 or 50 req/30s).
"""
from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass, field

import httpx

from .config import get_settings

# Let httpx negotiate Accept-Encoding from the codecs actually installed
# (gzip/deflate always; br/zstd only if their libs are present). Forcing "br"
# here without a brotli decoder yields undecodable bytes -> UnicodeDecodeError.
DEFAULT_HEADERS: dict[str, str] = {}

# Browser-like UA for verification/liveness fetches. Many authoritative sites
# (e.g. federalregister.gov) serve an anti-bot challenge to non-browser agents,
# which would otherwise read as a false "truth token missing" exclusion. Registry
# *API* calls override this with their own required UA (e.g. SEC's name+email).
BROWSER_UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)


@dataclass
class RateLimiter:
    """Simple token-bucket: `rate` requests per `per` seconds."""

    rate: float
    per: float = 1.0
    _allowance: float = field(default=0.0, init=False)
    _last: float = field(default_factory=time.monotonic, init=False)
    _lock: asyncio.Lock = field(default_factory=asyncio.Lock, init=False)

    def __post_init__(self) -> None:
        self._allowance = self.rate

    async def acquire(self) -> None:
        async with self._lock:
            now = time.monotonic()
            self._allowance += (now - self._last) * (self.rate / self.per)
            self._last = now
            if self._allowance > self.rate:
                self._allowance = self.rate
            if self._allowance < 1.0:
                wait = (1.0 - self._allowance) * (self.per / self.rate)
                await asyncio.sleep(wait)
                self._allowance = 0.0
            else:
                self._allowance -= 1.0


def make_client(headers: dict[str, str] | None = None) -> httpx.AsyncClient:
    s = get_settings()
    merged = {**DEFAULT_HEADERS, **(headers or {})}
    return httpx.AsyncClient(
        timeout=s.http_timeout_seconds,
        follow_redirects=True,
        http2=True,
        headers=merged,
        limits=httpx.Limits(max_keepalive_connections=10, max_connections=20),
    )


async def get_with_retry(
    client: httpx.AsyncClient,
    url: str,
    *,
    limiter: RateLimiter | None = None,
    retries: int = 3,
    backoff: float = 1.5,
    **kwargs,
) -> httpx.Response:
    last_exc: Exception | None = None
    for attempt in range(retries):
        if limiter:
            await limiter.acquire()
        try:
            resp = await client.get(url, **kwargs)
            # Transient: rate-limit + server-side 5xx (federalregister.gov 500s
            # under rapid access). Back off and retry; non-transient codes return.
            if resp.status_code in (429, 500, 502, 503, 504):
                await asyncio.sleep(backoff ** (attempt + 1))
                continue
            return resp
        except (httpx.TransportError, httpx.TimeoutException) as exc:
            last_exc = exc
            await asyncio.sleep(backoff ** (attempt + 1))
    if last_exc:
        raise last_exc
    raise httpx.HTTPError(f"exhausted retries for {url}")
