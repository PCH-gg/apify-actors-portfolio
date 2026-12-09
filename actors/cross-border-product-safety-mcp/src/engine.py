"""Async multi-source orchestrator for EU Safety Gate, US openFDA, and US CPSC."""

from __future__ import annotations

import asyncio
import json
import urllib.parse
from dataclasses import dataclass, field
from typing import Any

from .clients import HttpClientProtocol
from .parsers import (
    build_compliance_check_report,
    parse_cpsc_recalls_json,
    parse_eu_weekly_detail_xml,
    parse_eu_weekly_list_xml,
    parse_openfda_enforcement_json,
)

EU_WEEKLY_LIST_URL = "https://ec.europa.eu/safety-gate-alerts/api/download/weeklyReport/list/xml/en"
OPENFDA_BASE_URLS = {
    "us_fda_device": ("device", "https://api.fda.gov/device/enforcement.json"),
    "us_fda_food": ("food", "https://api.fda.gov/food/enforcement.json"),
    "us_fda_drug": ("drug", "https://api.fda.gov/drug/enforcement.json"),
}
CPSC_BASE_URL = "https://www.saferproducts.gov/RestWebServices/Recall"


@dataclass(slots=True)
class SafetyQueryConfig:
    mode: str = "feed"
    sources: list[str] = field(
        default_factory=lambda: ["eu_safety_gate", "us_fda_device", "us_fda_food", "us_cpsc"]
    )
    keywords: list[str] = field(default_factory=list)
    exclude_motor_vehicles: bool = True
    categories: list[str] = field(default_factory=list)
    country_of_origin: str = ""
    severity_filter: str = "all"
    eu_weeks_back: int = 4
    date_from: str = ""
    max_results: int = 60


async def _fetch_eu_safety_gate(
    http: HttpClientProtocol,
    weeks_back: int,
) -> list[dict[str, Any]]:
    list_resp = await http.get(EU_WEEKLY_LIST_URL, timeout=20.0)
    if not list_resp.ok or not list_resp.text:
        return []
    reports = parse_eu_weekly_list_xml(list_resp.text)[: max(1, min(weeks_back, 52))]
    if not reports:
        return []

    sem = asyncio.Semaphore(5)

    async def _fetch_week(url: str) -> list[dict[str, Any]]:
        async with sem:
            resp = await http.get(url, timeout=25.0)
            if not resp.ok or not resp.text:
                return []
            return parse_eu_weekly_detail_xml(resp.text)

    weekly_batches = await asyncio.gather(*(_fetch_week(r["url"]) for r in reports))
    all_alerts: list[dict[str, Any]] = []
    for batch in weekly_batches:
        all_alerts.extend(batch)
    return all_alerts


async def _fetch_openfda_source(
    http: HttpClientProtocol,
    source_key: str,
    keywords: list[str],
    date_from: str,
    limit: int = 50,
) -> list[dict[str, Any]]:
    domain_kind, base_url = OPENFDA_BASE_URLS[source_key]
    search_clauses: list[str] = []

    if date_from:
        clean_date = date_from.replace("-", "")
        if len(clean_date) == 8 and clean_date.isdigit():
            search_clauses.append(f"report_date:[{clean_date}+TO+20991231]")

    if keywords:
        escaped_terms = []
        for kw in keywords[:6]:
            term = kw.strip().replace('"', "")
            if term:
                escaped_terms.append(f'product_description:"{term}"+OR+reason_for_recall:"{term}"')
        if escaped_terms:
            search_clauses.append("(" + "+OR+".join(escaped_terms) + ")")

    params = [f"limit={min(max(limit, 10), 100)}", "sort=report_date:desc"]
    if search_clauses:
        query_expr = "+AND+".join(search_clauses)
        # Build URL directly so openFDA '+' operators remain unencoded
        url = f"{base_url}?search={query_expr}&{'&'.join(params)}"
    else:
        url = f"{base_url}?{'&'.join(params)}"

    resp = await http.get(url, timeout=18.0)
    if not resp.ok or not resp.text:
        return []
    try:
        payload = json.loads(resp.text)
    except Exception:
        return []
    return parse_openfda_enforcement_json(payload, domain_kind=domain_kind)


