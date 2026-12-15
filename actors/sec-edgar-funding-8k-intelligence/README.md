# US SEC EDGAR Startup Funding (Form D) & 8-K Material Events (MCP)

Monitor **freshly funded US startups & private companies (SEC Form D)** and **public company material corporate events (SEC Form 8-K)** directly from official **US SEC EDGAR** JSON & XML APIs — with zero browser overhead, zero proxies, and zero personal PII.

Built for **B2B Sales/RevOps teams** (Clay / n8n lead pipelines targeting freshly funded companies), **VC & PE deal-sourcing**, **financial researchers**, and **MCP AI Agents**.

## Two Modes

1. **`form_d_funding` — Freshly Funded US Startups & Private Rounds**
   - Queries official SEC EDGAR EFTS + parses each filing's structured `primary_doc.xml`.
   - Extracts exact **`totalOfferingAmountUsd`**, **`totalAmountSoldUsd`**, **`totalRemainingUsd`**, **`industryGroup`**, **`revenueRange`**, **`yearOfInc`**, **`state`**, **`securitiesOffered`** (Equity/Debt/Convertible), and **`signalScore`** (0–100).
   - **Smart Startup vs. Fund Filter (`excludeInvestmentFunds: true`)**: Automatically strips out hedge funds, real-estate SPVs, and pooled investment vehicles so B2B sales & VC workflows receive only operating companies that just raised capital.
2. **`sec_8k_events` — Decoded Form 8-K Material Events**
   - Maps CIKs to stock tickers via official SEC `company_tickers.json`.
   - Decodes all official SEC 8-K item codes (`1.05` Cybersecurity Incident, `2.01` M&A, `2.02` Earnings, `2.05` Layoffs/Restructuring, `4.02` Financial Restatement, `5.02` CEO/CFO/Director Changes, `1.01` Material Agreements).

## Use with MCP (Claude Desktop / Cursor / OpenAI Agents)

```json
{
  "mcpServers": {
    "sec-edgar-intelligence": {
      "url": "https://mcp.apify.com/?actors=pch-gg/sec-edgar-funding-8k-intelligence"
    }
  }
}
```

## Sample Output (`form_d_funding`)

```json
{
  "recordType": "sec_form_d_funding",
  "formType": "D",
  "filingDate": "2026-12-09",
  "entityName": "Nameplate Inc.",
  "entityType": "Corporation",
  "jurisdictionOfInc": "DELAWARE",
  "yearOfInc": 2026,
  "businessLocation": "ANAHEIM, CA",
  "state": "CA",
  "industryGroup": "Manufacturing",
  "isInvestmentFund": false,
  "totalOfferingAmountUsd": 7465000,
  "totalAmountSoldUsd": 7265000,
  "totalInvestorsCount": 5,
  "eventTagsCsv": "Operating Startup, New Round, Young Company (<5y)",
  "signalScore": 80,
  "officialFilingUrl": "https://www.sec.gov/Archives/edgar/data/2168775/000216877526000001/0002168775-26-000001-index.htm"
}
```

## Pricing & Compliance

- **Pay-per-event**: Charged only per enriched SEC filing emitted (`sec-filing-record`) — **$0.008/filing ($8.00 per 1,000 filings)** with zero start fee.
- **100% Official Public SEC Data**: Uses SEC fair-access compliant requests and outputs strictly company-level corporate filing metadata (zero personal street addresses or phone numbers).

## FAQ

- **How does `excludeInvestmentFunds` work?** Raw SEC Form D filings are ~70% hedge funds, SPVs, and real-estate LLCs. Setting `excludeInvestmentFunds: true` filters out pooled investment vehicles and Investing-group issuers so B2B sales and VC pipelines receive operating startups.
- **Which Form 8-K item codes are decoded?** All major SEC items including `1.01` (Material Agreement), `1.05` (Cybersecurity Incident), `2.01` (M&A), `2.02` (Earnings), `2.05` (Restructuring/Layoffs), `4.02` (Restatement Risk), and `5.02` (CEO/CFO/Director Change).
