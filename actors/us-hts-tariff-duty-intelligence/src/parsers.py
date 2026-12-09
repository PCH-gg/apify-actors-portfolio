"""Parsers for official USITC HTSUS JSON and Federal Register trade action feeds."""

from __future__ import annotations

import re
import urllib.parse
from typing import Any

FTA_CODE_LABELS: dict[str, str] = {
    "S": "USMCA (Mexico/Canada)",
    "S+": "USMCA (Special)",
    "AU": "Australia FTA",
    "BH": "Bahrain FTA",
    "CL": "Chile FTA",
    "CO": "Colombia TPA",
    "IL": "Israel FTA",
    "JO": "Jordan FTA",
    "KR": "Korea KORUS FTA",
    "MA": "Morocco FTA",
    "OM": "Oman FTA",
    "P": "CAFTA-DR",
    "PA": "Panama TPA",
    "PE": "Peru TPA",
    "SG": "Singapore FTA",
    "A": "GSP",
    "A+": "GSP (LDC)",
    "D": "AGOA",
    "E": "CBERA",
    "JP": "US-Japan Trade Agreement",
}

AD_VALOREM_RE = re.compile(r"(\d+(?:\.\d+)?)\s*%")
CHAPTER99_RE = re.compile(r"\b(990[0-9]\.\d{2}(?:\.\d{2})?)\b")
FTA_PARENS_RE = re.compile(r"\(([^)]+)\)")
HTML_TAG_RE = re.compile(r"<[^>]+>")


def _clean(val: Any) -> str | None:
    if val is None:
        return None
    text = HTML_TAG_RE.sub(" ", str(val))
    text = " ".join(text.split()).strip()
    return text or None


def parse_ad_valorem_pct(rate_str: str | None) -> float | None:
    if not rate_str:
        return None
    low = rate_str.strip().lower()
    if low == "free":
        return 0.0
    m = AD_VALOREM_RE.search(rate_str)
    if m:
        try:
            return float(m.group(1))
        except ValueError:
            return None
    return None


def parse_fta_programs(special_str: str | None) -> list[str]:
    if not special_str:
        return []
    programs: list[str] = []
    for group in FTA_PARENS_RE.findall(special_str):
        for raw_code in group.split(","):
            code = raw_code.strip()
            label = FTA_CODE_LABELS.get(code)
            if label and label not in programs:
                programs.append(label)
    return programs


def extract_chapter99_codes(row: dict[str, Any]) -> tuple[list[str], list[str]]:
    """Extract Chapter 99 additional-tariff subheadings (e.g. Section 301 9903.88.xx) & footnote texts."""
    codes: list[str] = []
    notes: list[str] = []
    raw_footnotes = row.get("footnotes") or []
    blob_parts = [str(row.get("additionalDuties") or ""), str(row.get("general") or "")]

    if isinstance(raw_footnotes, list):
        for fn in raw_footnotes:
            if isinstance(fn, dict):
                val = _clean(fn.get("value"))
                if val:
                    notes.append(val)
                    blob_parts.append(val)
            elif isinstance(fn, str):
                cleaned = _clean(fn)
                if cleaned:
                    notes.append(cleaned)
                    blob_parts.append(cleaned)

    blob = " ".join(blob_parts)
    for code in CHAPTER99_RE.findall(blob):
        if code not in codes:
            codes.append(code)
    return codes, notes


