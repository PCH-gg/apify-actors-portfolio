"""SEC-compliant async HTTP client (fair-access User-Agent & gentle retries)."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Protocol

SEC_FAIR_ACCESS_UA = "ApifySecIntelligence contact@apify-sec-intelligence.org"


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
    async def get(self, url: str, *, timeout: float = 20.0) -> HttpResponse: ...


class HttpxClient:
    def __init__(self, timeout_secs: float = 20.0) -> None:
        import httpx

        self._client = httpx.AsyncClient(
            timeout=httpx.Timeout(timeout_secs),
            follow_redirects=True,
            headers={
                "User-Agent": SEC_FAIR_ACCESS_UA,
                "Accept": "application/json, application/xml, text/xml;q=0.9, */*;q=0.8",
            },
        )

    async def __aenter__(self) -> HttpxClient:
        return self

    async def __aexit__(self, *args: object) -> None:
        await self._client.aclose()

    async def get(self, url: str, *, timeout: float = 20.0) -> HttpResponse:
        last_err = ""
        for attempt in range(2):
            try:
                resp = await self._client.get(url, timeout=timeout)
                if resp.status_code == 429 and attempt == 0:
                    await asyncio.sleep(1.0)
                    continue
                return HttpResponse(url=str(resp.url), status_code=resp.status_code, text=resp.text)
            except Exception as exc:
                last_err = f"{type(exc).__name__}: {exc}"
                if attempt == 0:
                    await asyncio.sleep(0.6)
        return HttpResponse(url=url, status_code=0, text="", error=last_err)
