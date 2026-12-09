"""Normalized parsers for all 4 official EMA JSON feeds and MCP Drug Dossiers."""

from __future__ import annotations

import html
from datetime import datetime
from typing import Any


def _clean(val: Any, max_len: int | None = None) -> str | None:
    if val is None:
        return None
    text = html.unescape(str(val)).replace("\xa0", " ")
    text = " ".join(text.split()).strip()
    if not text:
        return None
    if max_len and len(text) > max_len:
        return text[:max_len].rstrip() + "..."
    return text


def _parse_ema_date(raw: Any) -> str | None:
    text = _clean(raw)
    if not text:
        return None
    for fmt in ("%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y"):
        try:
            return datetime.strptime(text[:10], fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return text[:10]


def parse_ema_shortages(payload: Any) -> list[dict[str, Any]]:
    rows = payload.get("data") if isinstance(payload, dict) else payload
    if not isinstance(rows, list):
        return []
    feed_ts = (payload.get("meta") or {}).get("timestamp") if isinstance(payload, dict) else None

    out: list[dict[str, Any]] = []
    for r in rows:
        if not isinstance(r, dict):
            continue
        med = _clean(r.get("medicine_affected"))
        inn = _clean(r.get("international_non_proprietary_name_inn_or_common_name"))
        if not med and not inn:
            continue
        raw_status = _clean(r.get("supply_shortage_status")) or "Ongoing / Active"
        is_resolved = "resolved" in raw_status.lower()
        pub_date = _parse_ema_date(r.get("first_published_date"))
        upd_date = _parse_ema_date(r.get("last_updated_date")) or pub_date
        resolution = _clean(r.get("expected_resolution_date")) or _clean(r.get("expected_resolution"))
        alts = _clean(r.get("availability_of_alternatives"), max_len=500)
        forms = _clean(r.get("pharmaceutical_forms_affected"))
        strengths = _clean(r.get("strengths_affected"))
        area = _clean(r.get("therapeutic_area_mesh"))
        cat = _clean(r.get("category")) or "Human"
        url = _clean(r.get("shortage_url"))

        summary = (
            f"[EMA SHORTAGE] {med or inn} ({inn or 'N/A'}) | Status: {raw_status}"
            + (f" | Est. Resolution: {resolution}" if resolution else "")
            + (f" | Updated: {upd_date}" if upd_date else "")
        )
        out.append(
            {
                "recordType": "ema_shortage",
                "dataset": "shortages",
                "category": cat,
                "medicineName": med,
                "activeSubstance": inn,
                "emaReference": None,
                "atcCode": None,
                "status": raw_status,
                "isShortageResolved": is_resolved,
                "therapeuticArea": area,
                "pharmaceuticalForms": forms,
                "strengthsAffected": strengths,
                "shortageStartDate": _parse_ema_date(r.get("start_of_shortage_date")),
                "shortageResolution": resolution,
                "alternativesAvailable": alts,
                "publishedDate": pub_date,
                "lastUpdatedDate": upd_date,
                "officialUrl": url,
                "feedTimestamp": feed_ts,
                "summaryLine": summary,
            }
        )
    return out


def parse_ema_medicines(payload: Any) -> list[dict[str, Any]]:
    rows = payload.get("data") if isinstance(payload, dict) else payload
    if not isinstance(rows, list):
        return []
    feed_ts = (payload.get("meta") or {}).get("timestamp") if isinstance(payload, dict) else None

    out: list[dict[str, Any]] = []
    for r in rows:
        if not isinstance(r, dict):
            continue
        med = _clean(r.get("name_of_medicine"))
        if not med:
            continue
        inn = _clean(r.get("active_substance")) or _clean(r.get("international_non_proprietary_name_common_name"))
        cat = _clean(r.get("category")) or "Human"
        ema_no = _clean(r.get("ema_product_number"))
        status = _clean(r.get("medicine_status")) or _clean(r.get("opinion_status"))
        atc = _clean(r.get("atc_code_human")) or _clean(r.get("atcvet_code_veterinary"))
        area = _clean(r.get("therapeutic_area_mesh"))
        indication = _clean(r.get("therapeutic_indication"), max_len=600)
        mah = _clean(r.get("marketing_authorisation_developer_applicant_holder"))
        auth_date = _parse_ema_date(r.get("marketing_authorisation_date"))
        pub_date = _parse_ema_date(r.get("first_published_date")) or auth_date
        upd_date = _parse_ema_date(r.get("last_updated_date")) or _parse_ema_date(r.get("revision_date")) or pub_date
        url = _clean(r.get("medicine_url"))

        summary = (
            f"[EMA MEDICINE] {med} ({inn or 'N/A'}) | {status or 'Unknown'}"
            + (f" | ATC: {atc}" if atc else "")
            + (f" | MAH: {mah}" if mah else "")
        )
        out.append(
            {
                "recordType": "ema_medicine",
                "dataset": "medicines",
                "category": cat,
                "medicineName": med,
                "activeSubstance": inn,
                "emaReference": ema_no,
                "atcCode": atc,
                "status": status,
                "isShortageResolved": None,
                "marketingAuthHolder": mah,
                "therapeuticArea": area,
                "pharmacotherapeuticGroup": _clean(r.get("pharmacotherapeutic_group_human")),
                "therapeuticIndication": indication,
                "biosimilar": _clean(r.get("biosimilar")),
                "orphanMedicine": _clean(r.get("orphan_medicine")),
                "conditionalApproval": _clean(r.get("conditional_approval")),
                "authorisationDate": auth_date,
                "shortageResolution": None,
                "alternativesAvailable": None,
                "publishedDate": pub_date,
                "lastUpdatedDate": upd_date,
                "officialUrl": url,
                "feedTimestamp": feed_ts,
                "summaryLine": summary,
            }
        )
    return out


def parse_ema_orphan_designations(payload: Any) -> list[dict[str, Any]]:
    rows = payload.get("data") if isinstance(payload, dict) else payload
    if not isinstance(rows, list):
        return []
    feed_ts = (payload.get("meta") or {}).get("timestamp") if isinstance(payload, dict) else None

    out: list[dict[str, Any]] = []
    for r in rows:
        if not isinstance(r, dict):
            continue
        eu_no = _clean(r.get("eu_designation_number"))
        inn = _clean(r.get("active_substance"))
        if not eu_no and not inn:
            continue
        med = _clean(r.get("medicine_name"))
        status = _clean(r.get("status"))
        use = _clean(r.get("intended_use"), max_len=500)
        des_date = _parse_ema_date(r.get("date_of_designation_or_refusal"))
        pub_date = _parse_ema_date(r.get("first_published_date")) or des_date
        upd_date = _parse_ema_date(r.get("last_updated_date")) or pub_date
        url = _clean(r.get("orphan_designation_url"))

        summary = (
            f"[EMA ORPHAN] {eu_no or ''} {med or inn or ''} | Status: {status or 'Unknown'}"
            + (f" | Use: {use[:90]}" if use else "")
        )
        out.append(
            {
                "recordType": "ema_orphan_designation",
                "dataset": "orphan_designations",
                "category": "Human",
                "medicineName": med or inn,
                "activeSubstance": inn,
                "emaReference": eu_no,
                "relatedEmaProductNumber": _clean(r.get("related_ema_product_number")),
                "atcCode": None,
                "status": status,
                "isShortageResolved": None,
                "therapeuticArea": use,
                "designationDate": des_date,
                "shortageResolution": None,
                "alternativesAvailable": None,
                "publishedDate": pub_date,
                "lastUpdatedDate": upd_date,
                "officialUrl": url,
                "feedTimestamp": feed_ts,
                "summaryLine": summary,
            }
        )
    return out


def parse_ema_dhpc_safety(payload: Any) -> list[dict[str, Any]]:
    rows = payload.get("data") if isinstance(payload, dict) else payload
    if not isinstance(rows, list):
        return []
    feed_ts = (payload.get("meta") or {}).get("timestamp") if isinstance(payload, dict) else None

    out: list[dict[str, Any]] = []
    for r in rows:
        if not isinstance(r, dict):
            continue
        med = _clean(r.get("name_of_medicine"))
        inn = _clean(r.get("active_substances"))
        if not med and not inn:
            continue
        dhpc_type = _clean(r.get("dhpc_type")) or "Safety Communication"
        cat = _clean(r.get("category")) or "Human"
        atc = _clean(r.get("atc_code_human")) or _clean(r.get("atcvet_code_veterinary"))
        area = _clean(r.get("therapeutic_area_mesh"))
        dissem_date = _parse_ema_date(r.get("dissemination_date"))
        pub_date = _parse_ema_date(r.get("first_published_date")) or dissem_date
        upd_date = _parse_ema_date(r.get("last_updated_date")) or pub_date
        url = _clean(r.get("dhpc_url"))

        summary = (
            f"[EMA DHPC SAFETY] {med or inn} ({inn or 'N/A'}) | Type: {dhpc_type}"
            + (f" | Date: {dissem_date or pub_date}" if (dissem_date or pub_date) else "")
        )
        out.append(
            {
                "recordType": "ema_dhpc_safety",
                "dataset": "dhpc_safety",
                "category": cat,
                "medicineName": med,
                "activeSubstance": inn,
                "emaReference": _clean(r.get("procedure_number")),
                "atcCode": atc,
                "status": dhpc_type,
                "isShortageResolved": None,
                "therapeuticArea": area,
                "regulatoryOutcome": _clean(r.get("regulatory_outcome")),
                "disseminationDate": dissem_date,
                "shortageResolution": None,
                "alternativesAvailable": None,
                "publishedDate": pub_date,
                "lastUpdatedDate": upd_date,
                "officialUrl": url,
                "feedTimestamp": feed_ts,
                "summaryLine": summary,
            }
        )
    return out


def build_drug_dossier(query: str, matches: list[dict[str, Any]]) -> dict[str, Any]:
    """Consolidate matching EMA records into a single MCP-ready EU pharma regulatory dossier."""
    shortages = [m for m in matches if m["dataset"] == "shortages"]
    active_shortages = [m for m in shortages if not m.get("isShortageResolved")]
    medicines = [m for m in matches if m["dataset"] == "medicines"]
    orphans = [m for m in matches if m["dataset"] == "orphan_designations"]
    dhpcs = [m for m in matches if m["dataset"] == "dhpc_safety"]

    # Regulatory watch score (0-100): higher = active shortages or DHPC safety warnings
    watch_score = 10
    if active_shortages:
        watch_score += min(45, len(active_shortages) * 35)
    elif shortages:
        watch_score += 15
    if dhpcs:
        watch_score += min(30, len(dhpcs) * 20)
    if medicines:
        watch_score += 10
    if orphans:
        watch_score += 5
    watch_score = min(watch_score, 100)

    status_label = (
        "Active Supply Shortage"
        if active_shortages
        else ("Safety Notice (DHPC)" if dhpcs else ("Authorised / Monitored" if (medicines or orphans) else "No EMA Match"))
    )

    sample_urls = [m["officialUrl"] for m in matches if m.get("officialUrl")][:5]
    latest_date = max((str(m.get("lastUpdatedDate") or "") for m in matches), default="") or None

    summary = (
        f"EMA Dossier '{query}': {status_label} (Watch {watch_score}/100) | "
        f"Medicines={len(medicines)}, ActiveShortages={len(active_shortages)}/{len(shortages)}, "
        f"Orphans={len(orphans)}, DHPC_Safety={len(dhpcs)}"
    )

    return {
        "recordType": "ema_drug_dossier",
        "dataset": "multi_dataset",
        "query": query,
        "category": "Human",
        "medicineName": medicines[0]["medicineName"] if medicines else (shortages[0]["medicineName"] if shortages else query),
        "activeSubstance": query,
        "emaReference": medicines[0].get("emaReference") if medicines else (orphans[0].get("emaReference") if orphans else None),
        "atcCode": next((m.get("atcCode") for m in matches if m.get("atcCode")), None),
        "status": status_label,
        "therapeuticArea": next((m.get("therapeuticArea") for m in matches if m.get("therapeuticArea")), None),
        "publishedDate": latest_date,
        "lastUpdatedDate": latest_date,
        "shortageResolution": active_shortages[0].get("shortageResolution") if active_shortages else None,
        "alternativesAvailable": active_shortages[0].get("alternativesAvailable") if active_shortages else None,
        "regulatoryWatchScore": watch_score,
        "totalMatches": len(matches),
        "authorisedMedicinesCount": len(medicines),
        "activeShortagesCount": len(active_shortages),
        "totalShortagesCount": len(shortages),
        "orphanDesignationsCount": len(orphans),
        "dhpcSafetyAlertsCount": len(dhpcs),
        "officialUrl": sample_urls[0] if sample_urls else None,
        "sampleOfficialUrls": sample_urls,
        "summaryLine": summary,
    }
