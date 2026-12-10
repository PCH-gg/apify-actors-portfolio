"""Apify Actor entrypoint for AI & LLM Model Pricing, Context & Routing Intelligence (MCP)."""

from __future__ import annotations

import time
from typing import Any

from apify import Actor

from .clients import HttpxClient
from .engine import LlmPricingConfig, run_llm_pricing_query

PPE_EVENT_NAME = "llm-model-record"
VALID_SOURCES = {"openrouter", "litellm"}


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

        mode = str(actor_input.get("mode") or "model_advisor").strip().lower()
        if mode not in ("catalog", "model_advisor", "deprecations"):
            mode = "model_advisor"

        raw_sources = _as_list(actor_input.get("sources")) or ["openrouter", "litellm"]
        sources = [s for s in raw_sources if s in VALID_SOURCES] or ["openrouter", "litellm"]

        sort_by = str(actor_input.get("sortBy") or "blended_cost_asc").strip().lower()
        if sort_by not in ("blended_cost_asc", "input_cost_asc", "output_cost_asc", "context_desc"):
            sort_by = "blended_cost_asc"

        raw_cap = str(actor_input.get("maxBlendedCostPer1mUsd") or "").strip()
        try:
            max_blended_cap = max(0.0, float(raw_cap)) if raw_cap else 0.0
        except ValueError:
            max_blended_cap = 0.0

        cfg = LlmPricingConfig(
            mode=mode,
            sources=sources,
            providers=_as_list(actor_input.get("providers")),
            keywords=_as_list(actor_input.get("keywords")),
            min_context_window=max(0, int(actor_input.get("minContextWindow", 0) or 0)),
            max_blended_cost_per_1m=max_blended_cap,
            require_tools=bool(actor_input.get("requireTools", False)),
            require_structured_outputs=bool(actor_input.get("requireStructuredOutputs", False)),
            require_vision=bool(actor_input.get("requireVision", False)),
            require_reasoning=bool(actor_input.get("requireReasoning", False)),
            open_weight_only=bool(actor_input.get("openWeightOnly", False)),
            exclude_free_tiers=bool(actor_input.get("excludeFreeTiers", True)),
            sort_by=sort_by,
            estimated_input_tokens=max(0, int(actor_input.get("estimatedInputTokens", 1_000_000) or 0)),
            estimated_output_tokens=max(0, int(actor_input.get("estimatedOutputTokens", 300_000) or 0)),
            max_results=max(1, min(int(actor_input.get("maxResults", 50) or 50), 2000)),
        )

        Actor.log.info(
            f"Running AI & LLM Pricing Intelligence (mode={cfg.mode}, sources={cfg.sources}, "
            f"providers={cfg.providers}, minCtx={cfg.min_context_window})"
        )

        async with HttpxClient(timeout_secs=30.0) as http:
            records = await run_llm_pricing_query(http, cfg)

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
        Actor.log.info(f"Completed: pushed {pushed}/{len(records)} LLM pricing record(s) in {elapsed}s.")
