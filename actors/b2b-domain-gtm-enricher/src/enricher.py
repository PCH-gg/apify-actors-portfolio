"""Core async 10-signal domain enrichment orchestrator."""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlparse

from .clients import DnsClientProtocol, DnsRecords, HttpClientProtocol, HttpResponse
from .normalizer import extract_apex_and_slug
from .parsers import (
    detect_compliance_badges,
    detect_trust_platform,
    merge_pricing_page_signals,
    parse_ats_jobs_payload,
    parse_dns_signals,
    parse_homepage_html,
    parse_robots_ai_policy,
    parse_sitemap_freshness,
)
from .scoring import compute_icp_score

ATS_PUBLIC_API_TEMPLATES: list[tuple[str, str]] = [
    ("Greenhouse", "https://boards-api.greenhouse.io/v1/boards/{slug}/jobs"),
    ("Lever", "https://api.lever.co/v0/postings/{slug}?mode=json"),
    ("Ashby", "https://api.ashbyhq.com/posting-api/job-board/{slug}"),
    ("Workable", "https://apply.workable.com/api/v1/widget/accounts/{slug}"),
]


@dataclass(slots=True)
class EnricherConfig:
    check_ats_jobs: bool = True
    check_trust_center: bool = True
    check_ai_readiness: bool = True
    check_sitemap_freshness: bool = True
    request_timeout_secs: float = 10.0


async def _fetch_homepage(http: HttpClientProtocol, domain: str) -> HttpResponse:
    """Try https://{domain}, falling back to https://www.{domain} then http://{domain}."""
    resp = await http.get(f"https://{domain}")
    if resp.ok:
        return resp
    if not domain.startswith("www."):
        www_resp = await http.get(f"https://www.{domain}")
        if www_resp.ok:
            return www_resp
    http_resp = await http.get(f"http://{domain}")
    if http_resp.ok:
        return http_resp
    return resp


async def _probe_ats_jobs(
    http: HttpClientProtocol,
    slug: str,
    detected_provider: str | None,
    detected_slug: str | None,
) -> dict[str, Any]:
    """Query public ATS API endpoints in priority order without headless browsers."""
    candidates: list[tuple[str, str]] = []
    seen_providers: set[str] = set()

    # If homepage directly linked to an ATS slug, probe that first!
    if detected_provider and detected_slug:
        for provider, template in ATS_PUBLIC_API_TEMPLATES:
            if provider == detected_provider:
                candidates.append((provider, template.format(slug=detected_slug)))
                seen_providers.add(provider)
                break

    for provider, template in ATS_PUBLIC_API_TEMPLATES:
        if provider not in seen_providers:
            candidates.append((provider, template.format(slug=slug)))

    async def _try_one(provider: str, url: str, is_detected: bool) -> dict[str, Any] | None:
        # Large enterprise job boards (e.g. Stripe/Datadog) can exceed 1 MB of JSON
        resp = await http.get(url, max_bytes=3 * 1024 * 1024, timeout=8.0)
        if not resp.ok or not resp.text:
            return None
        try:
            payload = json.loads(resp.text)
        except Exception:
            return None
        parsed = parse_ats_jobs_payload(provider, payload)
        if parsed is None:
            return None
        # Ignore empty 0-job stubs on guessed slugs (e.g. inactive Workable accounts)
        if not is_detected and parsed["openJobCount"] == 0:
            return None
        parsed["atsBoardApiUrl"] = url
        return parsed

    results = await asyncio.gather(
        *(_try_one(p, u, p == detected_provider) for p, u in candidates)
    )
    valid = [r for r in results if r is not None]
    if valid:
        # Prefer detected provider or the board with the highest open job count
        valid.sort(
            key=lambda x: (
                1 if x["atsProvider"] == detected_provider else 0,
                x["openJobCount"],
            ),
            reverse=True,
        )
        return valid[0]

    return {
        "atsProvider": detected_provider,
        "atsBoardApiUrl": None,
        "openJobCount": 0,
        "engineeringJobCount": 0,
        "salesGtmJobCount": 0,
        "isActivelyHiring": False,
        "hiringVelocitySignal": "None",
    }


