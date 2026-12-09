# US HTSUS Tariff Schedule & Trade Duty Intelligence (MCP)

Query the **official U.S. International Trade Commission (USITC) Harmonized Tariff Schedule (HTSUS)** and **U.S. Federal Register Trade Actions (Section 301, Section 232, AD/CVD)** in one fast, zero-browser JSON/CSV feed—built for importers, customs brokers, cross-border e-commerce ERPs, and AI Agents via **Apify MCP**.

---

## Why This Actor Beats Raw HTS Scrapers

In the official HTSUS table, 10-digit statistical reporting suffixes (e.g., `8507.60.00.10`) leave their duty rate columns **blank** because duty rates live on their parent 8-digit heading (`8507.60.00`). Raw scrapers return empty strings.

This Actor automatically:
- **Resolves HTS Parent Hierarchy & Inherits Effective Duty Rates**: Populates `effectiveGeneralRate`, `effectiveSpecialRates`, `effectiveColumn2Rate`, and `parentBreadcrumb` directly onto every 10-digit tariff line.
- **Extracts Numeric Ad Valorem % & Decodes FTA Programs**: Parses `3.4%` → `3.4`, `Free` → `0.0`, and maps Special Duty program codes (`S` = USMCA, `KR` = Korea, `AU` = Australia, `SG` = Singapore, `IL` = Israel, `A` = GSP, etc.).
- **Flags Chapter 99 / Section 301 / Additional Tariff Footnotes**: Extracts `9903.xx.xx` references from official HTS footnotes and pairs them with live **Federal Register** USTR Section 301, Commerce ITA AD/CVD, and Presidential Proclamation tariff notices.
- **100% Official U.S. Government JSON APIs**: Direct access to `hts.usitc.gov` and `federalregister.gov` with **zero browser overhead, zero proxies, and 256 MB RAM footprint**.

---

## Input Examples

### 1. HTS Code & Duty Lookup (`mode: "hts_lookup"`)
```json
{
  "mode": "hts_lookup",
  "queries": ["8507.60", "8471.30"],
  "includeRelatedTradeNotices": true,
  "onlyTenDigitCodes": false,
  "maxResultsPerQuery": 25
}
```

### 2. Federal Register Tariff & Section 301 Monitor (`mode: "tariff_alerts"`)
```json
{
  "mode": "tariff_alerts",
  "queries": ["section 301 tariff", "antidumping duty lithium"],
  "dateFrom": "2026-01-01",
  "maxResultsPerQuery": 20
}
```

---

## Pricing & MCP Integration

- **Pay-Per-Event**: `$0.006` per emitted HTS tariff line or trade alert record (**`$6.00 / 1,000 records`**) via the `tariff-record` event, with **no start fee**.
- **MCP Prompt Example**: *"Look up US HTSUS tariff rates, USMCA eligibility, and Section 301 notices for `8507.60` lithium-ion batteries using `us-hts-tariff-duty-intelligence`."*
