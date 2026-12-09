# EU Safety Gate (RAPEX) + US CPSC & FDA Product Recalls Monitor (MCP)

Monitor **all non-food EU Safety Gate (RAPEX) product alerts** alongside **US openFDA (Devices, Food, Drugs)** and **US CPSC** recalls in a single normalized JSON/CSV feed—or run instant **0–100 product compliance pre-checks** via **Apify MCP** for AI Agents, Amazon/Shopify/Temu sellers, importers, and EU GPSR compliance teams.

---

## Why Use This Actor?

Most scrapers only cover vehicle recalls or a single country portal. Under the **EU General Product Safety Regulation (GPSR)**, cross-border sellers, sourcing agencies, and marketplace compliance teams need **all non-food consumer categories** across both Europe and the United States in one clean schema:

- **All Official Public Government Feeds (Zero Browser / Zero Proxy Cost)**:
  - **EU Safety Gate (European Commission)**: Direct official Friday weekly XML feeds covering **Toys, Electrical Appliances, Cosmetics, Childcare, Textiles, Lighting, Kitchen, Chemical Products**, and more—with an optional `excludeMotorVehicles: true` toggle tailored for e-commerce sellers.
  - **US openFDA Enforcement API**: Medical Devices, Food & Supplements, and Drugs/OTC recalls with Class I/II/III severity and GTIN extraction.
  - **US CPSC SaferProducts API**: Consumer product safety recalls, hazards, UPCs, and remedies (with automatic resilience against upstream CPSC maintenance stubs).
- **Automatic Cited-Regulation Extraction**: Automatically detects violated EU/US standards mentioned in recall text (`EU Toy Safety Directive / EN 71`, `EU Low Voltage Directive / EN 62368`, `EU RoHS 2`, `EU REACH`, `EU Cosmetic Products Regulation`, `EU GPSR`, `EU POP Regulation`, `US FDA cGMP`, `US CPSC / CPSIA`).
- **Dual Modes (`feed` & `compliance_check`)**:
  - **`feed` Mode**: Returns normalized individual recall records sorted by publication date and severity—ideal for weekly scheduled monitoring into Slack, Feishu, Notion, Airtable, or n8n.
  - **`compliance_check` Mode (MCP Native)**: Pass product terms (e.g., `["USB-C charger", "silicone teether", "LED mask"]`) to get one consolidated **0–100 regulatory risk report** per product with match counts, top hazard types, violated directives, and sample official URLs.

---

## Input Examples

### 1. Weekly E-Commerce Regulatory Feed (`mode: "feed"`)
```json
{
  "mode": "feed",
  "sources": ["eu_safety_gate", "us_fda_device", "us_fda_food", "us_cpsc"],
  "keywords": ["charger", "toy", "cosmetic"],
  "excludeMotorVehicles": true,
  "euWeeksBack": 4,
  "maxResults": 60
}
```

### 2. MCP Product Pre-Check (`mode: "compliance_check"`)
```json
{
  "mode": "compliance_check",
  "sources": ["eu_safety_gate", "us_fda_device", "us_cpsc"],
  "keywords": ["USB charger", "plush toy", "hand soap"],
  "excludeMotorVehicles": true,
  "euWeeksBack": 8
}
```

---

## Output Example (Normalized Feed Item)

```json
{
  "recordType": "recall_alert",
  "source": "EU_SAFETY_GATE",
  "jurisdiction": "EU",
  "alertId": "SR/03545/26",
  "publishedDate": "2026-12-02",
  "severity": "Critical",
  "category": "Cosmetics",
  "productName": "Hand soap — LAVAMANI MELON JUICE",
  "brand": null,
  "modelOrCode": "1876 / Batch: 211024SMMEL",
  "countryOfOrigin": "Italy",
  "notifyingCountry": "Slovakia",
  "riskType": "Microbiological",
  "violatedRegulations": ["EU Cosmetic Products Regulation"],
  "violatedRegulationsCsv": "EU Cosmetic Products Regulation",
  "officialUrl": "https://ec.europa.eu/safety-gate-alerts/screen/webReport/alertDetail/10119468",
  "imageUrlPrimary": "https://ec.europa.eu/safety-gate-alerts/public/api/notification/image/11246213",
  "complianceRiskScore": 85,
  "summaryLine": "[EU_SAFETY_GATE] Critical (85/100) | Cosmetics | Hand soap — LAVAMANI MELON JUICE | Risk: Microbiological | Date: 2026-12-02"
}
```

---

## Pricing & AI Agent (MCP) Usage

- **Pay-Per-Event**: `$0.005` per emitted safety record or compliance check report (**`$5.00 / 1,000 records`**) via the `safety-record` event, with **no start fee**.
- **Lightweight Cloud Footprint**: Runs in 256 MB RAM with pure async HTTP/2 + XML/JSON parsing.
- **MCP Prompt Example**: *"Check EU Safety Gate and US FDA/CPSC compliance risks for `USB-C fast charger` and `silicone baby toy` using `eu-us-product-safety-recalls` in `compliance_check` mode and summarize the top directives we must certify against."*
