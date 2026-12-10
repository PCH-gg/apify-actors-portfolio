"""Lightweight async HTTP client protocol & httpx implementation."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


@dataclass(slots=True)
class HttpResponse:
    url: str
    status_code: int
    text: str
    error: str | None = None

    @property
    def ok(self) -> bool:
        return 200 <= self.status_code < 300 and self.error is None


class HttpClientProtocol(Protocol):
    async def get(self, url: str, *, timeout: float = 25.0) -> HttpResponse: ...


class HttpxClient:
    def __init__(self, timeout_secs: float = 25.0) -> None:
        import httpx

        self._client = httpx.AsyncClient(
            timeout=httpx.Timeout(timeout_secs),
            follow_redirects=True,
            headers={
                "User-Agent": "Mozilla/5.0 (compatible; ApifyLLMPricingMCP/1.0)",
                "Accept": "application/json, */*;q=0.8",
            },
        )

    async def __aenter__(self) -> HttpxClient:
        return self

    async def __aexit__(self, *args: object) -> None:
        await self._client.aclose()

    async def get(self, url: str, *, timeout: float = 25.0) -> HttpResponse:
        try:
            resp = await self._client.get(url, timeout=timeout)
            return HttpResponse(url=str(resp.url), status_code=resp.status_code, text=resp.text)
        except Exception as exc:
            return HttpResponse(url=url, status_code=0, text="", error=f"{type(exc).__name__}: {exc}")
