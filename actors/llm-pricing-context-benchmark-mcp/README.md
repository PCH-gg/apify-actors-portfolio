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

## Sample Output (`model_advisor`)

```json
{
  "recordType": "mcp_model_recommendation",
  "advisorRank": 1,
  "source": "openrouter",
  "provider": "deepseek",
  "modelId": "deepseek/deepseek-v4.1-flash-1017:batch",
  "contextWindow": 1048576,
  "inputCostPer1mUsd": 0.035,
  "outputCostPer1mUsd": 0.149,
  "blendedCostPer1mUsd": 0.0635,
  "estimatedWorkloadCostUsd": 0.0797,
  "supportsTools": true,
  "supportsStructuredOutputs": true,
  "supportsVision": true,
  "supportsReasoning": true,
  "isOpenWeight": true,
  "capabilitiesCsv": "tools, structured_outputs, vision, reasoning, open_weight",
  "summaryLine": "#1 [OpenRouter] deepseek/deepseek-v4.1-flash-1017:batch | $0.035/$0.149 per 1M | 1048k ctx | Est Workload: $0.0797"
}
```

## Pricing & Efficiency

- **Pay-per-event**: Charged only per normalized model record emitted (`llm-model-record`) — **$0.004/record ($4.00 per 1,000 models)** with zero start fee.
- **Ultra-fast**: Pure official JSON ingestion, typically finishes in **2–4 seconds** on 256 MB RAM.

## FAQ

- **How is `blendedCostPer1mUsd` calculated?** Standard 3:1 input-to-output weighted average `(3 * input + output) / 4`, matching industry benchmarks.
- **Does it track upcoming model retirements?** Yes — set `mode: "deprecations"` to monitor official `deprecationDate` and `successorModel` entries across OpenAI, Anthropic, Google, and Azure.
