# EMA EU Medicines, Shortages, Orphan Drugs & Safety Alerts (MCP)

Query **4 official European Medicines Agency (EMA) JSON databases updated twice daily** in one normalized JSON/CSV feed—or generate a **1-call MCP Drug Regulatory Dossier** for pharma consultants, biotech investors, supply-chain teams, and healthcare AI Agents.

---

## Official EMA Datasets Covered (Updated Twice Daily)

1. **Medicine Supply Shortages** (`shortages`): Active & resolved EU shortages, affected forms/strengths, availability of alternatives, start dates, and expected resolution windows.
2. **Centrally Authorised Medicines / EPAR** (`medicines`): 2,700+ human and veterinary medicines with EMA product numbers, INN active substances, ATC codes, therapeutic areas, indications, and authorization status.
3. **Orphan Drug Designations** (`orphan_designations`): 3,300+ EU orphan designations (`EU/3/...`), intended rare-disease indications, designation dates, and status (`Positive`, `Withdrawn`, etc.).
4. **DHPC Safety Communications** (`dhpc_safety`): Direct Healthcare Professional Communications covering quality defects, new safety warnings, and regulatory actions.

---

## Input Examples

### 1. Active EU Medicine Shortages & DHPC Safety Monitor (`mode: "feed"`)
```json
{
  "mode": "feed",
  "datasets": ["shortages", "dhpc_safety"],
  "keywords": [],
  "onlyActiveShortages": true,
  "maxResults": 80
}
```

### 2. MCP 1-Call Drug Regulatory Dossier (`mode: "drug_dossier"`)
```json
{
  "mode": "drug_dossier",
  "datasets": ["shortages", "medicines", "orphan_designations", "dhpc_safety"],
  "keywords": ["ustekinumab", "doxorubicin", "olipudase"]
}
```

---

## Pricing & Cost Efficiency

- **Pay-Per-Event**: `$0.006` per emitted EMA record or drug dossier (**`$6.00 / 1,000 records`**) via the `ema-record` event, with **no start fee**.
- **Official EU Open Data**: Pure async HTTP/2 JSON downloads inside 256 MB RAM—**zero headless browsers, zero proxies, zero anti-bot friction**.