def parse_usitc_hts_rows(
    rows: Any,
    *,
    query: str,
    related_notices: list[dict[str, Any]] | None = None,
    only_leaf_codes: bool = False,
) -> list[dict[str, Any]]:
    """Parse USITC HTSUS JSON rows with automatic parent hierarchy & duty-rate inheritance."""
    if not isinstance(rows, list):
        return []

    notices = related_notices or []
    # Maintain an indent stack of ancestor rows to inherit blank duty rates onto 10-digit suffixes
    stack: list[dict[str, Any]] = []
    output: list[dict[str, Any]] = []

    for row in rows:
        if not isinstance(row, dict):
            continue
        htsno = _clean(row.get("htsno")) or ""
        desc = _clean(row.get("description"))
        try:
            indent = int(row.get("indent") or 0)
        except (ValueError, TypeError):
            indent = 0

        while stack and stack[-1]["indent"] >= indent:
            stack.pop()

        raw_general = _clean(row.get("general"))
        raw_special = _clean(row.get("special"))
        raw_other = _clean(row.get("other"))
        ch99_codes, fn_notes = extract_chapter99_codes(row)

        # Inherit duty rates & Chapter 99 footnotes from nearest parent that defines them
        eff_general = raw_general
        eff_special = raw_special
        eff_other = raw_other
        inherited_from: str | None = None
        inherited_ch99 = list(ch99_codes)

        for anc in reversed(stack):
            if not eff_general and anc["effectiveGeneralRate"]:
                eff_general = anc["effectiveGeneralRate"]
                inherited_from = inherited_from or anc["rateOrigin"]
            if not eff_special and anc["effectiveSpecialRates"]:
                eff_special = anc["effectiveSpecialRates"]
            if not eff_other and anc["effectiveColumn2Rate"]:
                eff_other = anc["effectiveColumn2Rate"]
            for c in anc["chapter99Codes"]:
                if c not in inherited_ch99:
                    inherited_ch99.append(c)

        breadcrumb = " > ".join(
            p for p in [*(a["description"] for a in stack if a["description"]), desc] if p
        )

        digits_only = re.sub(r"\D", "", htsno)
        digit_len = len(digits_only)

        node_state = {
            "indent": indent,
            "htsno": htsno,
            "description": desc,
            "effectiveGeneralRate": eff_general,
            "rateOrigin": (htsno or desc) if raw_general else inherited_from,
            "effectiveSpecialRates": eff_special,
            "effectiveColumn2Rate": eff_other,
            "chapter99Codes": inherited_ch99,
        }
        # Only non-leaf headers / 8-digit statutory subheadings can be structural ancestors.
        if digit_len < 10:
            stack.append(node_state)

        if not htsno:
            continue
        if only_leaf_codes and digit_len < 8:
            continue

        units_raw = row.get("units") or []
        units = [str(u).strip() for u in units_raw if str(u).strip()] if isinstance(units_raw, list) else []
        ad_valorem = parse_ad_valorem_pct(eff_general)
        fta_programs = parse_fta_programs(eff_special)
        has_tagged_notice = any(bool(n.get("tags")) for n in notices)
        has_addl_risk = bool(inherited_ch99 or row.get("additionalDuties") or has_tagged_notice)

        official_url = f"https://hts.usitc.gov/search?query={urllib.parse.quote(htsno)}"
        summary_parts = [f"HTS {htsno}"]
        if desc:
            summary_parts.append(desc[:80])
        if eff_general:
            summary_parts.append(f"General: {eff_general}")
        if eff_other:
            summary_parts.append(f"Col2: {eff_other}")
        if inherited_ch99:
            summary_parts.append(f"Ch.99: {', '.join(inherited_ch99[:3])}")
        if fta_programs:
            summary_parts.append(f"FTAs: {len(fta_programs)}")

        output.append(
            {
                "recordType": "hts_tariff_line",
                "query": query,
                "htsno": htsno,
                "htsDigits": digit_len,
                "indent": indent,
                "description": desc,
                "parentBreadcrumb": breadcrumb[:400],
                "rawGeneralRate": raw_general,
                "effectiveGeneralRate": eff_general,
                "rateInheritedFrom": inherited_from,
                "estimatedAdValoremPct": ad_valorem,
                "effectiveSpecialRates": eff_special,
                "freeTradePrograms": fta_programs,
                "freeTradeProgramsCsv": ", ".join(fta_programs),
                "effectiveColumn2Rate": eff_other,
                "units": units,
                "unitsCsv": ", ".join(units),
                "chapter99Codes": inherited_ch99,
                "chapter99CodesCsv": ", ".join(inherited_ch99),
                "footnotes": fn_notes[:5],
                "hasAdditionalTariffRisk": has_addl_risk,
                "relatedNoticeCount": len(notices),
                "relatedTradeNotices": notices[:3],
                "officialUrl": official_url,
                "summaryLine": " | ".join(summary_parts),
            }
        )

    return output


def parse_federal_register_notices(
    payload: Any,
    *,
    query: str,
) -> list[dict[str, Any]]:
    """Parse Federal Register JSON API results for Section 301 / 232 / AD-CVD trade actions."""
    if not isinstance(payload, dict):
        return []
    results = payload.get("results")
    if not isinstance(results, list):
        return []

    notices: list[dict[str, Any]] = []
    for doc in results:
        if not isinstance(doc, dict):
            continue
        doc_no = _clean(doc.get("document_number"))
        title = _clean(doc.get("title"))
        if not doc_no or not title:
            continue
        abstract = _clean(doc.get("abstract"))
        pub_date = _clean(doc.get("publication_date"))
        agencies_raw = doc.get("agencies") or []
        agencies = [
            _clean(a.get("name") or a.get("raw_name"))
            for a in agencies_raw
            if isinstance(a, dict)
        ]
        agencies_clean = [a for a in agencies if a]
        blob = f"{title} {abstract or ''}"
        ch99_codes = list(dict.fromkeys(CHAPTER99_RE.findall(blob)))

        action_tags: list[str] = []
        if re.search(r"section\s*301", blob, re.I):
            action_tags.append("Section 301")
        if re.search(r"section\s*232", blob, re.I):
            action_tags.append("Section 232")
        if re.search(r"antidumping|countervailing|AD/CVD", blob, re.I):
            action_tags.append("AD/CVD")
        if re.search(r"reciprocal|IEEPA|emergency\s+tariff", blob, re.I):
            action_tags.append("Emergency/Reciprocal Tariff")

        notices.append(
            {
                "recordType": "federal_register_tariff_notice",
                "query": query,
                "htsno": None,
                "htsDigits": 0,
                "documentNumber": doc_no,
                "publishedDate": pub_date,
                "documentType": _clean(doc.get("type")),
                "description": title,
                "abstract": abstract[:1000] if abstract else None,
                "agencies": agencies_clean,
                "agenciesCsv": ", ".join(agencies_clean),
                "tradeActionTags": action_tags,
                "tradeActionTagsCsv": ", ".join(action_tags),
                "effectiveGeneralRate": None,
                "estimatedAdValoremPct": None,
                "effectiveSpecialRates": None,
                "freeTradeProgramsCsv": "",
                "effectiveColumn2Rate": None,
                "unitsCsv": "",
                "chapter99Codes": ch99_codes,
                "chapter99CodesCsv": ", ".join(ch99_codes),
                "hasAdditionalTariffRisk": True,
                "relatedNoticeCount": 1,
                "officialUrl": _clean(doc.get("html_url")),
                "pdfUrl": _clean(doc.get("pdf_url")),
                "summaryLine": f"[FR {pub_date or ''}] {doc_no} | {', '.join(action_tags) or 'Trade Notice'} | {title[:100]}",
            }
        )
    return notices
