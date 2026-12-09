"""Apify Actor entrypoint for EMA EU Pharma Intelligence."""

from __future__ import annotations

import time
from typing import Any

from apify import Actor

from .clients import HttpxClient
from .engine import EMA_ENDPOINTS, EmaQueryConfig, run_ema_query

PPE_EVENT_NAME = "ema-record"


async def main() -> None:
    async with Actor:
        start = time.monotonic()
        actor_input: dict[str, Any] = await Actor.get_input() or {}

        mode = str(actor_input.get("mode") or "feed").strip().lower()
        if mode not in ("feed", "drug_dossier"):
            mode = "feed"

        raw_ds = actor_input.get("datasets") or ["shortages", "dhpc_safety", "medicines"]
        datasets = [d for d in raw_ds if d in EMA_ENDPOINTS]
        if not datasets:
            datasets = ["shortages", "dhpc_safety"]

        raw_kws = actor_input.get("keywords") or []
        if isinstance(raw_kws, str):
            raw_kws = [k.strip() for k in raw_kws.split(",") if k.strip()]

        cfg = EmaQueryConfig(
            mode=mode,
            datasets=datasets,
            keywords=[str(k).strip() for k in raw_kws if str(k).strip()],
            category_filter=str(actor_input.get("categoryFilter") or "all").strip(),
            only_active_shortages=bool(actor_input.get("onlyActiveShortages", False)),
            updated_since=str(actor_input.get("updatedSince") or "").strip(),
            max_results=max(1, min(int(actor_input.get("maxResults", 80)), 3000)),
        )

        Actor.log.info(
            f"Running EMA EU Pharma Intelligence (mode={cfg.mode}, datasets={cfg.datasets}, keywords={cfg.keywords})"
        )
        async with HttpxClient(timeout_secs=30.0) as http:
            records = await run_ema_query(http, cfg)

        ppe_enabled = True
        pushed = 0
        for rec in records:
            charge_result = None
            if ppe_enabled:
                try:
                    charge_result = await Actor.push_data(rec, charged_event_name=PPE_EVENT_NAME)
                except Exception as exc:
                    ppe_enabled = False
                    Actor.log.warning(
                        f"PPE event '{PPE_EVENT_NAME}' not configured yet ({exc}); "
                        "falling back to standard dataset push."
                    )
                    await Actor.push_data(rec)
            else:
                await Actor.push_data(rec)

            pushed += 1
            if charge_result and getattr(charge_result, "event_charge_limit_reached", False):
                Actor.log.info("User spending limit reached; stopping cleanly.")
                break

        elapsed = round(time.monotonic() - start, 2)
        Actor.log.info(f"Completed: pushed {pushed}/{len(records)} EMA record(s) in {elapsed}s.")
