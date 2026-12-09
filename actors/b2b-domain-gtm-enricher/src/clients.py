"""Async HTTP and DNS client abstractions with strict memory/time caps."""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass, field
from typing import Protocol

DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (compatible; B2BDomainGTMEnricher/1.0; +https://apify.com)"
)
MAX_BODY_BYTES = 512 * 1024  # 512 KB cap to protect 256 MB container memory


@dataclass(slots=True)
class HttpResponse:
    url: str
    final_url: str
    status_code: int | None
    headers: dict[str, str] = field(default_factory=dict)
    text: str = ""
    elapsed_ms: int = 0
    error: str | None = None

    @property
    def ok(self) -> bool:
        return self.status_code is not None and 200 <= self.status_code < 400


@dataclass(slots=True)
class DnsRecords:
    mx: list[str] = field(default_factory=list)
    txt: list[str] = field(default_factory=list)
    dmarc_txt: list[str] = field(default_factory=list)
    error: str | None = None


class HttpClientProtocol(Protocol):
    async def get(
        self,
        url: str,
        *,
        max_bytes: int = MAX_BODY_BYTES,
        timeout: float | None = None,
        follow_redirects: bool = True,
    ) -> HttpResponse: ...


class DnsClientProtocol(Protocol):
    async def lookup(self, domain: str) -> DnsRecords: ...


class HttpxClient:
    """Memory-safe async HTTP/2 client backed by httpx."""

    def __init__(self, timeout_secs: float = 10.0) -> None:
        import httpx

        self._timeout = timeout_secs
        self._client = httpx.AsyncClient(
            http2=True,
            follow_redirects=True,
            max_redirects=5,
            timeout=httpx.Timeout(timeout_secs, connect=min(timeout_secs, 6.0)),
            headers={
                "User-Agent": DEFAULT_USER_AGENT,
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,application/json;q=0.8,*/*;q=0.5",
                "Accept-Language": "en-US,en;q=0.9",
            },
            limits=httpx.Limits(max_connections=100, max_keepalive_connections=30),
        )

    async def __aenter__(self) -> HttpxClient:
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        await self.close()

    async def close(self) -> None:
        await self._client.aclose()

    async def get(
        self,
        url: str,
        *,
        max_bytes: int = MAX_BODY_BYTES,
        timeout: float | None = None,
        follow_redirects: bool = True,
    ) -> HttpResponse:
        start = time.monotonic()
        try:
            async with self._client.stream(
                "GET",
                url,
                timeout=timeout or self._timeout,
                follow_redirects=follow_redirects,
            ) as resp:
                chunks: list[bytes] = []
                total = 0
                async for chunk in resp.aiter_bytes():
                    if not chunk:
                        continue
                    remaining = max_bytes - total
                    if remaining <= 0:
                        break
                    chunks.append(chunk[:remaining])
                    total += min(len(chunk), remaining)
                    if total >= max_bytes:
                        break

                raw_bytes = b"".join(chunks)
                encoding = resp.encoding or "utf-8"
                text = raw_bytes.decode(encoding, errors="replace")
                headers = {k.lower(): v for k, v in resp.headers.items()}
                elapsed_ms = int((time.monotonic() - start) * 1000)
                return HttpResponse(
                    url=url,
                    final_url=str(resp.url),
                    status_code=resp.status_code,
                    headers=headers,
                    text=text,
                    elapsed_ms=elapsed_ms,
                )
        except Exception as exc:
            elapsed_ms = int((time.monotonic() - start) * 1000)
            return HttpResponse(
                url=url,
                final_url=url,
                status_code=None,
                elapsed_ms=elapsed_ms,
                error=f"{type(exc).__name__}: {str(exc)[:180]}",
            )


class DnspythonClient:
    """Async DNS resolver for MX, TXT, and DMARC records."""

    def __init__(self, timeout_secs: float = 4.0) -> None:
        import dns.asyncresolver

        self._resolver = dns.asyncresolver.Resolver()
        self._resolver.timeout = timeout_secs
        self._resolver.lifetime = timeout_secs

    async def _query(self, name: str, rdtype: str) -> list[str]:
        try:
            answers = await self._resolver.resolve(name, rdtype)
            values: list[str] = []
            for rdata in answers:
                if rdtype == "MX":
                    host = str(rdata.exchange).rstrip(".").lower()
                    values.append(f"{rdata.preference} {host}")
                elif rdtype == "TXT":
                    # Join multi-chunk TXT strings cleanly
                    if hasattr(rdata, "strings"):
                        joined = b"".join(rdata.strings).decode("utf-8", errors="replace")
                    else:
                        joined = str(rdata).strip('"')
                    values.append(joined)
            return values
        except Exception:
            return []

    async def lookup(self, domain: str) -> DnsRecords:
        try:
            mx, txt, dmarc_txt = await asyncio.gather(
                self._query(domain, "MX"),
                self._query(domain, "TXT"),
                self._query(f"_dmarc.{domain}", "TXT"),
            )
            return DnsRecords(mx=mx, txt=txt, dmarc_txt=dmarc_txt)
        except Exception as exc:
            return DnsRecords(error=f"{type(exc).__name__}: {str(exc)[:180]}")
