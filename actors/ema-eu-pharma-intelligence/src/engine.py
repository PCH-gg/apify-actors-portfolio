"""Async orchestrator fetching official twice-daily EMA JSON datasets."""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass, field
from typing import Any

from .clients import HttpClientProtocol
from .parsers import (
    build_drug_dossier,
    parse_ema_dhpc_safety,
    parse_ema_medicines,
    parse_ema_orphan_designations,
    parse_ema_shortages,
)

EMA_ENDPOINTS: dict[str, tuple[str, Any]] = {
    "shortages": (
        "https://www.ema.europa.eu/en/documents/report/shortages-output-json-report_en.json",
        parse_ema_shortages,
    ),
    "medicines": (
        "https://www.ema.europa.eu/en/documents/report/medicines-output-medicines_json-report_en.json",
        parse_ema_medicines,
    ),
    "orphan_designations": (
        "https://www.ema.europa.eu/en/documents/report/medicines-output-orphan_designations-json-report_en.json",
        parse_ema_orphan_designations,
    ),
    "dhpc_safety": (
        "https://www.ema.europa.eu/en/documents/report/dhpc-output-json-report_en.json",
        parse_ema_dhpc_safety,
    ),
}


@dataclass(slots=True)
class EmaQueryConfig:
    mode: str = "feed"
    datasets: list[str] = field(default_factory=lambda: ["shortages", "dhpc_safety", "medicines"])
    keywords: list[str] = field(default_factory=list)
    category_filter: str = "all"
    only_active_shortages: bool = False
    updated_since: str = ""
    max_results: int = 80


def _matches_ema_record(rec: dict[str, Any], term: str) -> bool:
    t = term.strip().lower()
    if not t:
        return True
    blob = " ".join(
        str(rec.get(k) or "")
        for k in (
            "medicineName",
            "activeSubstance",
            "emaReference",
            "atcCode",
            "therapeuticArea",
            "therapeuticIndication",
            "marketingAuthHolder",
            "status",
        )
    ).lower()
    if t in blob:
        return True
    tokens = [tok for tok in t.split() if len(tok) >= 2]
    return bool(tokens) and all(tok in blob for tok in tokens)


async def run_ema_query(
    http: HttpClientProtocol,
    cfg: EmaQueryConfig,
) -> list[dict[str, Any]]:
    selected = [d for d in cfg.datasets if d in EMA_ENDPOINTS]
    if not selected:
        selected = ["shortages", "dhpc_safety"]

    async def _fetch_one(ds_name: str) -> list[dict[str, Any]]:
        url, parser_fn = EMA_ENDPOINTS[ds_name]
        resp = await http.get(url, timeout=30.0)
        if not resp.ok or not resp.text:
            return []
        try:
            payload = json.loads(resp.text)
        except Exception:
            return []
        return parser_fn(payload)

    batches = await asyncio.gather(*(_fetch_one(d) for d in selected))
    pool: list[dict[str, Any]] = []
    for batch in batches:
        for rec in batch:
            if cfg.category_filter != "all":
                if str(rec.get("category") or "").lower() != cfg.category_filter.lower():
                    continue
            if cfg.only_active_shortages and rec["dataset"] == "shortages" and rec.get("isShortageResolved"):
                continue
            if cfg.updated_since:
                rec_date = str(rec.get("lastUpdatedDate") or rec.get("publishedDate") or "")
                if not rec_date or rec_date < cfg.updated_since:
                    continue
            pool.append(rec)

    pool.sort(key=lambda r: str(r.get("lastUpdatedDate") or r.get("publishedDate") or ""), reverse=True)

    if cfg.mode == "drug_dossier":
        queries = [k.strip() for k in cfg.keywords if k.strip()] or ["ustekinumab"]
        return [
            build_drug_dossier(q, [r for r in pool if _matches_ema_record(r, q)])
            for q in queries
        ]

    kws = [k.strip() for k in cfg.keywords if k.strip()]
    if kws:
        pool = [r for r in pool if any(_matches_ema_record(r, kw) for kw in kws)]
    return pool[: cfg.max_results]
