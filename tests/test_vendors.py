"""Unit tests for vendor adapters (offline)."""
from __future__ import annotations

import asyncio
import json

import pytest

from src.probe.vendors.adapters import REGISTRY, Webscour
from src.probe.vendors.base import VendorUnavailable


class _FakeProc:
    def __init__(self, returncode: int, stdout: bytes = b"", stderr: bytes = b"") -> None:
        self.returncode = returncode
        self._stdout = stdout
        self._stderr = stderr

    async def communicate(self) -> tuple[bytes, bytes]:
        return self._stdout, self._stderr


def test_webscour_registered() -> None:
    assert "webscour" in REGISTRY
    assert REGISTRY["webscour"] is Webscour


async def test_webscour_missing_binary_raises_unavailable(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("shutil.which", lambda _name: None)
    with pytest.raises(VendorUnavailable):
        await Webscour().search("rust async", 5)


async def test_webscour_returns_ranked_urls(monkeypatch: pytest.MonkeyPatch) -> None:
    payload = json.dumps(
        [
            {"title": "One", "url": "https://example.org/a", "snippet": "a"},
            {"title": "Skip", "url": "", "snippet": "no url"},
            {"title": "Two", "url": "https://example.org/b", "snippet": "b"},
            {"title": "Three", "url": "https://example.org/c", "snippet": "c"},
        ]
    ).encode()
    captured: list[tuple[str, ...]] = []

    async def fake_exec(*args: str, **_kwargs: object) -> _FakeProc:
        captured.append(args)
        return _FakeProc(0, stdout=payload)

    monkeypatch.setattr("shutil.which", lambda _name: "/usr/bin/wsc")
    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec)

    urls = await Webscour().search("rust async", 2)
    assert urls == ["https://example.org/a", "https://example.org/b"]
    assert captured and "--json" in captured[0] and "--no-cache" in captured[0]


async def test_webscour_exit_two_no_results_returns_empty(monkeypatch: pytest.MonkeyPatch) -> None:
    async def fake_exec(*_args: str, **_kwargs: object) -> _FakeProc:
        return _FakeProc(2, stdout=b"", stderr=b"no results\n")

    monkeypatch.setattr("shutil.which", lambda _name: "/usr/bin/wsc")
    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec)

    assert await Webscour().search("obscure query", 5) == []
