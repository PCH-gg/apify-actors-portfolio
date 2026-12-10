"""Parsers & normalizers for OpenRouter Models API and LiteLLM official pricing JSON."""

from __future__ import annotations

from typing import Any

PROVIDER_ALIASES: dict[str, tuple[str, ...]] = {
    "openai": ("openai", "azure"),
    "anthropic": ("anthropic",),
    "google": ("google", "gemini", "vertex_ai"),
    "deepseek": ("deepseek",),
    "meta": ("meta", "meta-llama"),
    "meta-llama": ("meta", "meta-llama"),
    "mistral": ("mistral", "mistralai"),
    "mistralai": ("mistral", "mistralai"),
    "qwen": ("qwen",),
    "xai": ("x-ai", "xai"),
    "x-ai": ("x-ai", "xai"),
    "cohere": ("cohere", "cohere_chat"),
    "amazon": ("amazon", "bedrock"),
}


def _to_float(val: Any) -> float | None:
    if val is None or val == "":
        return None
    try:
        num = float(val)
        return num if num >= 0 else None
    except (TypeError, ValueError):
        return None


def _to_int(val: Any) -> int | None:
    if val is None or val == "":
        return None
    try:
        num = int(float(val))
        return num if num >= 0 else None
    except (TypeError, ValueError):
        return None


def _per_1m(cost_per_token: float | None) -> float | None:
    if cost_per_token is None:
        return None
    return round(cost_per_token * 1_000_000.0, 4)


def compute_blended_cost_per_1m(in_1m: float | None, out_1m: float | None) -> float | None:
    """Industry-standard 3:1 input-to-output blended USD per 1M tokens."""
    if in_1m is None or out_1m is None:
        return None
    return round((3.0 * in_1m + out_1m) / 4.0, 4)


def compute_workload_cost(
    in_1m: float | None,
    out_1m: float | None,
    est_input_tokens: int,
    est_output_tokens: int,
) -> float | None:
    if in_1m is None or out_1m is None:
        return None
    cost = (est_input_tokens / 1_000_000.0) * in_1m + (est_output_tokens / 1_000_000.0) * out_1m
    return round(cost, 6)


def _canonical_provider(raw: str) -> str:
    low = raw.strip().lower()
    if low.startswith("vertex_ai"):
        return "google"
    if low in ("gemini", "google-ai-studio"):
        return "google"
    if low in ("x-ai", "xai"):
        return "x-ai"
    if low in ("mistralai", "mistral"):
        return "mistralai"
    if low in ("cohere_chat", "cohere"):
        return "cohere"
    return low or "unknown"


def provider_matches(provider: str, raw_provider: str, filters: list[str]) -> bool:
    if not filters:
        return True
    p_low = provider.lower()
    raw_low = raw_provider.lower()
    for f in filters:
        fl = f.strip().lower()
        if not fl:
            continue
        aliases = PROVIDER_ALIASES.get(fl, (fl,))
        if any(a == p_low or a == raw_low or raw_low.startswith(a) or p_low.startswith(a) for a in aliases):
            return True
    return False


def _build_capabilities_csv(
    *,
    tools: bool,
    structured: bool,
    vision: bool,
    reasoning: bool,
    open_weight: bool | None,
) -> str:
    caps: list[str] = []
    if tools:
        caps.append("tools")
    if structured:
        caps.append("structured_outputs")
    if vision:
        caps.append("vision")
    if reasoning:
        caps.append("reasoning")
    if open_weight is True:
        caps.append("open_weight")
    return ", ".join(caps)


def parse_openrouter_models(
    payload: Any,
    *,
    est_input_tokens: int = 1_000_000,
    est_output_tokens: int = 300_000,
) -> list[dict[str, Any]]:
    if not isinstance(payload, dict):
        return []
    rows = payload.get("data")
    if not isinstance(rows, list):
        return []

    records: list[dict[str, Any]] = []
    for m in rows:
        if not isinstance(m, dict):
            continue
        model_id = str(m.get("id") or "").strip()
        if not model_id:
            continue
        raw_provider = model_id.split("/", 1)[0] if "/" in model_id else "openrouter"
        provider = _canonical_provider(raw_provider)
        name = str(m.get("name") or model_id).strip()

        pricing = m.get("pricing") or {}
        in_1m = _per_1m(_to_float(pricing.get("prompt")))
        out_1m = _per_1m(_to_float(pricing.get("completion")))
        cache_read_1m = _per_1m(_to_float(pricing.get("input_cache_read")))
        blended_1m = compute_blended_cost_per_1m(in_1m, out_1m)
        workload_usd = compute_workload_cost(in_1m, out_1m, est_input_tokens, est_output_tokens)

        top_prov = m.get("top_provider") or {}
        ctx = _to_int(m.get("context_length")) or _to_int(top_prov.get("context_length"))
        max_out = _to_int(top_prov.get("max_completion_tokens"))

        arch = m.get("architecture") or {}
        in_mods = [str(x).lower() for x in (arch.get("input_modalities") or [])]
        out_mods = [str(x).lower() for x in (arch.get("output_modalities") or [])]
        params = {str(p).lower() for p in (m.get("supported_parameters") or [])}

        supports_tools = "tools" in params or "tool_choice" in params
        supports_structured = "structured_outputs" in params or "response_format" in params
        supports_vision = "image" in in_mods
        supports_reasoning = "reasoning" in params or "include_reasoning" in params
        is_open_weight = m.get("is_open_weight") if isinstance(m.get("is_open_weight"), bool) else None

        caps_csv = _build_capabilities_csv(
            tools=supports_tools,
            structured=supports_structured,
            vision=supports_vision,
            reasoning=supports_reasoning,
            open_weight=is_open_weight,
        )
        mode_str = "image_generation" if ("image" in out_mods and "text" not in out_mods) else "chat"
        price_label = f"${in_1m:.3f}/${out_1m:.3f} per 1M" if (in_1m is not None and out_1m is not None) else "variable"
        ctx_label = f"{ctx // 1000}k ctx" if ctx and ctx >= 1000 else (f"{ctx} ctx" if ctx else "n/a ctx")

        records.append(
            {
                "recordType": "llm_model_pricing",
                "source": "openrouter",
                "provider": provider,
                "rawProvider": raw_provider,
                "modelId": model_id,
                "modelName": name,
                "mode": mode_str,
                "contextWindow": ctx,
                "maxOutputTokens": max_out,
                "inputCostPer1mUsd": in_1m,
                "outputCostPer1mUsd": out_1m,
                "cacheReadCostPer1mUsd": cache_read_1m,
                "batchInputCostPer1mUsd": None,
                "blendedCostPer1mUsd": blended_1m,
                "estimatedWorkloadCostUsd": workload_usd,
                "inputModalities": in_mods,
                "outputModalities": out_mods,
                "supportsTools": supports_tools,
                "supportsStructuredOutputs": supports_structured,
                "supportsVision": supports_vision,
                "supportsReasoning": supports_reasoning,
                "isOpenWeight": is_open_weight,
                "deprecationDate": None,
                "successorModel": None,
                "deprecationSource": None,
                "capabilitiesCsv": caps_csv,
                "officialUrl": f"https://openrouter.ai/{model_id}",
                "summaryLine": f"[OpenRouter] {model_id} | {price_label} | {ctx_label} | {caps_csv or 'text'}",
            }
        )
    return records


