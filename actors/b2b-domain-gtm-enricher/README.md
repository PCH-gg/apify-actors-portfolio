# B2B Domain GTM & Buying-Intent Enricher (10-in-1)

Enrich any list of B2B company domains, URLs, or work emails across **10 high-intent commercial signals in a single fast HTTP/2 + DNS pass**—without headless browsers, login cookies, or expensive residential proxies.

Designed natively for **Clay**, **n8n**, **Make**, **HubSpot/Salesforce enrichment pipelines**, and **AI Agents via Apify MCP**.

---

## Why Use This Actor Instead of Chaining 5 Separate Scrapers?

Traditional GTM enrichment workflows chain separate tools for website checks, ATS hiring counts, SOC 2 Trust Centers, DNS email security, and tech stack detection. This Actor combines all 10 signals into **one flat, spreadsheet-ready row per domain** inside a lightweight 256 MB container:

1. **Reachability & Metadata**: HTTP status, redirect domain, HTTPS check, latency, page title, meta description, language.
2. **Pricing & GTM Motion**: Auto-discovers `/pricing`, detects free tier/trial, self-serve signup, and enterprise sales CTAs, and classifies GTM motion (`PLG`, `Sales-Led`, `Hybrid PLG+Sales`).
3. **Live ATS Hiring Velocity**: Queries public JSON APIs for **Greenhouse, Lever, Ashby, and Workable** (plus link detection for Workday, BambooHR, SmartRecruiters, Rippling) to return live `openJobCount`, `engineeringJobCount`, and `salesGtmJobCount`.
4. **Trust Center & SOC 2 Readiness**: Detects **Vanta, Drata, SafeBase, Secureframe, Sprinto, Whistic, Conveyor**, extracts public compliance badges (`SOC 2 Type II`, `ISO 27001`, `HIPAA`, `GDPR`, `PCI DSS`, `FedRAMP`), and verifies `/.well-known/security.txt`.
5. **DNS Email Posture & Hidden Internal SaaS Stack**: Queries `MX`, `SPF`, and `_dmarc` TXT records to identify email provider (`Google Workspace`, `Microsoft 365`, `Proofpoint`, `Mimecast`) **and uncovers 25+ hidden internal SaaS tools** (OpenAI, Anthropic, Atlassian, Slack, Notion, Stripe, HubSpot, Salesforce, DocuSign, Figma, Zoom, SendGrid) from public DNS verification records.
6. **Web Tech, Payment & CRM Stack**: Fingerprints payment gateways (`Stripe`, `Paddle`, `Chargebee`), CRMs/support (`HubSpot`, `Intercom`, `Zendesk`), analytics (`Segment`, `PostHog`, `Amplitude`), CMS/frameworks (`Next.js`, `Webflow`, `Shopify`), and CDNs.
7. **AI Search Readiness**: Checks `/llms.txt`, `robots.txt` policies for `GPTBot`, `ClaudeBot`, and `PerplexityBot`, and extracts JSON-LD schema types.
8. **Site Freshness Pulse**: Parses `/sitemap.xml` `<lastmod>` timestamps and changelog links to separate active companies (`Active (<30d)`) from dormant/dead domains.
9. **Public Commercial Contacts & Socials**: Extracts strictly role-based corporate emails (`sales@`, `hello@`, `support@`, `security@`) and official LinkedIn, X/Twitter, GitHub, YouTube, and Discord links.
10. **Deterministic 0–100 ICP Score & Tier**: Explainable breakdown (`reachabilityScore`, `growthSignalScore`, `enterpriseReadinessScore`, `gtmMaturityScore`) plus a 1-line `signalSummary` ready for AI agent prompts or Clay filters.

---

## Input Example

Accepts bare domains, full URLs, or work email addresses—automatically normalized and deduplicated:

```json
{
  "domains": [
    "stripe.com",
    "https://linear.app/pricing",
    "hello@vercel.com"
  ],
  "checkAtsJobs": true,
  "checkTrustCenter": true,
  "checkAiReadiness": true,
  "checkSitemapFreshness": true,
  "maxConcurrency": 10,
  "requestTimeoutSecs": 10
}
```

---

## Output Example (Flat JSON / Clay / CSV Ready)

```json
{
  "domain": "stripe.com",
  "apexDomain": "stripe.com",
  "isReachable": true,
  "httpStatus": 200,
  "finalUrl": "https://stripe.com/",
  "gtmMotion": "Hybrid PLG+Sales",
  "hasPricingPage": true,
  "pricingUrl": "https://stripe.com/pricing",
  "atsProvider": "Greenhouse",
  "openJobCount": 42,
  "engineeringJobCount": 24,
  "salesGtmJobCount": 11,
  "isActivelyHiring": true,
  "hiringVelocitySignal": "High (20+)",
  "hasTrustCenter": true,
  "trustCenterPlatform": "Vanta",
  "complianceBadges": ["SOC 2 Type II", "ISO 27001", "PCI DSS"],
  "complianceBadgesCsv": "SOC 2 Type II, ISO 27001, PCI DSS",
  "hasSecurityTxt": true,
  "emailProvider": "Google Workspace",
  "hasSpf": true,
  "hasDmarc": true,
  "dmarcPolicy": "reject",
  "emailSecurityScore": 100,
  "dnsHiddenSaasStack": ["OpenAI", "Atlassian", "Slack", "Salesforce"],
  "dnsHiddenSaasStackCsv": "OpenAI, Atlassian, Slack, Salesforce",
  "techStackCsv": "Stripe, Segment, Cloudflare",
  "paymentProvidersCsv": "Stripe",
  "hasLlmsTxt": true,
  "robotsAllowsGptBot": true,
  "activityStatus": "Active (<30d)",
  "latestContentUpdateDate": "2026-12-01",
  "publicBusinessEmailsCsv": "sales@stripe.com",
  "linkedinCompanyUrl": "https://www.linkedin.com/company/stripe",
  "icpScore": 95,
  "icpTier": "Tier 1 - Hot Enterprise/Growth",
  "signalSummary": "ICP 95/100 (Tier 1) | GTM: Hybrid PLG+Sales | Hiring: 42 roles via Greenhouse | Trust: Vanta (SOC 2 Type II, ISO 27001, PCI DSS) | Mail: Google Workspace | DNS Stack: OpenAI, Atlassian, Slack, Salesforce | llms.txt ready"
}
```

---

## Pricing & Cost Efficiency

- **Transparent Pay-Per-Event (PPE)**: Only `$0.0075` per enriched domain (**`$7.50 / 1,000 domains`**) via the `domain-enriched` event.
- **Ultra-Low Platform Footprint**: Pure async HTTP/2 + DNS runs inside 256 MB RAM with **zero browser overhead and zero residential proxy fees**, finishing 100 domains in seconds.
- **Budget Safe**: Automatically stops cleanly when your Apify `maxTotalChargeUsd` spending cap is reached.

---

## Using With AI Agents (Apify MCP)

This Actor works out-of-the-box with Claude Desktop, Cursor, n8n AI Agents, and any MCP client connected to `https://mcp.apify.com`:

- **Prompt example**: *"Enrich `linear.app`, `posthog.com`, and `resend.com` with B2B Domain GTM Enricher, rank them by ICP score, and summarize which ones are hiring sales roles and have SOC 2."*

## Compliance & Privacy

This Actor accesses **strictly public web pages, public DNS records, and public ATS job feeds**. It intentionally filters email extraction to corporate role addresses (`sales@`, `hello@`, `support@`, etc.) and excludes personal PII.