async def _probe_trust_center(
    http: HttpClientProtocol,
    apex_domain: str,
    base_origin: str,
    homepage_trust_url: str | None,
    homepage_trust_platform: str | None,
    homepage_badges: list[str],
) -> dict[str, Any]:
    """Probe trust/security portals and /.well-known/security.txt."""
    sec_txt_coro = http.get(f"{base_origin}/.well-known/security.txt", max_bytes=32 * 1024, timeout=5.0)

    trust_urls: list[str] = []
    if homepage_trust_url:
        trust_urls.append(homepage_trust_url)
    for candidate in (
        f"https://trust.{apex_domain}",
        f"{base_origin}/security",
        f"https://security.{apex_domain}",
    ):
        if candidate not in trust_urls:
            trust_urls.append(candidate)

    trust_coros = [http.get(u, max_bytes=256 * 1024, timeout=6.0) for u in trust_urls[:3]]
    responses = await asyncio.gather(sec_txt_coro, *trust_coros)

    sec_txt_resp = responses[0]
    has_security_txt = bool(
        sec_txt_resp.ok
        and ("contact:" in sec_txt_resp.text.lower() or "encryption:" in sec_txt_resp.text.lower())
    )

    resolved_trust_url = homepage_trust_url
    platform = homepage_trust_platform
    badges = list(homepage_badges)

    for resp in responses[1:]:
        if not resp.ok or not resp.text:
            continue
        blob = f"{resp.final_url}\n{resp.text}"
        detected_plat = detect_trust_platform(blob)
        detected_badges = detect_compliance_badges(resp.text)
        if detected_plat or detected_badges or "trust" in resp.final_url.lower() or "security" in resp.final_url.lower():
            resolved_trust_url = resp.final_url
            if detected_plat and not platform:
                platform = detected_plat
            for b in detected_badges:
                if b not in badges:
                    badges.append(b)
            break

    has_trust_center = bool(platform or resolved_trust_url)
    if has_trust_center and not platform:
        platform = "Custom / Self-Hosted"

    return {
        "hasTrustCenter": has_trust_center,
        "trustCenterUrl": resolved_trust_url,
        "trustCenterPlatform": platform,
        "complianceBadges": badges,
        "hasSecurityTxt": has_security_txt,
    }


async def _probe_ai_readiness(
    http: HttpClientProtocol,
    base_origin: str,
) -> dict[str, Any]:
    """Check /llms.txt and /robots.txt AI crawler permissions."""
    llms_resp, robots_resp = await asyncio.gather(
        http.get(f"{base_origin}/llms.txt", max_bytes=64 * 1024, timeout=5.0),
        http.get(f"{base_origin}/robots.txt", max_bytes=64 * 1024, timeout=5.0),
    )

    content_type = llms_resp.headers.get("content-type", "").lower()
    llms_looks_valid = (
        llms_resp.ok
        and "text/html" not in content_type
        and len(llms_resp.text.strip()) >= 20
        and "<html" not in llms_resp.text[:200].lower()
    )

    robots_policy = (
        parse_robots_ai_policy(robots_resp.text)
        if robots_resp.ok and robots_resp.text
        else {
            "robotsAllowsGptBot": True,
            "robotsAllowsClaudeBot": True,
            "robotsAllowsPerplexityBot": True,
        }
    )

    return {
        "hasLlmsTxt": llms_looks_valid,
        "llmsTxtUrl": llms_resp.final_url if llms_looks_valid else None,
        **robots_policy,
    }