async def _fetch_cpsc(
    http: HttpClientProtocol,
    keywords: list[str],
    date_from: str,
) -> list[dict[str, Any]]:
    query_urls: list[str] = []
    if keywords:
        for kw in keywords[:4]:
            params = {"format": "json", "ProductDescription": kw.strip()}
            if date_from:
                params["RecallDateStart"] = date_from
            query_urls.append(f"{CPSC_BASE_URL}?{urllib.parse.urlencode(params)}")
    else:
        params = {"format": "json"}
        if date_from:
            params["RecallDateStart"] = date_from
        else:
            params["RecallDateStart"] = "2025-01-01"
        query_urls.append(f"{CPSC_BASE_URL}?{urllib.parse.urlencode(params)}")

    async def _one(url: str) -> list[dict[str, Any]]:
        resp = await http.get(url, timeout=18.0)
        if not resp.ok or not resp.text:
            return []
        try:
            payload = json.loads(resp.text)
        except Exception:
            return []
        return parse_cpsc_recalls_json(payload)

    batches = await asyncio.gather(*(_one(u) for u in query_urls))
    merged: list[dict[str, Any]] = []
    for batch in batches:
        merged.extend(batch)
    return merged


def _matches_text(alert: dict[str, Any], term: str) -> bool:
    t = term.strip().lower()
    if not t:
        return True
    haystack = " ".join(
        str(alert.get(k) or "")
        for k in (
            "category",
            "productName",
            "brand",
            "modelOrCode",
            "barcodeOrGtin",
            "riskType",
            "hazardDescription",
            "measuresOrRemedy",
        )
    ).lower()
    # Match either full phrase or all whitespace tokens
    if t in haystack:
        return True
    tokens = [tok for tok in t.split() if len(tok) >= 2]
    return bool(tokens) and all(tok in haystack for tok in tokens)


def filter_alerts(
    alerts: list[dict[str, Any]],
    cfg: SafetyQueryConfig,
    *,
    apply_keywords: bool = True,
) -> list[dict[str, Any]]:
    """Deduplicate, apply category/origin/severity/keyword filters, and sort."""
    seen: set[tuple[str, str]] = set()
    filtered: list[dict[str, Any]] = []

    norm_cats = [c.strip().lower() for c in cfg.categories if c.strip()]
    norm_origin = cfg.country_of_origin.strip().lower()
    norm_keywords = [k.strip() for k in cfg.keywords if k.strip()]

    for alert in alerts:
        key = (str(alert.get("source")), str(alert.get("alertId")))
        if key in seen:
            continue
        seen.add(key)

        cat_l = str(alert.get("category") or "").lower()
        if cfg.exclude_motor_vehicles and "motor vehicle" in cat_l:
            continue

        if norm_cats and not any(c in cat_l for c in norm_cats):
            continue

        if norm_origin:
            origin_l = str(alert.get("countryOfOrigin") or "").lower()
            if norm_origin not in origin_l:
                continue

        if cfg.severity_filter == "critical_only" and alert.get("severity") != "Critical":
            continue

        if apply_keywords and norm_keywords:
            if not any(_matches_text(alert, kw) for kw in norm_keywords):
                continue

        filtered.append(alert)

    filtered.sort(
        key=lambda a: (
            str(a.get("publishedDate") or ""),
            int(a.get("complianceRiskScore") or 0),
        ),
        reverse=True,
    )
    return filtered


async def run_safety_query(
    http: HttpClientProtocol,
    cfg: SafetyQueryConfig,
) -> list[dict[str, Any]]:
    """Execute multi-source regulatory fetch and return feed items or pre-check reports."""
    tasks = []
    sources_set = set(cfg.sources)

    if "eu_safety_gate" in sources_set:
        tasks.append(_fetch_eu_safety_gate(http, cfg.eu_weeks_back))

    for fda_key in ("us_fda_device", "us_fda_food", "us_fda_drug"):
        if fda_key in sources_set:
            tasks.append(
                _fetch_openfda_source(
                    http,
                    fda_key,
                    cfg.keywords,
                    cfg.date_from,
                    limit=min(max(cfg.max_results, 40), 100),
                )
            )

    if "us_cpsc" in sources_set:
        tasks.append(_fetch_cpsc(http, cfg.keywords, cfg.date_from))

    batches = await asyncio.gather(*tasks) if tasks else []
    raw_alerts: list[dict[str, Any]] = []
    for batch in batches:
        raw_alerts.extend(batch)

    if cfg.mode == "compliance_check":
        base_pool = filter_alerts(raw_alerts, cfg, apply_keywords=False)
        queries = [k.strip() for k in cfg.keywords if k.strip()] or ["consumer product"]
        reports = []
        for q in queries:
            matches = [a for a in base_pool if _matches_text(a, q)]
            reports.append(build_compliance_check_report(q, matches))
        return reports

    final_alerts = filter_alerts(raw_alerts, cfg, apply_keywords=True)
    return final_alerts[: cfg.max_results]
