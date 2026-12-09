"""Parsers and compliance risk scoring for EU Safety Gate, US openFDA, and US CPSC."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from collections import Counter
from datetime import datetime
from typing import Any

REGULATION_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("EU GPSR / General Product Safety", re.compile(r"General Product Safety|GPSR", re.I)),
    ("EU Toy Safety Directive", re.compile(r"Toy Safety Directive|EN\s*71\b", re.I)),
    ("EU Low Voltage Directive (LVD)", re.compile(r"Low Voltage Directive|EN\s*62368|EN\s*60335|EN\s*60598", re.I)),
    ("EU RoHS 2 Directive", re.compile(r"\bRoHS\b|Restriction of Hazardous Substances", re.I)),
    ("EU REACH Regulation", re.compile(r"\bREACH\b", re.I)),
    ("EU POP Regulation", re.compile(r"\bPOP\s+Regulation|Persistent Organic Pollutants", re.I)),
    ("EU Cosmetic Products Regulation", re.compile(r"Cosmetic Products Regulation", re.I)),
    ("EU EMC Directive", re.compile(r"Electromagnetic Compatibility|\bEMC\s+Directive", re.I)),
    ("EU Radio Equipment Directive (RED)", re.compile(r"Radio Equipment Directive", re.I)),
    ("EU PPE Regulation", re.compile(r"Personal Protective Equipment|\bPPE\s+Regulation", re.I)),
    ("EU Machinery Directive", re.compile(r"Machinery Directive", re.I)),
    ("EU Battery Regulation", re.compile(r"Battery Regulation|Batteries Directive", re.I)),
    ("US FDA cGMP / FD&C Act", re.compile(r"\bCGMP\b|FD&C|21\s*CFR", re.I)),
    ("US CPSC / CPSIA", re.compile(r"\bCPSIA\b|ASTM\s*F963|16\s*CFR", re.I)),
]

HIGH_HAZARD_RE = re.compile(
    r"\b(fire|burn|electric shock|electrocution|choking|strangulation|suffocation|death|fatal|sepsis|lead|phthalate|cadmium|asbestos|explosion|lithium|overheat|toxic|salmonella|listeria)\b",
    re.I,
)

GTIN_RE = re.compile(r"\b(?:GTIN|UPC|EAN)[:#\s-]*([0-9]{8,14})\b", re.I)


def extract_regulations(text: str) -> list[str]:
    if not text:
        return []
    found: list[str] = []
    for label, pattern in REGULATION_PATTERNS:
        if pattern.search(text) and label not in found:
            found.append(label)
    return found


def _clean_text(val: str | None) -> str | None:
    if val is None:
        return None
    cleaned = " ".join(val.split()).strip()
    return cleaned or None


def _parse_eu_date(raw: str | None) -> str | None:
    if not raw:
        return None
    text = raw.strip()
    for fmt in ("%d-%m-%Y", "%d/%m/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(text, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return text[:10]


def _parse_fda_date(raw: str | None) -> str | None:
    if not raw:
        return None
    digits = re.sub(r"\D", "", raw)
    if len(digits) == 8:
        return f"{digits[:4]}-{digits[4:6]}-{digits[6:8]}"
    return raw.strip()[:10] or None


def score_alert(alert: dict[str, Any]) -> int:
    """Deterministic 0-100 regulatory severity score for a single product recall."""
    sev = alert.get("severity")
    score = 75 if sev == "Critical" else (55 if sev == "High" else 35)

    blob = " ".join(
        str(alert.get(k) or "")
        for k in ("riskType", "hazardDescription", "measuresOrRemedy")
    )
    hazard_hits = len(set(m.group(0).lower() for m in HIGH_HAZARD_RE.finditer(blob)))
    score += min(hazard_hits * 5, 15)

    if alert.get("onlineTrader"):
        score += 5
    if re.search(r"\b(ban|withdrawal|recall|seizure|destruction)\b", str(alert.get("measuresOrRemedy") or ""), re.I):
        score += 5

    return min(score, 100)


def _build_summary_line(alert: dict[str, Any]) -> str:
    parts = [
        f"[{alert['source']}]",
        f"{alert['severity']} ({alert['complianceRiskScore']}/100)",
        alert.get("category") or "General",
        alert.get("productName") or "Unnamed product",
    ]
    if alert.get("brand"):
        parts.append(f"Brand: {alert['brand']}")
    if alert.get("riskType"):
        parts.append(f"Risk: {alert['riskType']}")
    if alert.get("publishedDate"):
        parts.append(f"Date: {alert['publishedDate']}")
    return " | ".join(parts)


def parse_eu_weekly_list_xml(xml_text: str) -> list[dict[str, str]]:
    """Parse official EU Safety Gate weeklyReport XML index into newest-first list."""
    if not xml_text or "<weeklyReport" not in xml_text:
        return []
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return []

    reports: list[dict[str, str]] = []
    for node in root.findall(".//weeklyReport"):
        url = _clean_text(node.findtext("URL"))
        if not url:
            continue
        reports.append(
            {
                "reference": _clean_text(node.findtext("reference")) or "",
                "publicationDate": _parse_eu_date(node.findtext("publicationDate")) or "",
                "year": _clean_text(node.findtext("year")) or "",
                "week": _clean_text(node.findtext("week")) or "",
                "url": url,
            }
        )
    return reports


def parse_eu_weekly_detail_xml(xml_text: str) -> list[dict[str, Any]]:
    """Parse one EU Safety Gate weekly report XML into normalized recall alerts."""
    if not xml_text or "<notifications" not in xml_text:
        return []
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return []

    report_date = _parse_eu_date(root.findtext("report_date"))
    alerts: list[dict[str, Any]] = []

    for node in root.findall(".//notifications"):
        case_no = _clean_text(node.findtext("caseNumber"))
        if not case_no:
            continue

        pub_date = _parse_eu_date(node.findtext("publicationDate")) or report_date
        raw_level = _clean_text(node.findtext("level")) or "Other risk"
        severity = "Critical" if "serious" in raw_level.lower() else "High"

        category = _clean_text(node.findtext("category"))
        product = _clean_text(node.findtext("product"))
        name = _clean_text(node.findtext("name"))
        product_name = (
            f"{product} — {name}"
            if product and name and name.lower() not in product.lower()
            else (name or product)
        )
        brand = _clean_text(node.findtext("brand"))
        model = _clean_text(node.findtext("type_numberOfModel"))
        batch = _clean_text(node.findtext("batchNumber"))
        model_or_code = " / ".join(x for x in (model, f"Batch: {batch}" if batch else None) if x) or None
        barcode = _clean_text(node.findtext("barcode"))
        risk_type = _clean_text(node.findtext("riskType"))
        danger = _clean_text(node.findtext("danger"))
        measures = _clean_text(node.findtext("measures"))
        desc = _clean_text(node.findtext("description"))
        hazard_full = " ".join(x for x in (danger, f"Product desc: {desc}" if desc else None) if x) or None

        origin = _clean_text(node.findtext("countryOfOrigin"))
        notifying = _clean_text(node.findtext("notifyingCountry"))
        online_trader = _clean_text(node.findtext("onlineTrader"))
        official_url = _clean_text(node.findtext("reference")) or _clean_text(node.findtext("URLrecall"))

        pictures = [
            pic
            for pic in (_clean_text(p.text) for p in node.findall("./pictures/picture"))
            if pic
        ]
        regs = extract_regulations(f"{danger or ''} {measures or ''}")

        alert: dict[str, Any] = {
            "recordType": "recall_alert",
            "source": "EU_SAFETY_GATE",
            "jurisdiction": "EU",
            "alertId": case_no,
            "publishedDate": pub_date,
            "severity": severity,
            "rawRiskLevel": raw_level,
            "category": category,
            "productName": product_name,
            "brand": brand,
            "modelOrCode": model_or_code,
            "barcodeOrGtin": barcode,
            "countryOfOrigin": origin,
            "notifyingCountry": notifying,
            "onlineTrader": online_trader,
            "riskType": risk_type,
            "violatedRegulations": regs,
            "violatedRegulationsCsv": ", ".join(regs),
            "hazardDescription": hazard_full[:1200] if hazard_full else None,
            "measuresOrRemedy": measures[:800] if measures else None,
            "officialUrl": official_url,
            "imageUrls": pictures[:5],
            "imageUrlPrimary": pictures[0] if pictures else None,
        }
        alert["complianceRiskScore"] = score_alert(alert)
        alert["summaryLine"] = _build_summary_line(alert)
        alerts.append(alert)

    return alerts


def parse_openfda_enforcement_json(
    payload: dict[str, Any],
    *,
    domain_kind: str,
) -> list[dict[str, Any]]:
    """Parse openFDA /device|food|drug/enforcement.json payload into normalized alerts."""
    source_map = {
        "device": ("US_FDA_DEVICE", "Medical Devices"),
        "food": ("US_FDA_FOOD", "Food & Supplements"),
        "drug": ("US_FDA_DRUG", "Drugs & OTC"),
    }
    source_tag, default_cat = source_map.get(domain_kind, ("US_FDA", "FDA Regulated"))
    results = payload.get("results")
    if not isinstance(results, list):
        return []

    alerts: list[dict[str, Any]] = []
    for row in results:
        if not isinstance(row, dict):
            continue
        recall_no = _clean_text(row.get("recall_number")) or _clean_text(row.get("event_id"))
        if not recall_no:
            continue

        raw_class = _clean_text(row.get("classification")) or "Unknown"
        if "class i" in raw_class.lower() and "ii" not in raw_class.lower():
            severity = "Critical"
        elif "class ii" in raw_class.lower():
            severity = "High"
        else:
            severity = "Medium"

        pub_date = _parse_fda_date(row.get("report_date")) or _parse_fda_date(row.get("recall_initiation_date"))
        prod_desc = _clean_text(row.get("product_description"))
        reason = _clean_text(row.get("reason_for_recall"))
        firm = _clean_text(row.get("recalling_firm"))
        code_info = _clean_text(row.get("code_info"))
        gtin_match = GTIN_RE.search(code_info or "") or GTIN_RE.search(prod_desc or "")
        gtin = gtin_match.group(1) if gtin_match else None

        voluntary = _clean_text(row.get("voluntary_mandated"))
        status = _clean_text(row.get("status"))
        qty = _clean_text(row.get("product_quantity"))
        measures = " | ".join(x for x in (status, voluntary, qty) if x) or None
        regs = extract_regulations(f"{reason or ''} {prod_desc or ''}")
        if not regs:
            regs = ["US FDA cGMP / FD&C Act"]

        event_id = _clean_text(row.get("event_id"))
        official_url = (
            f"https://www.accessdata.fda.gov/scripts/ires/?Event={event_id}"
            if event_id
            else "https://www.fda.gov/safety/recalls-market-withdrawals-safety-alerts"
        )

        alert: dict[str, Any] = {
            "recordType": "recall_alert",
            "source": source_tag,
            "jurisdiction": "US",
            "alertId": recall_no,
            "publishedDate": pub_date,
            "severity": severity,
            "rawRiskLevel": raw_class,
            "category": _clean_text(row.get("product_type")) or default_cat,
            "productName": (prod_desc[:220] if prod_desc else None),
            "brand": firm,
            "modelOrCode": code_info[:180] if code_info else None,
            "barcodeOrGtin": gtin,
            "countryOfOrigin": _clean_text(row.get("country")),
            "notifyingCountry": "United States",
            "onlineTrader": None,
            "riskType": raw_class,
            "violatedRegulations": regs,
            "violatedRegulationsCsv": ", ".join(regs),
            "hazardDescription": reason[:1200] if reason else None,
            "measuresOrRemedy": measures,
            "officialUrl": official_url,
            "imageUrls": [],
            "imageUrlPrimary": None,
        }
        alert["complianceRiskScore"] = score_alert(alert)
        alert["summaryLine"] = _build_summary_line(alert)
        alerts.append(alert)

    return alerts


def parse_cpsc_recalls_json(payload: Any) -> list[dict[str, Any]]:
    """Parse US CPSC SaferProducts REST JSON, filtering out backend error stub items."""
    if not isinstance(payload, list):
        return []

    alerts: list[dict[str, Any]] = []
    for row in payload:
        if not isinstance(row, dict):
            continue
        recall_id = row.get("RecallID")
        title = _clean_text(row.get("Title"))
        # Guard against real-world CPSC SQL error stub (RecallID=0)
        if not recall_id or recall_id == 0 or (title and title.lower().startswith("error retrieving recalls")):
            continue

        recall_no = _clean_text(row.get("RecallNumber")) or str(recall_id)
        pub_date = (_clean_text(row.get("RecallDate")) or "")[:10] or None
        products = row.get("Products") or []
        first_prod = products[0] if products and isinstance(products[0], dict) else {}
        prod_name = _clean_text(first_prod.get("Name")) or title
        category = _clean_text(first_prod.get("Type")) or "Consumer Product"
        model = _clean_text(first_prod.get("Model"))

        manufacturers = [
            _clean_text(m.get("Name")) for m in (row.get("Manufacturers") or []) if isinstance(m, dict)
        ]
        brand = next((m for m in manufacturers if m), None)

        countries = [
            _clean_text(c.get("Country"))
            for c in (row.get("ManufacturerCountries") or [])
            if isinstance(c, dict)
        ]
        origin = ", ".join(c for c in countries if c) or None

        upcs = [
            _clean_text(u.get("UPC")) for u in (row.get("ProductUPCs") or []) if isinstance(u, dict)
        ]
        barcode = next((u for u in upcs if u), None)

        hazards = [
            _clean_text(h.get("Name")) for h in (row.get("Hazards") or []) if isinstance(h, dict)
        ]
        hazard_text = " | ".join(h for h in hazards if h) or _clean_text(row.get("Description"))

        remedies = [
            _clean_text(r.get("Name")) for r in (row.get("Remedies") or []) if isinstance(r, dict)
        ]
        remedy_text = " | ".join(r for r in remedies if r) or None

        images = [
            _clean_text(img.get("URL")) for img in (row.get("Images") or []) if isinstance(img, dict)
        ]
        image_urls = [u for u in images if u]

        retailers = [
            _clean_text(r.get("Name")) for r in (row.get("Retailers") or []) if isinstance(r, dict)
        ]
        online_trader = ", ".join(r for r in retailers if r)[:160] or None

        regs = extract_regulations(f"{hazard_text or ''} {title or ''}")
        if not regs:
            regs = ["US CPSC / CPSIA"]

        severity = "Critical" if HIGH_HAZARD_RE.search(hazard_text or "") else "High"

        alert: dict[str, Any] = {
            "recordType": "recall_alert",
            "source": "US_CPSC",
            "jurisdiction": "US",
            "alertId": recall_no,
            "publishedDate": pub_date,
            "severity": severity,
            "rawRiskLevel": "CPSC Recall",
            "category": category,
            "productName": prod_name,
            "brand": brand,
            "modelOrCode": model,
            "barcodeOrGtin": barcode,
            "countryOfOrigin": origin,
            "notifyingCountry": "United States",
            "onlineTrader": online_trader,
            "riskType": hazards[0] if hazards else "Consumer Safety Hazard",
            "violatedRegulations": regs,
            "violatedRegulationsCsv": ", ".join(regs),
            "hazardDescription": hazard_text[:1200] if hazard_text else None,
            "measuresOrRemedy": remedy_text[:800] if remedy_text else None,
            "officialUrl": _clean_text(row.get("URL")),
            "imageUrls": image_urls[:5],
            "imageUrlPrimary": image_urls[0] if image_urls else None,
        }
        alert["complianceRiskScore"] = score_alert(alert)
        alert["summaryLine"] = _build_summary_line(alert)
        alerts.append(alert)

    return alerts


def build_compliance_check_report(
    query: str,
    matching_alerts: list[dict[str, Any]],
) -> dict[str, Any]:
    """Aggregate matching recalls into an MCP-ready 0-100 product compliance risk report."""
    total = len(matching_alerts)
    eu_hits = sum(1 for a in matching_alerts if a.get("jurisdiction") == "EU")
    fda_hits = sum(1 for a in matching_alerts if str(a.get("source", "")).startswith("US_FDA"))
    cpsc_hits = sum(1 for a in matching_alerts if a.get("source") == "US_CPSC")
    critical_hits = sum(1 for a in matching_alerts if a.get("severity") == "Critical")

    risk_counter: Counter[str] = Counter()
    reg_counter: Counter[str] = Counter()
    cat_counter: Counter[str] = Counter()

    for alert in matching_alerts:
        if alert.get("riskType"):
            for part in str(alert["riskType"]).split(","):
                p = part.strip()
                if p:
                    risk_counter[p] += 1
        for reg in alert.get("violatedRegulations") or []:
            reg_counter[reg] += 1
        if alert.get("category"):
            cat_counter[str(alert["category"])] += 1

    # Risk score formula (0-100)
    if total == 0:
        risk_score = 10
        risk_tier = "Low Historical Hits (Verify Standards Manually)"
    else:
        raw_score = min(total * 8, 55) + min(critical_hits * 7, 30) + (15 if eu_hits > 0 and (fda_hits + cpsc_hits) > 0 else 5)
        risk_score = min(max(raw_score, 25), 100)
        if risk_score >= 70:
            risk_tier = "High Risk - Frequent Recalls"
        elif risk_score >= 40:
            risk_tier = "Moderate Risk - Active Regulatory Alerts"
        else:
            risk_tier = "Low-to-Moderate Risk"

    top_risks = [k for k, _ in risk_counter.most_common(5)]
    top_regs = [k for k, _ in reg_counter.most_common(5)]
    top_cats = [k for k, _ in cat_counter.most_common(3)]

    samples = [
        {
            "source": a.get("source"),
            "alertId": a.get("alertId"),
            "publishedDate": a.get("publishedDate"),
            "severity": a.get("severity"),
            "productName": a.get("productName"),
            "riskType": a.get("riskType"),
            "officialUrl": a.get("officialUrl"),
        }
        for a in matching_alerts[:5]
    ]

    summary = (
        f"Compliance Pre-Check '{query}': Risk {risk_score}/100 ({risk_tier}) | "
        f"Matches: {total} (EU={eu_hits}, FDA={fda_hits}, CPSC={cpsc_hits}, Critical={critical_hits})"
    )
    if top_risks:
        summary += f" | Top Risks: {', '.join(top_risks[:3])}"
    if top_regs:
        summary += f" | Key Regs: {', '.join(top_regs[:3])}"

    return {
        "recordType": "compliance_precheck",
        "source": "MULTI_SOURCE",
        "jurisdiction": "EU+US",
        "alertId": f"CHECK-{re.sub(r'[^a-z0-9]+', '-', query.lower()).strip('-')[:40]}",
        "query": query,
        "publishedDate": matching_alerts[0].get("publishedDate") if matching_alerts else None,
        "severity": "Critical" if risk_score >= 70 else ("High" if risk_score >= 40 else "Medium"),
        "category": ", ".join(top_cats) if top_cats else None,
        "productName": query,
        "brand": None,
        "modelOrCode": None,
        "barcodeOrGtin": None,
        "countryOfOrigin": None,
        "notifyingCountry": None,
        "onlineTrader": None,
        "riskType": ", ".join(top_risks[:3]) if top_risks else None,
        "violatedRegulations": top_regs,
        "violatedRegulationsCsv": ", ".join(top_regs),
        "hazardDescription": None,
        "measuresOrRemedy": None,
        "officialUrl": samples[0]["officialUrl"] if samples else None,
        "complianceRiskScore": risk_score,
        "riskTier": risk_tier,
        "totalMatches": total,
        "euSafetyGateMatches": eu_hits,
        "usFdaMatches": fda_hits,
        "usCpscMatches": cpsc_hits,
        "criticalMatches": critical_hits,
        "topRiskTypes": top_risks,
        "sampleAlerts": samples,
        "summaryLine": summary,
    }
