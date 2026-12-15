"""Async engine orchestrating USITC HTSUS lookups and Federal Register trade notices."""

from __future__ import annotations

import asyncio
import json
import logging
import re
import urllib.parse
from dataclasses import dataclass, field
from typing import Any

from .clients import HttpClientProtocol
from .parsers import parse_federal_register_notices, parse_usitc_hts_rows

logger = logging.getLogger("apify")

USITC_SEARCH_URL = "https://hts.usitc.gov/reststop/search"
FEDERAL_REGISTER_URL = "https://www.federalregister.gov/api/v1/documents.json"
TRADE_AGENCY_SLUGS: tuple[str, ...] = (
    "trade-representative-office-of-united-states",
    "international-trade-administration",
    "international-trade-commission",
    "u-s-customs-and-border-protection",
    "industry-and-security-bureau",
)


@dataclass(slots=True)
class TariffQueryConfig:
    mode: str = "hts_lookup"
    queries: list[str] = field(default_factory=lambda: ["8507.60", "8471.30"])
    include_related_trade_notices: bool = True
    only_ten_digit_codes: bool = False
    date_from: str = ""
    max_results_per_query: int = 25


def _format_fr_term(term: str) -> str:
    t = term.strip()
    if not t or '"' in t or " AND " in t or " OR " in t:
        return t
    if re.fullmatch(r"\d{4}(?:\.\d{2}){0,3}", t) or len(t.split()) == 2:
        return f'"{t}"'
    return t


async def _fetch_federal_register(
    http: HttpClientProtocol,
    term: str,
    date_from: str,
    per_page: int = 10,
) -> list[dict[str, Any]]:
    params: list[tuple[str, str]] = [
        ("per_page", str(min(max(per_page, 1), 50))),
        ("order", "newest"),
        ("conditions[term]", _format_fr_term(term)),
    ]
    for slug in TRADE_AGENCY_SLUGS:
        params.append(("conditions[agencies][]", slug))
    if date_from:
        params.append(("conditions[publication_date][gte]", date_from))
    url = f"{FEDERAL_REGISTER_URL}?{urllib.parse.urlencode(params)}"
    resp = await http.get(url, timeout=18.0)
    if not resp.ok or not resp.text:
        return []
    try:
        payload = json.loads(resp.text)
    except Exception:
        return []
    return parse_federal_register_notices(payload, query=term)


async def _fetch_usitc_hts(
    http: HttpClientProtocol,
    query: str,
    cfg: TariffQueryConfig,
) -> list[dict[str, Any]]:
    url = f"{USITC_SEARCH_URL}?{urllib.parse.urlencode({'keyword': query})}"
    fr_coro = (
        _fetch_federal_register(http, query, cfg.date_from, per_page=5)
        if cfg.include_related_trade_notices
        else asyncio.sleep(0, result=[])
    )
    hts_resp, notices = await asyncio.gather(http.get(url, timeout=18.0), fr_coro)
    if not hts_resp.ok or not hts_resp.text:
        logger.warning(
            f"USITC HTS lookup failed for query='{query}': status={hts_resp.status_code}, "
            f"error={hts_resp.error}, body={hts_resp.text[:160]!r}"
        )
        return []
    try:
        rows = json.loads(hts_resp.text)
    except Exception:
        return []

    compact_notices = [
        {
            "documentNumber": n.get("documentNumber"),
            "publishedDate": n.get("publishedDate"),
            "title": n.get("description"),
            "tags": n.get("tradeActionTags"),
            "officialUrl": n.get("officialUrl"),
        }
        for n in notices[:3]
    ]
    parsed = parse_usitc_hts_rows(
        rows,
        query=query,
        related_notices=compact_notices,
        only_leaf_codes=cfg.only_ten_digit_codes,
    )
    return parsed[: cfg.max_results_per_query]


async def run_tariff_query(
    http: HttpClientProtocol,
    cfg: TariffQueryConfig,
) -> list[dict[str, Any]]:
    queries = [q.strip() for q in cfg.queries if q.strip()]
    if not queries:
        queries = ["Section 301"] if cfg.mode == "tariff_alerts" else ["8507.60"]

    sem = asyncio.Semaphore(5)

    async def _run_one(q: str) -> list[dict[str, Any]]:
        async with sem:
            if cfg.mode == "tariff_alerts":
                return await _fetch_federal_register(http, q, cfg.date_from, per_page=cfg.max_results_per_query)
            return await _fetch_usitc_hts(http, q, cfg)

    batches = await asyncio.gather(*(_run_one(q) for q in queries))
    seen: set[tuple[str, str]] = set()
    merged: list[dict[str, Any]] = []
    for batch in batches:
        for item in batch:
            key = (
                str(item.get("recordType")),
                str(item.get("htsno") or item.get("documentNumber") or item.get("description")),
            )
            if key not in seen:
                seen.add(key)
                merged.append(item)
    return merged