async def _probe_sitemap_freshness(
    http: HttpClientProtocol,
    base_origin: str,
    *,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Fetch /sitemap.xml and extract latest lastmod freshness signal."""
    resp = await http.get(f"{base_origin}/sitemap.xml", max_bytes=256 * 1024, timeout=6.0)
    if not resp.ok or ("<urlset" not in resp.text.lower() and "<sitemapindex" not in resp.text.lower()):
        return {
            "hasSitemap": False,
            "latestContentUpdateDate": None,
            "daysSinceLastUpdate": None,
            "activityStatus": "Unknown",
        }
    parsed = parse_sitemap_freshness(resp.text, now=now)
    return {"hasSitemap": True, **parsed}


async def enrich_domain(
    domain: str,
    http: HttpClientProtocol,
    dns_client: DnsClientProtocol,
    config: EnricherConfig | None = None,
    *,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Run all 10 GTM signal probes for one normalized domain and return a flat record."""
    cfg = config or EnricherConfig()
    apex_domain, slug = extract_apex_and_slug(domain)
    timestamp = (now or datetime.now(timezone.utc)).isoformat()

    # Step 1: Parallel homepage HTTP fetch + DNS lookup
    homepage_resp, dns_records = await asyncio.gather(
        _fetch_homepage(http, domain),
        dns_client.lookup(apex_domain),
    )
    dns_signals = parse_dns_signals(dns_records)

    if not homepage_resp.ok:
        base_record: dict[str, Any] = {
            "domain": domain,
            "apexDomain": apex_domain,
            "isReachable": False,
            "httpStatus": homepage_resp.status_code,
            "finalUrl": homepage_resp.final_url,
            "redirectDomain": None,
            "usesHttps": homepage_resp.final_url.startswith("https://"),
            "responseTimeMs": homepage_resp.elapsed_ms,
            "pageTitle": None,
            "metaDescription": None,
            "htmlLang": None,
            "hasPricingPage": False,
            "pricingUrl": None,
            "hasFreeTierOrTrial": False,
            "hasSelfServeSignup": False,
            "hasEnterpriseMotion": False,
            "gtmMotion": "Unknown",
            "careersUrl": None,
            "atsProvider": None,
            "atsBoardApiUrl": None,
            "openJobCount": 0,
            "engineeringJobCount": 0,
            "salesGtmJobCount": 0,
            "isActivelyHiring": False,
            "hiringVelocitySignal": "None",
            "hasTrustCenter": False,
            "trustCenterUrl": None,
            "trustCenterPlatform": None,
            "complianceBadges": [],
            "complianceBadgesCsv": "",
            "hasSecurityTxt": False,
            **dns_signals,
            "dnsHiddenSaasStackCsv": ", ".join(dns_signals["dnsHiddenSaasStack"]),
            "techStack": [],
            "techStackCsv": "",
            "paymentProviders": [],
            "paymentProvidersCsv": "",
            "crmAndSupportTools": [],
            "crmAndSupportToolsCsv": "",
            "analyticsTools": [],
            "cmsOrFramework": [],
            "cdnOrHosting": [],
            "hasLlmsTxt": False,
            "llmsTxtUrl": None,
            "robotsAllowsGptBot": True,
            "robotsAllowsClaudeBot": True,
            "robotsAllowsPerplexityBot": True,
            "hasJsonLdSchema": False,
            "schemaTypes": [],
            "hasSitemap": False,
            "latestContentUpdateDate": None,
            "daysSinceLastUpdate": None,
            "changelogUrl": None,
            "activityStatus": "Unknown",
            "publicBusinessEmails": [],
            "publicBusinessEmailsCsv": "",
            "linkedinCompanyUrl": None,
            "xTwitterUrl": None,
            "githubOrgUrl": None,
            "youtubeUrl": None,
            "discordUrl": None,
            "errorReason": homepage_resp.error or f"HTTP {homepage_resp.status_code}",
            "enrichedAt": timestamp,
        }
        base_record.update(compute_icp_score(base_record))
        return base_record

    # Parse homepage HTML signals
    final_parsed = urlparse(homepage_resp.final_url)
    base_origin = f"{final_parsed.scheme}://{final_parsed.netloc}"
    final_host = (final_parsed.hostname or domain).lower().removeprefix("www.")
    redirect_domain = final_host if final_host != domain else None

    hp = parse_homepage_html(homepage_resp.text, homepage_resp.final_url, homepage_resp.headers)

    # Step 2: Run secondary lightweight probes in parallel
    pricing_target_url = hp["pricingUrl"] or f"{base_origin}/pricing"
    pricing_coro = http.get(pricing_target_url, max_bytes=160 * 1024, timeout=6.0)

    ats_coro = (
        _probe_ats_jobs(http, slug, hp["detectedAtsProvider"], hp["detectedAtsSlug"])
        if cfg.check_ats_jobs
        else asyncio.sleep(0, result={
            "atsProvider": hp["detectedAtsProvider"],
            "atsBoardApiUrl": None,
            "openJobCount": 0,
            "engineeringJobCount": 0,
            "salesGtmJobCount": 0,
            "isActivelyHiring": False,
            "hiringVelocitySignal": "None",
        })
    )

    trust_coro = (
        _probe_trust_center(
            http,
            apex_domain,
            base_origin,
            hp["trustCenterUrl"],
            hp["homepageTrustPlatform"],
            hp["homepageComplianceBadges"],
        )
        if cfg.check_trust_center
        else asyncio.sleep(0, result={
            "hasTrustCenter": bool(hp["trustCenterUrl"] or hp["homepageTrustPlatform"]),
            "trustCenterUrl": hp["trustCenterUrl"],
            "trustCenterPlatform": hp["homepageTrustPlatform"],
            "complianceBadges": hp["homepageComplianceBadges"],
            "hasSecurityTxt": False,
        })
    )

    ai_coro = (
        _probe_ai_readiness(http, base_origin)
        if cfg.check_ai_readiness
        else asyncio.sleep(0, result={
            "hasLlmsTxt": False,
            "llmsTxtUrl": None,
            "robotsAllowsGptBot": True,
            "robotsAllowsClaudeBot": True,
            "robotsAllowsPerplexityBot": True,
        })
    )

    sitemap_coro = (
        _probe_sitemap_freshness(http, base_origin, now=now)
        if cfg.check_sitemap_freshness
        else asyncio.sleep(0, result={
            "hasSitemap": False,
            "latestContentUpdateDate": None,
            "daysSinceLastUpdate": None,
            "activityStatus": "Unknown",
        })
    )

    pricing_resp, ats_data, trust_data, ai_data, sitemap_data = await asyncio.gather(
        pricing_coro, ats_coro, trust_coro, ai_coro, sitemap_coro
    )

    has_pricing_page = bool(hp["pricingUrl"]) or (
        pricing_resp.ok
        and "pricing" in pricing_resp.final_url.lower()
        and len(pricing_resp.text) > 500
    )
    resolved_pricing_url = pricing_resp.final_url if has_pricing_page else None

    if pricing_resp.ok and pricing_resp.text and has_pricing_page:
        gtm_refined = merge_pricing_page_signals(hp, pricing_resp.text)
    else:
        gtm_refined = {
            "hasFreeTierOrTrial": hp["hasFreeTierOrTrial"],
            "hasSelfServeSignup": hp["hasSelfServeSignup"],
            "hasEnterpriseMotion": hp["hasEnterpriseMotion"],
            "gtmMotion": hp["gtmMotion"],
        }

    record: dict[str, Any] = {
        "domain": domain,
        "apexDomain": apex_domain,
        "isReachable": True,
        "httpStatus": homepage_resp.status_code,
        "finalUrl": homepage_resp.final_url,
        "redirectDomain": redirect_domain,
        "usesHttps": homepage_resp.final_url.startswith("https://"),
        "responseTimeMs": homepage_resp.elapsed_ms,
        "pageTitle": hp["pageTitle"],
        "metaDescription": hp["metaDescription"],
        "htmlLang": hp["htmlLang"],
        # Pricing & GTM
        "hasPricingPage": has_pricing_page,
        "pricingUrl": resolved_pricing_url,
        **gtm_refined,
        # Hiring & ATS
        "careersUrl": hp["careersUrl"],
        **ats_data,
        # Trust & Compliance
        **trust_data,
        "complianceBadgesCsv": ", ".join(trust_data["complianceBadges"]),
        # DNS & Email & Hidden Internal SaaS Stack
        **dns_signals,
        "dnsHiddenSaasStackCsv": ", ".join(dns_signals["dnsHiddenSaasStack"]),
        # Web Tech Stack
        "techStack": hp["techStack"],
        "techStackCsv": ", ".join(hp["techStack"]),
        "paymentProviders": hp["paymentProviders"],
        "paymentProvidersCsv": ", ".join(hp["paymentProviders"]),
        "crmAndSupportTools": hp["crmAndSupportTools"],
        "crmAndSupportToolsCsv": ", ".join(hp["crmAndSupportTools"]),
        "analyticsTools": hp["analyticsTools"],
        "cmsOrFramework": hp["cmsOrFramework"],
        "cdnOrHosting": hp["cdnOrHosting"],
        # AI Readiness
        **ai_data,
        "hasJsonLdSchema": hp["hasJsonLdSchema"],
        "schemaTypes": hp["schemaTypes"],
        # Sitemap & Freshness
        **sitemap_data,
        "changelogUrl": hp["changelogUrl"],
        # Public Commercial Contacts & Socials
        "publicBusinessEmails": hp["publicBusinessEmails"],
        "publicBusinessEmailsCsv": ", ".join(hp["publicBusinessEmails"]),
        "linkedinCompanyUrl": hp["linkedinCompanyUrl"],
        "xTwitterUrl": hp["xTwitterUrl"],
        "githubOrgUrl": hp["githubOrgUrl"],
        "youtubeUrl": hp["youtubeUrl"],
        "discordUrl": hp["discordUrl"],
        "errorReason": None,
        "enrichedAt": timestamp,
    }

    record.update(compute_icp_score(record))
    return record
