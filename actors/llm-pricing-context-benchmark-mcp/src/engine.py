"""Async engine for AI/LLM pricing catalog, MCP model advisor, and deprecation alerts."""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass, field
from typing import Any

from .clients import HttpClientProtocol
from .parsers import parse_litellm_models, parse_openrouter_models, provider_matches

OPENROUTER_MODELS_URL = "https://openrouter.ai/api/v1/models"
LITELLM_PRICES_URL = (
    "https://raw.githubusercontent.com/BerriAI/litellm/main/model_prices_and_context_window.json"
)
CHAT_MODES = {"chat", "completion", "responses"}


@dataclass(slots=True)
class LlmPricingConfig:
    mode: str = "model_advisor"
    sources: list[str] = field(default_factory=lambda: ["openrouter", "litellm"])
    providers: list[str] = field(default_factory=list)
    keywords: list[str] = field(default_factory=list)
    min_context_window: int = 0
    max_blended_cost_per_1m: float = 0.0
    require_tools: bool = False
    require_structured_outputs: bool = False
    require_vision: bool = False
    require_reasoning: bool = False
    open_weight_only: bool = False
    exclude_free_tiers: bool = True
    sort_by: str = "blended_cost_asc"
    estimated_input_tokens: int = 1_000_000
    estimated_output_tokens: int = 300_000
    max_results: int = 50


def _matches_filters(rec: dict[str, Any], cfg: LlmPricingConfig) -> bool:
    if not provider_matches(rec.get("provider", ""), rec.get("rawProvider", ""), cfg.providers):
        return False

    if cfg.keywords:
        hay = f"{rec.get('modelId', '')} {rec.get('modelName', '')} {rec.get('provider', '')}".lower()
        if not any(kw.lower() in hay for kw in cfg.keywords):
            return False

    if cfg.mode == "deprecations":
        return bool(rec.get("deprecationDate"))

    if cfg.mode == "model_advisor" and rec.get("mode") not in CHAT_MODES:
        return False

    in_cost = rec.get("inputCostPer1mUsd")
    out_cost = rec.get("outputCostPer1mUsd")
    blended = rec.get("blendedCostPer1mUsd")

    if cfg.mode == "model_advisor" and blended is None:
        return False
    if cfg.exclude_free_tiers:
        if blended is not None and blended <= 0.0:
            return False
        if in_cost == 0.0 and out_cost == 0.0:
            return False

    ctx = rec.get("contextWindow") or 0
    if cfg.min_context_window > 0 and ctx < cfg.min_context_window:
        return False

    if cfg.max_blended_cost_per_1m > 0:
        if blended is None or blended > cfg.max_blended_cost_per_1m:
            return False

    if cfg.require_tools and not rec.get("supportsTools"):
        return False
    if cfg.require_structured_outputs and not rec.get("supportsStructuredOutputs"):
        return False
    if cfg.require_vision and not rec.get("supportsVision"):
        return False
    if cfg.require_reasoning and not rec.get("supportsReasoning"):
        return False
    if cfg.open_weight_only and rec.get("isOpenWeight") is not True:
        return False

    return True


def _sort_key(rec: dict[str, Any], cfg: LlmPricingConfig) -> tuple[Any, ...]:
    if cfg.mode == "deprecations":
        return (rec.get("deprecationDate") or "9999-99-99", rec.get("modelId") or "")
    if cfg.sort_by == "input_cost_asc":
        v = rec.get("inputCostPer1mUsd")
        return (v is None, v if v is not None else 1e9, -(rec.get("contextWindow") or 0))
    if cfg.sort_by == "output_cost_asc":
        v = rec.get("outputCostPer1mUsd")
        return (v is None, v if v is not None else 1e9, -(rec.get("contextWindow") or 0))
    if cfg.sort_by == "context_desc":
        return (-(rec.get("contextWindow") or 0), rec.get("blendedCostPer1mUsd") or 1e9)
    # Default: blended_cost_asc
    v = rec.get("blendedCostPer1mUsd")
    return (v is None, v if v is not None else 1e9, -(rec.get("contextWindow") or 0))


async def run_llm_pricing_query(
    http: HttpClientProtocol,
    cfg: LlmPricingConfig,
) -> list[dict[str, Any]]:
    sources = list(cfg.sources)
    if cfg.mode == "deprecations" and "litellm" not in sources:
        sources.append("litellm")

    tasks: list[tuple[str, Any]] = []
    if "openrouter" in sources:
        tasks.append(("openrouter", http.get(OPENROUTER_MODELS_URL, timeout=25.0)))
    if "litellm" in sources:
        tasks.append(("litellm", http.get(LITELLM_PRICES_URL, timeout=30.0)))

    responses = await asyncio.gather(*(t[1] for t in tasks))
    all_records: list[dict[str, Any]] = []

    for (src_name, _), resp in zip(tasks, responses):
        if not resp.ok or not resp.text:
            continue
        try:
            payload = json.loads(resp.text)
        except Exception:
            continue
        if src_name == "openrouter":
            all_records.extend(
                parse_openrouter_models(
                    payload,
                    est_input_tokens=cfg.estimated_input_tokens,
                    est_output_tokens=cfg.estimated_output_tokens,
                )
            )
        elif src_name == "litellm":
            all_records.extend(
                parse_litellm_models(
                    payload,
                    est_input_tokens=cfg.estimated_input_tokens,
                    est_output_tokens=cfg.estimated_output_tokens,
                )
            )

    filtered = [r for r in all_records if _matches_filters(r, cfg)]
    filtered.sort(key=lambda r: _sort_key(r, cfg))

    # Deduplicate by (source, modelId)
    seen: set[tuple[str, str]] = set()
    deduped: list[dict[str, Any]] = []
    for rec in filtered:
        key = (str(rec.get("source")), str(rec.get("modelId")))
        if key in seen:
            continue
        seen.add(key)
        if cfg.mode == "model_advisor":
            rec["recordType"] = "mcp_model_recommendation"
            rec["advisorRank"] = len(deduped) + 1
            est_cost = rec.get("estimatedWorkloadCostUsd")
            cost_part = f" | Est Workload: ${est_cost:.4f}" if est_cost is not None else ""
            rec["summaryLine"] = f"#{rec['advisorRank']} {rec['summaryLine']}{cost_part}"
        deduped.append(rec)
        if len(deduped) >= cfg.max_results:
            break
    return deduped
