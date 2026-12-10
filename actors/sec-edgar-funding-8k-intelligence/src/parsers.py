"""Parsers for SEC EDGAR EFTS JSON, Form D primary_doc.xml, company tickers, and Form 8-K items."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from typing import Any

SEC_8K_ITEM_LABELS: dict[str, tuple[str, str, int]] = {
    # code: (description, tag, signal_weight)
    "1.01": ("Entry into a Material Definitive Agreement", "Material Agreement", 25),
    "1.02": ("Termination of a Material Definitive Agreement", "Contract Termination", 30),
    "1.03": ("Bankruptcy or Receivership", "Bankruptcy", 50),
    "1.05": ("Material Cybersecurity Incidents", "Cybersecurity Incident", 50),
    "2.01": ("Completion of Acquisition or Disposition of Assets", "M&A", 45),
    "2.02": ("Results of Operations and Financial Condition", "Earnings", 30),
    "2.03": ("Creation of a Direct Financial Obligation", "Debt / Financing", 20),
    "2.05": ("Costs Associated with Exit or Disposal Activities", "Layoffs / Restructuring", 40),
    "2.06": ("Material Impairments", "Impairment", 30),
    "3.01": ("Notice of Delisting or Failure to Satisfy Listing Rule", "Delisting Risk", 45),
    "3.02": ("Unregistered Sales of Equity Securities", "Equity Issuance", 25),
    "4.01": ("Changes in Registrant's Certifying Accountant", "Auditor Change", 35),
    "4.02": ("Non-Reliance on Previously Issued Financial Statements", "Restatement Risk", 50),
    "5.01": ("Changes in Control of Registrant", "Change of Control", 45),
    "5.02": ("Departure/Election of Directors or Principal Officers", "Executive Change", 40),
    "5.03": ("Amendments to Articles of Incorporation or Bylaws", "Governance", 15),
    "5.07": ("Submission of Matters to a Vote of Security Holders", "Shareholder Vote", 15),
    "7.01": ("Regulation FD Disclosure", "Reg FD", 15),
    "8.01": ("Other Material Events", "Other Event", 15),
    "9.01": ("Financial Statements and Exhibits", "Exhibits", 5),
}

FUND_INDUSTRY_GROUPS: set[str] = {
    "investing",
    "pooled investment fund",
    "hedge fund",
    "private equity fund",
    "venture capital fund",
    "other investment fund",
    "real estate",
    "reits and finance",
    "residential",
    "commercial",
    "other real estate",
}

FUND_NAME_RE = re.compile(
    r"\b(fund|partners|lp|l\.p\.|spv|feeder|offshore|ventures|capital\s+partners|investment\s+trust|real\s+estate)\b",
    re.I,
)
CIK_SUFFIX_RE = re.compile(r"\s*\(CIK\s*\d+\)\s*$", re.I)


def _clean(val: Any) -> str | None:
    if val is None:
        return None
    s = " ".join(str(val).split()).strip()
    return s or None


def _to_float(val: str | None) -> float | None:
    if not val:
        return None
    if val.strip().lower() in ("indefinite", "none", "n/a"):
        return None
    try:
        return float(val.replace(",", "").strip())
    except ValueError:
        return None


def _to_int(val: str | None) -> int | None:
    f = _to_float(val)
    return int(f) if f is not None else None


def _xml_text(root: ET.Element, *path: str) -> str | None:
    node: ET.Element | None = root
    for tag in path:
        if node is None:
            return None
        found = None
        for child in node:
            local = child.tag.split("}", 1)[-1]
            if local == tag:
                found = child
                break
        node = found
    return _clean(node.text) if node is not None else None


def _xml_all_texts(root: ET.Element, parent_path: tuple[str, ...], child_tag: str) -> list[str]:
    node: ET.Element | None = root
    for tag in parent_path:
        if node is None:
            return []
        found = None
        for child in node:
            if child.tag.split("}", 1)[-1] == tag:
                found = child
                break
        node = found
    if node is None:
        return []
    out: list[str] = []
    for child in node:
        if child.tag.split("}", 1)[-1] == child_tag:
            txt = _clean(child.text)
            if txt and txt not in out:
                out.append(txt)
    return out


def parse_company_tickers(payload: Any) -> dict[str, str]:
    """Map 10-digit zero-padded CIK string -> stock ticker."""
    if not isinstance(payload, dict):
        return {}
    mapping: dict[str, str] = {}
    for entry in payload.values():
        if not isinstance(entry, dict):
            continue
        cik_raw = entry.get("cik_str")
        ticker = _clean(entry.get("ticker"))
        if cik_raw is not None and ticker:
            try:
                cik_padded = f"{int(cik_raw):010d}"
                mapping.setdefault(cik_padded, ticker.upper())
            except (TypeError, ValueError):
                continue
    return mapping


def build_edgar_urls(cik: str, accession_number: str) -> tuple[str, str]:
    cik_int = str(int(cik)) if cik.isdigit() else cik.lstrip("0") or "0"
    adsh_nodash = accession_number.replace("-", "")
    xml_url = f"https://www.sec.gov/Archives/edgar/data/{cik_int}/{adsh_nodash}/primary_doc.xml"
    index_url = f"https://www.sec.gov/Archives/edgar/data/{cik_int}/{adsh_nodash}/{accession_number}-index.htm"
    return xml_url, index_url


def _format_usd(amount: float | None) -> str:
    if amount is None:
        return "Undisclosed"
    if amount >= 1_000_000_000:
        return f"${amount / 1_000_000_000:.2f}B"
    if amount >= 1_000_000:
        return f"${amount / 1_000_000:.2f}M"
    if amount >= 1_000:
        return f"${amount / 1_000:.0f}K"
    return f"${amount:.0f}"


def parse_form_d_xml(
    xml_text: str,
    *,
    accession_number: str,
    filing_date: str | None,
    fallback_cik: str | None = None,
    fallback_name: str | None = None,
    fallback_location: str | None = None,
    fallback_state: str | None = None,
) -> dict[str, Any] | None:
    """Parse SEC Form D primary_doc.xml into clean commercial funding intelligence (zero personal PII)."""
    try:
        root = ET.fromstring(xml_text.strip())
    except ET.ParseError:
        return None

    form_type = _xml_text(root, "submissionType") or "D"
    cik_raw = _xml_text(root, "primaryIssuer", "cik") or fallback_cik or ""
    cik = f"{int(cik_raw):010d}" if cik_raw.isdigit() else cik_raw
    entity_name = _xml_text(root, "primaryIssuer", "entityName") or fallback_name
    entity_type = _xml_text(root, "primaryIssuer", "entityType")
    jurisdiction = _xml_text(root, "primaryIssuer", "jurisdictionOfInc")
    year_of_inc = _to_int(_xml_text(root, "primaryIssuer", "yearOfInc", "value"))
    within_five_years = (_xml_text(root, "primaryIssuer", "yearOfInc", "withinFiveYears") or "").lower() == "true"

    city = _xml_text(root, "primaryIssuer", "issuerAddress", "city")
    state = _xml_text(root, "primaryIssuer", "issuerAddress", "stateOrCountry") or fallback_state
    business_location = f"{city}, {state}" if (city and state) else (fallback_location or state)

    industry_group = _xml_text(root, "offeringData", "industryGroup", "industryGroupType")
    revenue_range = _xml_text(root, "offeringData", "issuerSize", "revenueRange")
    exemptions = _xml_all_texts(root, ("offeringData", "federalExemptionsExclusions"), "item")

    is_amendment = (_xml_text(root, "offeringData", "typeOfFiling", "newOrAmendment", "isAmendment") or "").lower() == "true"
    date_first_sale = _xml_text(root, "offeringData", "typeOfFiling", "dateOfFirstSale", "value")

    sec_types: list[str] = []
    for field_name, label in [
        ("isEquityType", "Equity"),
        ("isDebtType", "Debt"),
        ("isOptionToAcquireType", "Option/Warrant"),
        ("isSecurityToBeAcquiredType", "Convertible/SAFE"),
        ("isPooledInvestmentFundType", "Pooled Investment Fund"),
        ("isOtherType", "Other"),
    ]:
        if (_xml_text(root, "offeringData", "typesOfSecuritiesOffered", field_name) or "").lower() == "true":
            sec_types.append(label)

    total_offering = _to_float(_xml_text(root, "offeringData", "offeringSalesAmounts", "totalOfferingAmount"))
    total_sold = _to_float(_xml_text(root, "offeringData", "offeringSalesAmounts", "totalAmountSold"))
    total_remaining = _to_float(_xml_text(root, "offeringData", "offeringSalesAmounts", "totalRemaining"))
    min_investment = _to_float(_xml_text(root, "offeringData", "minimumInvestmentAccepted"))
    total_investors = _to_int(_xml_text(root, "offeringData", "investors", "totalNumberAlreadyInvested"))

    ind_low = (industry_group or "").lower()
    is_fund = (
        "Pooled Investment Fund" in sec_types
        or ind_low in FUND_INDUSTRY_GROUPS
        or bool(entity_name and FUND_NAME_RE.search(entity_name) and ind_low in ("", "other", "investing", "banking and financial services"))
    )

    tags: list[str] = ["Investment Fund" if is_fund else "Operating Startup"]
    if is_amendment:
        tags.append("Amendment")
    else:
        tags.append("New Round")
    if "Equity" in sec_types:
        tags.append("Equity")
    if within_five_years:
        tags.append("Young Company (<5y)")

    # B2B / VC lead intent score (0-100)
    score = 35 if not is_fund else 15
    if total_sold is not None:
        if total_sold >= 10_000_000:
            score += 35
        elif total_sold >= 2_000_000:
            score += 25
        elif total_sold >= 500_000:
            score += 15
        elif total_sold > 0:
            score += 8
    elif total_offering is not None and total_offering >= 1_000_000:
        score += 15
    if not is_amendment:
        score += 10
    if within_five_years:
        score += 10
    if any(k in ind_low for k in ("tech", "bio", "health", "energy", "telecom", "software")):
        score += 10
    score = max(0, min(100, score))

    _, index_url = build_edgar_urls(cik, accession_number)
    summary = (
        f"[Form {form_type} {filing_date or ''}] {entity_name or 'Unknown'} "
        f"({industry_group or 'N/A'}, {state or 'US'}) | Sold: {_format_usd(total_sold)} / "
        f"Offering: {_format_usd(total_offering)} | {'Fund' if is_fund else 'Startup'} (Score {score}/100)"
    )

    return {
        "recordType": "sec_form_d_funding",
        "formType": form_type,
        "accessionNumber": accession_number,
        "filingDate": filing_date,
        "cik": cik,
        "ticker": None,
        "entityName": entity_name,
        "entityType": entity_type,
        "jurisdictionOfInc": jurisdiction,
        "yearOfInc": year_of_inc,
        "withinFiveYears": within_five_years,
        "businessLocation": business_location,
        "state": state,
        "industryGroup": industry_group,
        "isInvestmentFund": is_fund,
        "revenueRange": revenue_range,
        "isAmendment": is_amendment,
        "dateOfFirstSale": date_first_sale,
        "securitiesOffered": sec_types,
        "exemptions": exemptions,
        "totalOfferingAmountUsd": total_offering,
        "totalAmountSoldUsd": total_sold,
        "totalRemainingUsd": total_remaining,
        "minimumInvestmentUsd": min_investment,
        "totalInvestorsCount": total_investors,
        "eventTags": tags,
        "eventTagsCsv": ", ".join(tags),
        "itemCodes": exemptions,
        "itemDescriptionsCsv": ", ".join(sec_types),
        "signalScore": score,
        "officialFilingUrl": index_url,
        "summaryLine": summary,
    }


def parse_8k_hit(
    hit: dict[str, Any],
    *,
    cik_to_ticker: dict[str, str],
) -> dict[str, Any] | None:
    """Parse one SEC EDGAR EFTS Form 8-K hit into decoded corporate event intelligence."""
    src = hit.get("_source")
    if not isinstance(src, dict):
        return None
    adsh = _clean(src.get("adsh"))
    if not adsh:
        return None

    ciks = src.get("ciks") or []
    cik_raw = str(ciks[0]) if ciks else ""
    cik = f"{int(cik_raw):010d}" if cik_raw.isdigit() else cik_raw
    ticker = cik_to_ticker.get(cik)

    display_names = src.get("display_names") or []
    raw_name = _clean(display_names[0]) if display_names else None
    entity_name = CIK_SUFFIX_RE.sub("", raw_name).strip() if raw_name else None
    if not ticker and raw_name:
        m = re.search(r"\(([A-Z]{1,5})\)", raw_name)
        if m:
            ticker = m.group(1)

    filing_date = _clean(src.get("file_date"))
    form_type = _clean(src.get("form")) or "8-K"
    states = src.get("biz_states") or src.get("inc_states") or []
    state = _clean(states[0]) if states else None
    locs = src.get("biz_locations") or []
    business_location = _clean(locs[0]) if locs else state

    raw_items = [str(x).strip() for x in (src.get("items") or []) if str(x).strip()]
    descriptions: list[str] = []
    tags: list[str] = []
    score = 25
    for code in raw_items:
        info = SEC_8K_ITEM_LABELS.get(code)
        if info:
            desc, tag, weight = info
            descriptions.append(f"{code}: {desc}")
            if tag not in tags:
                tags.append(tag)
            score = max(score, 25 + weight)
        else:
            descriptions.append(f"Item {code}")
    if ticker:
        score = min(100, score + 10)
    score = max(0, min(100, score))

    _, index_url = build_edgar_urls(cik, adsh)
    ticker_prefix = f"[{ticker}] " if ticker else ""
    tag_summary = ", ".join(tags) if tags else "General 8-K"
    summary = f"[8-K {filing_date or ''}] {ticker_prefix}{entity_name or cik} | {tag_summary} (Items: {', '.join(raw_items) or 'N/A'})"

    return {
        "recordType": "sec_8k_material_event",
        "formType": form_type,
        "accessionNumber": adsh,
        "filingDate": filing_date,
        "cik": cik,
        "ticker": ticker,
        "entityName": entity_name,
        "entityType": "Public Registrant",
        "jurisdictionOfInc": None,
        "yearOfInc": None,
        "withinFiveYears": None,
        "businessLocation": business_location,
        "state": state,
        "industryGroup": None,
        "isInvestmentFund": None,
        "revenueRange": None,
        "isAmendment": "/A" in form_type,
        "dateOfFirstSale": None,
        "securitiesOffered": [],
        "exemptions": [],
        "totalOfferingAmountUsd": None,
        "totalAmountSoldUsd": None,
        "totalRemainingUsd": None,
        "minimumInvestmentUsd": None,
        "totalInvestorsCount": None,
        "eventTags": tags,
        "eventTagsCsv": ", ".join(tags),
        "itemCodes": raw_items,
        "itemDescriptionsCsv": " | ".join(descriptions),
        "signalScore": score,
        "officialFilingUrl": index_url,
        "summaryLine": summary,
    }
