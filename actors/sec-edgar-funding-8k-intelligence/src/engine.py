"""Async engine orchestrating SEC EDGAR EFTS searches, Form D XML parsing, and 8-K decoding."""

from __future__ import annotations

import asyncio
import json
import urllib.parse
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any

from .clients import HttpClientProtocol
from .parsers import build_edgar_urls, parse_8k_hit, parse_company_tickers, parse_form_d_xml

SEC_EFTS_URL = "https://efts.sec.gov/LATEST/search-index"
SEC_TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"


@dataclass(slots=True)
class SecQueryConfig:
    mode: str = "form_d_funding"
    keywords: list[str] = field(default_factory=list)
    days_back: int = 7
    date_from: str = ""
    date_to: str = ""
    exclude_investment_funds: bool = True
    min_amount_sold_usd: int = 0
    states: list[str] = field(default_factory=list)
    item_codes: list[str] = field(default_factory=list)
    max_results: int = 25


def _resolve_date_range(cfg: SecQueryConfig) -> tuple[str, str]:
    today = datetime.now(timezone.utc).date()
    end_dt = cfg.date_to.strip() or today.isoformat()
    if cfg.date_from.strip():
        start_dt = cfg.date_from.strip()
    else:
        start_dt = (today - timedelta(days=max(1, min(cfg.days_back, 365)))).isoformat()
    return start_dt, end_dt


async def _search_efts(
    http: HttpClientProtocol,
    *,
    form: str,
    start_dt: str,
    end_dt: str,
    query: str = "",
    size: int = 40,
) -> list[dict[str, Any]]:
    params: dict[str, str] = {
        "forms": form,
        "dateRange": "custom",
        "startdt": start_dt,
        "enddt": end_dt,
        "from": "0",
        "size": str(min(max(size, 1), 100)),
    }
    if query.strip():
        params["q"] = query.strip()
    url = f"{SEC_EFTS_URL}?{urllib.parse.urlencode(params)}"
    resp = await http.get(url, timeout=20.0)
    if not resp.ok or not resp.text:
        return []
    try:
        payload = json.loads(resp.text)
    except Exception:
        return []
    hits = (payload.get("hits") or {}).get("hits") or []
    return [h for h in hits if isinstance(h, dict)]


async def _run_form_d(http: HttpClientProtocol, cfg: SecQueryConfig) -> list[dict[str, Any]]:
    start_dt, end_dt = _resolve_date_range(cfg)
    candidate_size = min(max(cfg.max_results * (3 if cfg.exclude_investment_funds else 2), 20), 100)

    queries = cfg.keywords or [""]
    raw_hits: list[dict[str, Any]] = []
    seen_adsh: set[str] = set()
    for q in queries:
        hits = await _search_efts(http, form="D", start_dt=start_dt, end_dt=end_dt, query=q, size=candidate_size)
        for h in hits:
            src = h.get("_source") or {}
            adsh = str(src.get("adsh") or "")
            if not adsh or adsh in seen_adsh:
                continue
            if cfg.states:
                st_list = [str(s).upper() for s in (src.get("biz_states") or [])]
                wanted = {s.upper() for s in cfg.states}
                if st_list and not any(s in wanted for s in st_list):
                    continue
            seen_adsh.add(adsh)
            raw_hits.append(h)

    # Fetch Form D XMLs politely within SEC fair-access rate limit (max 4 concurrent)
    sem = asyncio.Semaphore(4)
    to_fetch = raw_hits[: min(len(raw_hits), max(cfg.max_results * 3, 30))]

    async def _fetch_one(hit: dict[str, Any]) -> dict[str, Any] | None:
        src = hit.get("_source") or {}
        adsh = str(src.get("adsh") or "")
        ciks = src.get("ciks") or []
        cik = str(ciks[0]) if ciks else ""
        if not adsh or not cik:
            return None
        xml_url, _ = build_edgar_urls(cik, adsh)
        async with sem:
            resp = await http.get(xml_url, timeout=18.0)
            await asyncio.sleep(0.12)
        if not resp.ok or not resp.text:
            return None
        names = src.get("display_names") or []
        locs = src.get("biz_locations") or []
        states = src.get("biz_states") or []
        return parse_form_d_xml(
            resp.text,
            accession_number=adsh,
            filing_date=src.get("file_date"),
            fallback_cik=cik,
            fallback_name=str(names[0]) if names else None,
            fallback_location=str(locs[0]) if locs else None,
            fallback_state=str(states[0]) if states else None,
        )

    parsed_all = await asyncio.gather(*(_fetch_one(h) for h in to_fetch))
    wanted_states = {s.upper() for s in cfg.states}

    results: list[dict[str, Any]] = []
    for rec in parsed_all:
        if rec is None:
            continue
        if cfg.exclude_investment_funds and rec.get("isInvestmentFund"):
            continue
        if cfg.min_amount_sold_usd > 0:
            sold = rec.get("totalAmountSoldUsd") or 0
            if sold < cfg.min_amount_sold_usd:
                continue
        if wanted_states and str(rec.get("state") or "").upper() not in wanted_states:
            continue
        results.append(rec)

    results.sort(
        key=lambda r: (
            str(r.get("filingDate") or ""),
            r.get("totalAmountSoldUsd") or 0,
            r.get("signalScore") or 0,
        ),
        reverse=True,
    )
    return results[: cfg.max_results]


async def _run_8k(http: HttpClientProtocol, cfg: SecQueryConfig) -> list[dict[str, Any]]:
    start_dt, end_dt = _resolve_date_range(cfg)
    queries = cfg.keywords or [""]
    size = min(max(cfg.max_results * 2, 30), 100)

    tickers_task = http.get(SEC_TICKERS_URL, timeout=20.0)
    search_tasks = [
        _search_efts(http, form="8-K", start_dt=start_dt, end_dt=end_dt, query=q, size=size) for q in queries
    ]
    tickers_resp, *batches = await asyncio.gather(tickers_task, *search_tasks)

    cik_to_ticker: dict[str, str] = {}
    if tickers_resp.ok and tickers_resp.text:
        try:
            cik_to_ticker = parse_company_tickers(json.loads(tickers_resp.text))
        except Exception:
            cik_to_ticker = {}

    wanted_items = {c.strip() for c in cfg.item_codes if c.strip()}
    wanted_states = {s.upper() for s in cfg.states}
    seen_adsh: set[str] = set()
    results: list[dict[str, Any]] = []

    for hits in batches:
        for h in hits:
            rec = parse_8k_hit(h, cik_to_ticker=cik_to_ticker)
            if rec is None:
                continue
            adsh = rec["accessionNumber"]
            if adsh in seen_adsh:
                continue
            seen_adsh.add(adsh)
            if wanted_items and not (set(rec.get("itemCodes") or []) & wanted_items):
                continue
            if wanted_states and str(rec.get("state") or "").upper() not in wanted_states:
                continue
            results.append(rec)

    results.sort(key=lambda r: (str(r.get("filingDate") or ""), r.get("signalScore") or 0), reverse=True)
    return results[: cfg.max_results]


async def run_sec_query(http: HttpClientProtocol, cfg: SecQueryConfig) -> list[dict[str, Any]]:
    if cfg.mode == "sec_8k_events":
        return await _run_8k(http, cfg)
    return await _run_form_d(http, cfg)
