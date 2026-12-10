"""Apify Actor entrypoint for US SEC EDGAR Startup Funding (Form D) & 8-K Events (MCP)."""

from __future__ import annotations

import time
from typing import Any

from apify import Actor

from .clients import HttpxClient
from .engine import SecQueryConfig, run_sec_query

PPE_EVENT_NAME = "sec-filing-record"


def _as_list(raw: Any) -> list[str]:
    if isinstance(raw, str):
        return [x.strip() for x in raw.split(",") if x.strip()]
    if isinstance(raw, list):
        return [str(x).strip() for x in raw if str(x).strip()]
    return []


async def main() -> None:
    async with Actor:
        start = time.monotonic()
        actor_input: dict[str, Any] = await Actor.get_input() or {}

        mode = str(actor_input.get("mode") or "form_d_funding").strip().lower()
        if mode not in ("form_d_funding", "sec_8k_events"):
            mode = "form_d_funding"

        cfg = SecQueryConfig(
            mode=mode,
            keywords=_as_list(actor_input.get("keywords")),
            days_back=max(1, min(int(actor_input.get("daysBack", 7) or 7), 365)),
            date_from=str(actor_input.get("dateFrom") or "").strip(),
            date_to=str(actor_input.get("dateTo") or "").strip(),
            exclude_investment_funds=bool(actor_input.get("excludeInvestmentFunds", True)),
            min_amount_sold_usd=max(0, int(actor_input.get("minAmountSoldUsd", 0) or 0)),
            states=_as_list(actor_input.get("states")),
            item_codes=_as_list(actor_input.get("itemCodes")),
            max_results=max(1, min(int(actor_input.get("maxResults", 25) or 25), 150)),
        )

        Actor.log.info(
            f"Running US SEC EDGAR Intelligence (mode={cfg.mode}, daysBack={cfg.days_back}, "
            f"excludeFunds={cfg.exclude_investment_funds}, keywords={cfg.keywords})"
        )

        async with HttpxClient(timeout_secs=20.0) as http:
            records = await run_sec_query(http, cfg)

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
        Actor.log.info(f"Completed: pushed {pushed}/{len(records)} SEC filing record(s) in {elapsed}s.")
