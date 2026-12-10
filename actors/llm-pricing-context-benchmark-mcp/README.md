# AI & LLM Model Pricing, Context & Routing Intelligence (MCP)

Compare live API pricing (**USD per 1M input, output, prompt-cache, and batch tokens**), context windows, modalities, reasoning/tools/JSON-schema capabilities, and **official deprecation dates** across **450+ OpenRouter models** and **7,000+ LiteLLM provider entries** (OpenAI, Anthropic, Google Gemini/Vertex, DeepSeek, Meta Llama, Mistral, Qwen, xAI, AWS Bedrock).

Built with **zero browser overhead and zero proxies** for AI engineers, FinOps dashboards, n8n automations, and **MCP AI Agents**.

## Key Modes

1. **`model_advisor` (MCP 1-Call Model Router & Cost Estimator)**
   - Specify strict requirements (`minContextWindow`, `requireTools`, `requireStructuredOutputs`, `requireVision`, `requireReasoning`, `openWeightOnly`, `maxBlendedCostPer1mUsd`) plus your expected `estimatedInputTokens` and `estimatedOutputTokens`.
   - Returns ranked best-value production models sorted by 3:1 blended cost (`blendedCostPer1mUsd`) with exact **`estimatedWorkloadCostUsd`**.
2. **`catalog` (Full Normalized Pricing Feed)**
   - Pull normalized pricing and capabilities across OpenRouter and LiteLLM for spreadsheets, BI dashboards, or routing tables.
3. **`deprecations` (Official LLM Sunset Monitor)**
   - Track upcoming official `deprecationDate` alerts and `successorModel` recommendations before production pipelines break.

## Use with MCP (Claude Desktop / Cursor / OpenAI Agents)

Connect directly via Apify's hosted MCP server:

```json
{
  "mcpServers": {
    "llm-pricing-advisor": {
      "url": "https://mcp.apify.com/?actors=pch-gg/llm-pricing-context-benchmark-mcp"
    }
  }
}
```

## Pricing & Efficiency

- **Pay-per-event**: Charged only per normalized model record emitted (`llm-model-record`).
- **Ultra-fast**: Pure official JSON ingestion, typically finishes in **2–4 seconds** on 256 MB RAM.
