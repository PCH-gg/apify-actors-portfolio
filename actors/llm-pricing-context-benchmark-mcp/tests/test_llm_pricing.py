"""Comprehensive offline unit tests for AI & LLM Pricing, Context & Routing Intelligence (MCP)."""

from __future__ import annotations

import asyncio
import json
import unittest

from src.clients import HttpResponse
from src.engine import LITELLM_PRICES_URL, OPENROUTER_MODELS_URL, LlmPricingConfig, run_llm_pricing_query
from src.parsers import compute_blended_cost_per_1m, compute_workload_cost, parse_litellm_models, parse_openrouter_models

SAMPLE_OPENROUTER = {
    "data": [
        {
            "id": "deepseek/deepseek-chat-v3",
            "name": "DeepSeek: DeepSeek V3",
            "is_open_weight": True,
            "context_length": 131072,
            "architecture": {"input_modalities": ["text"], "output_modalities": ["text"]},
            "pricing": {"prompt": "0.00000028", "completion": "0.00000088", "input_cache_read": "0.00000007"},
            "top_provider": {"context_length": 131072, "max_completion_tokens": 16384},
            "supported_parameters": ["tools", "structured_outputs", "response_format"],
        },
        {
            "id": "google/gemini-2.5-pro",
            "name": "Google: Gemini 2.5 Pro",
            "is_open_weight": False,
            "context_length": 1048576,
            "architecture": {"input_modalities": ["text", "image"], "output_modalities": ["text"]},
            "pricing": {"prompt": "0.00000125", "completion": "0.00001"},
            "top_provider": {"context_length": 1048576, "max_completion_tokens": 65536},
            "supported_parameters": ["tools", "structured_outputs", "reasoning"],
        },
        {
            "id": "meta-llama/llama-free:free",
            "name": "Free Preview Model",
            "is_open_weight": True,
            "context_length": 32768,
            "architecture": {"input_modalities": ["text"], "output_modalities": ["text"]},
            "pricing": {"prompt": "0", "completion": "0"},
            "supported_parameters": ["tools"],
        },
    ]
}

SAMPLE_LITELLM = {
    "sample_spec": {"input_cost_per_token": 0.0},
    "gpt-4o": {
        "litellm_provider": "openai",
        "mode": "chat",
        "input_cost_per_token": 2.5e-6,
        "output_cost_per_token": 1.0e-5,
        "cache_read_input_token_cost": 1.25e-6,
        "input_cost_per_token_batches": 1.25e-6,
        "max_input_tokens": 128000,
        "max_output_tokens": 16384,
        "supports_function_calling": True,
        "supports_response_schema": True,
        "supports_vision": True,
        "deprecation_date": "2027-01-14",
        "successor_model": "gpt-6-luna",
        "deprecation_source": "https://developers.openai.com/api/docs/deprecations",
    },
    "text-embedding-3-small": {
        "litellm_provider": "openai",
        "mode": "embedding",
        "input_cost_per_token": 2e-8,
        "output_cost_per_token": 0.0,
        "max_input_tokens": 8191,
    },
}


class FakeHttpClient:
    def __init__(self, responses: dict[str, HttpResponse]) -> None:
        self._responses = responses

    async def get(self, url: str, *, timeout: float = 25.0) -> HttpResponse:
        return self._responses.get(url, HttpResponse(url=url, status_code=404, text=""))


class TestLlmPricing(unittest.TestCase):
    def test_cost_math_and_parsers(self) -> None:
        # 3:1 blended = (3*2.5 + 10.0) / 4 = 4.375
        self.assertEqual(compute_blended_cost_per_1m(2.5, 10.0), 4.375)
        # 1M input @ 2.5 + 300k output @ 10.0 = 5.5
        self.assertEqual(compute_workload_cost(2.5, 10.0, 1_000_000, 300_000), 5.5)

        or_models = parse_openrouter_models(SAMPLE_OPENROUTER)
        self.assertEqual(len(or_models), 3)
        ds = or_models[0]
        self.assertEqual(ds["inputCostPer1mUsd"], 0.28)
        self.assertEqual(ds["outputCostPer1mUsd"], 0.88)
        self.assertEqual(ds["cacheReadCostPer1mUsd"], 0.07)
        self.assertTrue(ds["supportsTools"])
        self.assertTrue(ds["isOpenWeight"])

        ll_models = parse_litellm_models(SAMPLE_LITELLM)
        self.assertEqual(len(ll_models), 2)
        gpt4o = [m for m in ll_models if m["modelId"] == "gpt-4o"][0]
        self.assertEqual(gpt4o["deprecationDate"], "2027-01-14")
        self.assertEqual(gpt4o["successorModel"], "gpt-6-luna")
        self.assertEqual(gpt4o["batchInputCostPer1mUsd"], 1.25)

    def test_advisor_and_deprecations_modes(self) -> None:
        http = FakeHttpClient(
            {
                OPENROUTER_MODELS_URL: HttpResponse(
                    url=OPENROUTER_MODELS_URL, status_code=200, text=json.dumps(SAMPLE_OPENROUTER)
                ),
                LITELLM_PRICES_URL: HttpResponse(
                    url=LITELLM_PRICES_URL, status_code=200, text=json.dumps(SAMPLE_LITELLM)
                ),
            }
        )

        # Advisor: vision + tools + >=100k context -> Gemini 2.5 Pro ($3.4375 blended) beats gpt-4o ($4.375 blended)
        recs = asyncio.run(
            run_llm_pricing_query(
                http,
                LlmPricingConfig(
                    mode="model_advisor",
                    sources=["openrouter", "litellm"],
                    min_context_window=100_000,
                    require_tools=True,
                    require_vision=True,
                ),
            )
        )
        self.assertEqual(len(recs), 2)
        self.assertEqual(recs[0]["modelId"], "google/gemini-2.5-pro")
        self.assertEqual(recs[0]["advisorRank"], 1)
        self.assertEqual(recs[1]["modelId"], "gpt-4o")

        # Open-weight filter excludes closed models and excludes $0 free tier
        ow = asyncio.run(
            run_llm_pricing_query(
                http,
                LlmPricingConfig(mode="model_advisor", open_weight_only=True, exclude_free_tiers=True),
            )
        )
        self.assertEqual(len(ow), 1)
        self.assertEqual(ow[0]["modelId"], "deepseek/deepseek-chat-v3")

        # Deprecations mode returns gpt-4o sunset alert
        deps = asyncio.run(run_llm_pricing_query(http, LlmPricingConfig(mode="deprecations")))
        self.assertEqual(len(deps), 1)
        self.assertEqual(deps[0]["deprecationDate"], "2027-01-14")


if __name__ == "__main__":
    unittest.main()