def parse_litellm_models(
    payload: Any,
    *,
    est_input_tokens: int = 1_000_000,
    est_output_tokens: int = 300_000,
) -> list[dict[str, Any]]:
    if not isinstance(payload, dict):
        return []

    records: list[dict[str, Any]] = []
    for model_id, meta in payload.items():
        if model_id == "sample_spec" or not isinstance(meta, dict):
            continue
        raw_provider = str(meta.get("litellm_provider") or "unknown").strip()
        provider = _canonical_provider(raw_provider)
        mode_str = str(meta.get("mode") or "chat").strip().lower()

        in_1m = _per_1m(_to_float(meta.get("input_cost_per_token")))
        out_1m = _per_1m(_to_float(meta.get("output_cost_per_token")))
        cache_read_1m = _per_1m(_to_float(meta.get("cache_read_input_token_cost")))
        batch_in_1m = _per_1m(_to_float(meta.get("input_cost_per_token_batches")))
        blended_1m = compute_blended_cost_per_1m(in_1m, out_1m)
        workload_usd = compute_workload_cost(in_1m, out_1m, est_input_tokens, est_output_tokens)

        ctx = _to_int(meta.get("max_input_tokens")) or _to_int(meta.get("max_tokens"))
        max_out = _to_int(meta.get("max_output_tokens")) or _to_int(meta.get("max_tokens"))

        supports_tools = bool(meta.get("supports_function_calling") or meta.get("supports_parallel_function_calling"))
        supports_structured = bool(meta.get("supports_response_schema"))
        supports_vision = bool(meta.get("supports_vision"))
        supports_reasoning = bool(meta.get("supports_reasoning"))

        deprecation_date = str(meta.get("deprecation_date") or "").strip() or None
        successor_model = str(meta.get("successor_model") or "").strip() or None
        deprecation_source = str(meta.get("deprecation_source") or "").strip() or None

        caps_csv = _build_capabilities_csv(
            tools=supports_tools,
            structured=supports_structured,
            vision=supports_vision,
            reasoning=supports_reasoning,
            open_weight=None,
        )
        price_label = f"${in_1m:.3f}/${out_1m:.3f} per 1M" if (in_1m is not None and out_1m is not None) else "n/a"
        ctx_label = f"{ctx // 1000}k ctx" if ctx and ctx >= 1000 else (f"{ctx} ctx" if ctx else "n/a ctx")
        dep_label = f" | DEPRECATED {deprecation_date} -> {successor_model or 'check docs'}" if deprecation_date else ""

        records.append(
            {
                "recordType": "llm_deprecation_alert" if deprecation_date else "llm_model_pricing",
                "source": "litellm",
                "provider": provider,
                "rawProvider": raw_provider,
                "modelId": model_id,
                "modelName": model_id,
                "mode": mode_str,
                "contextWindow": ctx,
                "maxOutputTokens": max_out,
                "inputCostPer1mUsd": in_1m,
                "outputCostPer1mUsd": out_1m,
                "cacheReadCostPer1mUsd": cache_read_1m,
                "batchInputCostPer1mUsd": batch_in_1m,
                "blendedCostPer1mUsd": blended_1m,
                "estimatedWorkloadCostUsd": workload_usd,
                "inputModalities": ["text", "image"] if supports_vision else ["text"],
                "outputModalities": ["text"],
                "supportsTools": supports_tools,
                "supportsStructuredOutputs": supports_structured,
                "supportsVision": supports_vision,
                "supportsReasoning": supports_reasoning,
                "isOpenWeight": None,
                "deprecationDate": deprecation_date,
                "successorModel": successor_model,
                "deprecationSource": deprecation_source,
                "capabilitiesCsv": caps_csv,
                "officialUrl": deprecation_source
                or "https://github.com/BerriAI/litellm/blob/main/model_prices_and_context_window.json",
                "summaryLine": f"[LiteLLM/{raw_provider}] {model_id} | {price_label} | {ctx_label}{dep_label}",
            }
        )
    return records
