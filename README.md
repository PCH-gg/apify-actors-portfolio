# Apify Actors Portfolio (Automated Micro-Data & MCP Tools)

A lightweight, high-margin monorepo of zero-browser, zero-residential-proxy Apify Actors and MCP-ready B2B/regulatory data tools with automated CI/CD, cloud testing, and daily smoke monitoring.

## Portfolio Roster

| # | Actor Directory | Apify Store Name | Status | Pricing Target (PPE) | Core Architecture |
| :-: | :--- | :--- | :---: | :--- | :--- |
| 1 | `actors/b2b-domain-gtm-enricher` | `pch-gg/b2b-domain-gtm-enricher` | Live & Monetized | `$7.50 / 1,000 domains` (`domain-enriched`) | Pure async HTTP/2 + DNS (256 MB RAM) |
| 2 | `actors/cross-border-product-safety-mcp` | `pch-gg/eu-us-product-safety-recalls` | Deployed & Verified | `$5.00 / 1,000 records` (`safety-record`) | Official EU Safety Gate XML + openFDA + CPSC APIs |
| 3 | `actors/us-hts-tariff-duty-intelligence` | `pch-gg/us-hts-tariff-duty-intelligence` | Deployed & Verified | `$6.00 / 1,000 records` (`tariff-record`) | Official USITC HTSUS + Federal Register JSON APIs |
| 4 | `actors/ema-eu-pharma-intelligence` | `pch-gg/ema-eu-pharma-intelligence` | Deployed & Verified | `$6.00 / 1,000 records` (`ema-record`) | Official EMA Twice-Daily JSON Feeds (4 databases) |

## Automated Pipeline Overview

- **CI & Auto-Deploy (`.github/workflows/ci-deploy.yml`)**: Runs unit tests and JSON schema validation on every PR/push, then automatically deploys changed Actors to Apify Cloud via `apify/push-actor-action` on pushes to `main`.
- **Daily Smoke Monitor (`.github/workflows/daily-smoke-check.yml`)**: Runs lightweight daily health checks against deployed Actors on Apify Cloud (`< $0.001/run`) and automatically opens a GitHub Issue + optional webhook notification if any Actor fails or experiences schema drift.

## One-Time Setup Checklist

1. Create a GitHub repository and push this monorepo to `main`.
2. In GitHub `Settings → Secrets and variables → Actions`, add:
   - `APIFY_TOKEN` (Required): Your Apify Personal API Token.
   - `ALERT_WEBHOOK_URL` (Optional): Feishu / DingTalk / Slack / Discord webhook URL for failure or weekly metric digests.
3. After the first auto-deploy succeeds, open Apify Console → your Actor → **Monetization** → enable **Pay-per-event** and register event `domain-enriched` at `$0.0075` (`$7.50 / 1,000 domains`).
