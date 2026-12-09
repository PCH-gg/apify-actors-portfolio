"""Apify Actor entrypoint for EU Safety Gate + US CPSC & FDA Product Recalls Monitor."""

from __future__ import annotations

import time
from typing import Any

from apify import Actor

from .clients import HttpxClient
from .engine import SafetyQueryConfig, run_safety_query

PPE_EVENT_NAME = "safety-record"
VALID_SOURCES = {"eu_safety_gate", "us_fda_device", "us_fda_food", "us_fda_drug", "us_cpsc"}


async def main() -> None:
    async with Actor:
        start = time.monotonic()
        actor_input: dict[str, Any] = await Actor.get_input() or {}

        mode = str(actor_input.get("mode") or "feed").strip().lower()
        if mode not in ("feed", "compliance_check"):
            mode = "feed"

        raw_sources = actor_input.get("sources") or [
            "eu_safety_gate",
            "us_fda_device",
            "us_fda_food",
            "us_cpsc",
        ]
        sources = [s for s in raw_sources if s in VALID_SOURCES]
        if not sources:
            sources = ["eu_safety_gate", "us_fda_device"]

        raw_keywords = actor_input.get("keywords") or []
        if isinstance(raw_keywords, str):
            raw_keywords = [k.strip() for k in raw_keywords.split(",") if k.strip()]

        raw_categories = actor_input.get("categories") or []
        if isinstance(raw_categories, str):
            raw_categories = [c.strip() for c in raw_categories.split(",") if c.strip()]

        cfg = SafetyQueryConfig(
            mode=mode,
            sources=sources,
            keywords=[str(k).strip() for k in raw_keywords if str(k).strip()],
            exclude_motor_vehicles=bool(actor_input.get("excludeMotorVehicles", True)),
            categories=[str(c).strip() for c in raw_categories if str(c).strip()],
            country_of_origin=str(actor_input.get("countryOfOrigin") or "").strip(),
            severity_filter=str(actor_input.get("severityFilter") or "all").strip(),
            eu_weeks_back=max(1, min(int(actor_input.get("euWeeksBack", 4)), 52)),
            date_from=str(actor_input.get("dateFrom") or "").strip(),
            max_results=max(1, min(int(actor_input.get("maxResults", 60)), 2000)),
        )

        Actor.log.info(
            f"Running EU/US Product Safety Monitor (mode={cfg.mode}, sources={cfg.sources}, "
            f"keywords={cfg.keywords}, euWeeksBack={cfg.eu_weeks_back})"
        )

        async with HttpxClient(timeout_secs=20.0) as http:
            records = await run_safety_query(http, cfg)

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
        Actor.log.info(f"Completed: pushed {pushed}/{len(records)} safety record(s) in {elapsed}s.")
