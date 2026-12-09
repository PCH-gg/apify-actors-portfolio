"""Deterministic B2B ICP & Buying-Intent scoring engine (0-100)."""

from __future__ import annotations

from typing import Any


def compute_icp_score(record: dict[str, Any]) -> dict[str, Any]:
    """Compute transparent sub-scores, total 0-100 ICP score, tier, and 1-line summary."""
    if not record.get("isReachable"):
        return {
            "reachabilityScore": 0,
            "growthSignalScore": 0,
            "enterpriseReadinessScore": 0,
            "gtmMaturityScore": 0,
            "icpScore": 0,
            "icpTier": "Unreachable / Parked",
            "signalSummary": f"Domain unreachable ({record.get('errorReason') or 'no HTTP response'}).",
        }

    # 1. Reachability & Activity (max 15 pts)
    reach = 8
    if record.get("usesHttps"):
        reach += 2
    activity = record.get("activityStatus", "Unknown")
    if activity == "Active (<30d)":
        reach += 5
    elif activity == "Warm (30-90d)":
        reach += 3
    elif activity == "Stale (90-365d)":
        reach += 1

    # 2. Hiring & Growth Signal (max 30 pts)
    growth = 0
    open_jobs = int(record.get("openJobCount") or 0)
    if open_jobs >= 20:
        growth += 22
    elif open_jobs >= 5:
        growth += 16
    elif open_jobs >= 1:
        growth += 10
    elif record.get("atsProvider"):
        growth += 5
    elif record.get("careersUrl"):
        growth += 2

    if int(record.get("salesGtmJobCount") or 0) > 0:
        growth += 4
    if int(record.get("engineeringJobCount") or 0) > 0:
        growth += 4
    growth = min(growth, 30)

    # 3. Enterprise & Compliance Readiness (max 30 pts)
    enterprise = 0
    if record.get("hasTrustCenter"):
        enterprise += 12
    badges = record.get("complianceBadges") or []
    if badges:
        enterprise += min(len(badges) * 3, 6)
    if record.get("hasSecurityTxt"):
        enterprise += 2

    email_provider = record.get("emailProvider") or "None"
    if email_provider in {"Google Workspace", "Microsoft 365", "Mimecast", "Proofpoint"}:
        enterprise += 4
    if record.get("hasSpf") and record.get("hasDmarc"):
        enterprise += 3
    hidden_saas = record.get("dnsHiddenSaasStack") or []
    if len(hidden_saas) >= 3:
        enterprise += 3
    elif len(hidden_saas) >= 1:
        enterprise += 1
    enterprise = min(enterprise, 30)

    # 4. GTM, Monetization & AI Maturity (max 25 pts)
    gtm = 0
    if record.get("hasPricingPage"):
        gtm += 6
    motion = record.get("gtmMotion") or "Unknown"
    if motion == "Hybrid PLG+Sales":
        gtm += 6
    elif motion in {"PLG", "Sales-Led"}:
        gtm += 4
    if record.get("paymentProviders"):
        gtm += 4
    if record.get("crmAndSupportTools"):
        gtm += 4
    if record.get("hasLlmsTxt"):
        gtm += 3
    if record.get("hasJsonLdSchema"):
        gtm += 2
    gtm = min(gtm, 25)

    total = min(reach + growth + enterprise + gtm, 100)

    if total >= 70:
        tier = "Tier 1 - Hot Enterprise/Growth"
    elif total >= 45:
        tier = "Tier 2 - Active Commercial"
    elif total >= 20:
        tier = "Tier 3 - Early/Small"
    else:
        tier = "Tier 4 - Minimal Signals"

    # Concise, AI-agent-friendly summary string
    highlights: list[str] = [f"ICP {total}/100 ({tier.split(' - ')[0]})"]
    if motion != "Unknown":
        highlights.append(f"GTM: {motion}")
    if open_jobs > 0:
        ats = record.get("atsProvider") or "ATS"
        highlights.append(f"Hiring: {open_jobs} roles via {ats}")
    if record.get("hasTrustCenter"):
        plat = record.get("trustCenterPlatform") or "Custom"
        badge_str = f" ({', '.join(badges[:3])})" if badges else ""
        highlights.append(f"Trust: {plat}{badge_str}")
    if email_provider != "None":
        highlights.append(f"Mail: {email_provider}")
    if hidden_saas:
        highlights.append(f"DNS Stack: {', '.join(hidden_saas[:4])}")
    if record.get("hasLlmsTxt"):
        highlights.append("llms.txt ready")

    return {
        "reachabilityScore": reach,
        "growthSignalScore": growth,
        "enterpriseReadinessScore": enterprise,
        "gtmMaturityScore": gtm,
        "icpScore": total,
        "icpTier": tier,
        "signalSummary": " | ".join(highlights),
    }
