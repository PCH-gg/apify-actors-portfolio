"""Lightweight async HTTP client for official twice-daily EMA JSON feeds."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Protocol

DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (compatible; EMAPharmaIntelligence/1.0; +https://apify.com)"
)
MAX_BYTES = 32 * 1024 * 1024  # 32 MB cap (full EMA medicines JSON is ~10-15 MB)


@dataclass(slots=True)
class HttpResponse:
    url: str
    status_code: int | None
    text: str = ""
    error: str | None = None

    @property
    def ok(self) -> bool:
        return self.status_code is not None and 200 <= self.status_code < 400


class HttpClientProtocol(Protocol):
    async def get(self, url: str, *, timeout: float = 30.0) -> HttpResponse: ...


class HttpxClient:
    def __init__(self, timeout_secs: float = 30.0) -> None:
        import httpx

        self._timeout = timeout_secs
        self._client = httpx.AsyncClient(
            http2=True,
            follow_redirects=True,
            timeout=httpx.Timeout(timeout_secs, connect=10.0),
            headers={"User-Agent": DEFAULT_USER_AGENT, "Accept": "application/json"},
            limits=httpx.Limits(max_connections=20, max_keepalive_connections=10),
        )

    async def __aenter__(self) -> HttpxClient:
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        await self.close()

    async def close(self) -> None:
        await self._client.aclose()

    async def get(self, url: str, *, timeout: float = 30.0) -> HttpResponse:
        last_err: str | None = None
        for attempt in range(2):
            try:
                async with self._client.stream("GET", url, timeout=timeout or self._timeout) as resp:
                    chunks: list[bytes] = []
                    total = 0
                    async for chunk in resp.aiter_bytes():
                        if not chunk:
                            continue
                        rem = MAX_BYTES - total
                        if rem <= 0:
                            break
                        chunks.append(chunk[:rem])
                        total += min(len(chunk), rem)
                    text = b"".join(chunks).decode(resp.encoding or "utf-8", errors="replace")
                    if resp.status_code >= 500 and attempt == 0:
                        await asyncio.sleep(0.8)
                        continue
                    return HttpResponse(url=str(resp.url), status_code=resp.status_code, text=text)
            except Exception as exc:
                last_err = f"{type(exc).__name__}: {str(exc)[:180]}"
                if attempt == 0:
                    await asyncio.sleep(0.6)
        return HttpResponse(url=url, status_code=None, error=last_err or "HTTP error")
