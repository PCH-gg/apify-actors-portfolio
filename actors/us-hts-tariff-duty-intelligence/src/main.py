"""Apify Actor entrypoint for US HTSUS Tariff Schedule & Trade Duty Intelligence."""

from __future__ import annotations

import time
from typing import Any

from apify import Actor

from .clients import HttpxClient
from .engine import TariffQueryConfig, run_tariff_query

PPE_EVENT_NAME = "tariff-record"


async def main() -> None:
    async with Actor:
        start = time.monotonic()
        actor_input: dict[str, Any] = await Actor.get_input() or {}

        mode = str(actor_input.get("mode") or "hts_lookup").strip().lower()
        if mode not in ("hts_lookup", "tariff_alerts"):
            mode = "hts_lookup"

        raw_queries = actor_input.get("queries") or (
            ["8507.60", "8471.30"] if mode == "hts_lookup" else ["section 301 tariff"]
        )
        if isinstance(raw_queries, str):
            raw_queries = [q.strip() for q in raw_queries.split(",") if q.strip()]

        cfg = TariffQueryConfig(
            mode=mode,
            queries=[str(q).strip() for q in raw_queries if str(q).strip()],
            include_related_trade_notices=bool(actor_input.get("includeRelatedTradeNotices", True)),
            only_ten_digit_codes=bool(actor_input.get("onlyTenDigitCodes", False)),
            date_from=str(actor_input.get("dateFrom") or "").strip(),
            max_results_per_query=max(1, min(int(actor_input.get("maxResultsPerQuery", 25)), 200)),
        )

        Actor.log.info(f"Running US HTSUS Tariff Intelligence (mode={cfg.mode}, queries={cfg.queries})")
        async with HttpxClient(timeout_secs=20.0) as http:
            records = await run_tariff_query(http, cfg)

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
        Actor.log.info(f"Completed: pushed {pushed}/{len(records)} tariff record(s) in {elapsed}s.")
