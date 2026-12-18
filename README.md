# Zero-Browser MCP Data & B2B / Regulatory Intelligence Suite (Apify + n8n)

Fast, high-signal **Apify Store Actors**, **Model Context Protocol (MCP) tools**, and **free n8n workflow templates** powered strictly by official public APIs, XML/JSON regulatory feeds, and lightweight HTTP/DNS signals.

- **Zero headless browsers & zero proxies** — runs in 2–5 seconds on 256 MB RAM.
- **MCP-native** — plug straight into Claude Desktop, Cursor, Windsurf, or OpenAI Agents via `https://mcp.apify.com/`.
- **Pay-per-event pricing** — zero monthly subscriptions, zero start fees; pay only per structured record returned.
- **Daily automated verification** — monitored every day via GitHub Actions against live upstream feeds.

---

## Live Apify Store & MCP Tools

| # | Tool / Apify Store Link | Primary Buyers & Use Cases | Official Data Sources | Pricing (PPE) | Free n8n Template |
| :-: | :--- | :--- | :--- | :--- | :--- |
| 1 | **[B2B Domain GTM & Buying-Intent Enricher](https://apify.com/pch-gg/b2b-domain-gtm-enricher)** | RevOps, Sales, Clay & n8n lead scoring (ATS jobs, Trust Center SOC 2, DNS SaaS stack, `llms.txt`) | Live HTTP/2 + DNS TXT/MX + Greenhouse/Lever/Ashby APIs | `$7.50 / 1,000 domains` | [Clay/Slack Lead Pipeline](templates/n8n/b2b-domain-gtm-enricher-clay-slack.json) |
| 2 | **[EU Safety Gate + US CPSC & FDA Product Recalls](https://apify.com/pch-gg/eu-us-product-safety-recalls)** | Cross-border e-commerce (Amazon/Temu/Shopify), product compliance pre-checks | Official EU Safety Gate XML + openFDA + US CPSC APIs | `$5.00 / 1,000 records` | [Weekly Recall Alert](templates/n8n/eu-us-product-safety-recall-alert.json) |
| 3 | **[US HTSUS Tariff Schedule & Trade Duty Intelligence](https://apify.com/pch-gg/us-hts-tariff-duty-intelligence)** | Customs brokers, importers, ERP landed-cost calculators, Section 301/232 alerts | Official USITC HTSUS API + US Federal Register Trade API | `$6.00 / 1,000 records` | [Section 301 Tariff Alert](templates/n8n/us-hts-tariff-section301-alert.json) |
| 4 | **[EMA EU Medicines, Shortages, Orphan Drugs & Safety](https://apify.com/pch-gg/ema-eu-pharma-intelligence)** | Pharma regulatory affairs, supply-chain teams, biotech analysts | Official European Medicines Agency (EMA) 4x JSON feeds | `$6.00 / 1,000 records` | [EMA Shortage & DHPC Alert](templates/n8n/ema-eu-shortage-safety-alert.json) |
| 5 | **[AI & LLM Model Pricing, Context & Routing Intelligence](https://apify.com/pch-gg/llm-pricing-context-benchmark-mcp)** | AI engineers, FinOps, dynamic LLM routers, model deprecation alerts | Live OpenRouter Models API + LiteLLM Official Cost Registry | `$4.00 / 1,000 models` | [LLM Deprecation Digest](templates/n8n/llm-pricing-deprecation-slack-alert.json) |
| 6 | **[US SEC EDGAR Startup Funding (Form D) & 8-K Events](https://apify.com/pch-gg/sec-edgar-funding-8k-intelligence)** | B2B outbound (freshly funded startups), VC sourcing, M&A/cyber/CEO 8-K monitoring | Official US SEC EDGAR EFTS JSON + Form D XML + Tickers API | `$8.00 / 1,000 filings` | [Daily Funded Startup Leads](templates/n8n/sec-form-d-startup-funding-gtm-pipeline.json) |

---

## Quick Start with MCP (Claude Desktop / Cursor / OpenAI Agents)

Add any subset (or all 6) directly through Apify's hosted MCP endpoint:

```json
{
  "mcpServers": {
    "pch-data-intelligence": {
      "url": "https://mcp.apify.com/?actors=pch-gg/b2b-domain-gtm-enricher,pch-gg/eu-us-product-safety-recalls,pch-gg/us-hts-tariff-duty-intelligence,pch-gg/ema-eu-pharma-intelligence,pch-gg/llm-pricing-context-benchmark-mcp,pch-gg/sec-edgar-funding-8k-intelligence"
    }
  }
}
```

---

## Quick Start with n8n (Free Importable Workflows)

- **Featured 13-Node Production Pipeline**: [`sec-form-d-b2b-gtm-ai-outreach-pipeline.json`](templates/n8n/sec-form-d-b2b-gtm-ai-outreach-pipeline.json) — Chains **SEC Form D Startup Funding** + **Google Sheets Deduplication** + **10-in-1 B2B Domain GTM Enrichment** + **Tiered Switch Routing** + **OpenAI Personalized Outreach Draft** + **Slack Hot-Lead Alerts & CRM Logging**.
- **6 Single-Purpose Starter Workflows**: Browse all ready-to-import JSON files in [`templates/n8n/`](templates/n8n/).

1. Download any JSON file from [`templates/n8n/`](templates/n8n/).
2. In n8n, open **Workflows → Import from File**.
3. Add one **HTTP Header Auth** credential (`Authorization: Bearer <YOUR_APIFY_TOKEN>`), plus your Slack / Google Sheets / OpenAI credentials where applicable.
4. Click **Test Workflow**, then activate the schedule.

---

## MCP Client Config & Registry

- One-click client config file: [`mcp-servers-config.json`](mcp-servers-config.json)
- Official MCP Registry metadata: [`server.json`](server.json)
- Hosted Remote MCP URL: `https://mcp.apify.com/?actors=pch-gg/b2b-domain-gtm-enricher,pch-gg/eu-us-product-safety-recalls,pch-gg/us-hts-tariff-duty-intelligence,pch-gg/ema-eu-pharma-intelligence,pch-gg/llm-pricing-context-benchmark-mcp,pch-gg/sec-edgar-funding-8k-intelligence`

---

## Engineering & Reliability

- **Strict Schema Validation (`scripts/validate_portfolio.py`)**: Verifies all Actor manifests, input/output/dataset JSON schemas, and n8n templates on every commit.
- **Automated CI/CD (`.github/workflows/ci-deploy.yml`)**: Runs offline unit tests across all Actors and deploys updates automatically to Apify Cloud.
- **Daily Live Smoke Monitoring (`.github/workflows/daily-smoke-check.yml`)**: Executes live cloud smoke checks across all 6 Actors daily and opens an automatic issue on any upstream schema drift.
