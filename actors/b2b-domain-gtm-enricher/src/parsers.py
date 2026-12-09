"""Pure, deterministic parsers for HTML, DNS, robots.txt, sitemaps, Trust Centers, and ATS feeds."""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from html.parser import HTMLParser
from typing import Any
from urllib.parse import urljoin, urlparse

from .clients import DnsRecords

# Strictly role-based commercial/business email prefixes (excludes personal PII emails)
ALLOWED_CORPORATE_EMAIL_PREFIXES = {
    "sales",
    "hello",
    "hi",
    "contact",
    "info",
    "support",
    "help",
    "partners",
    "partnerships",
    "press",
    "media",
    "security",
    "privacy",
    "legal",
    "billing",
    "enterprise",
    "team",
    "business",
    "inquiries",
    "careers",
    "jobs",
    "recruiting",
}

EMAIL_RE = re.compile(r"\b([a-z0-9._%+-]{2,64})@([a-z0-9.-]+\.[a-z]{2,24})\b", re.IGNORECASE)

# Tech fingerprinting rules: (Tool Name, Category, Regex Pattern against HTML + headers)
TECH_FINGERPRINTS: list[tuple[str, str, re.Pattern[str]]] = [
    # Payment & Billing
    ("Stripe", "payment", re.compile(r"js\.stripe\.com|stripe\.com/v3|checkout\.stripe\.com", re.I)),
    ("Paddle", "payment", re.compile(r"cdn\.paddle\.com|paddle\.js|paddle\.com/checkout", re.I)),
    ("Chargebee", "payment", re.compile(r"js\.chargebee\.com|chargebee\.com", re.I)),
    ("Braintree", "payment", re.compile(r"js\.braintreegateway\.com|braintree-web", re.I)),
    ("Adyen", "payment", re.compile(r"checkoutshopper-live\.adyen\.com|adyen\.js", re.I)),
    ("Recurly", "payment", re.compile(r"js\.recurly\.com", re.I)),
    # CRM & Support
    ("HubSpot", "crm", re.compile(r"js\.hs-scripts\.com|js\.hsforms\.net|hubspot\.com|hs-analytics", re.I)),
    ("Intercom", "crm", re.compile(r"widget\.intercom\.io|intercomcdn\.com|window\.intercomSettings", re.I)),
    ("Zendesk", "crm", re.compile(r"static\.zdassets\.com|zendesk\.com/embeddable|zopim", re.I)),
    ("Drift", "crm", re.compile(r"js\.driftt\.com", re.I)),
    ("Crisp", "crm", re.compile(r"client\.crisp\.chat", re.I)),
    ("Front", "crm", re.compile(r"chat-assets\.frontapp\.com", re.I)),
    ("Salesforce", "crm", re.compile(r"force\.com|pardot\.com|salesforce\.com/servlet", re.I)),
    ("Marketo", "crm", re.compile(r"munchkin\.marketo\.net|mktoresp\.com", re.I)),
    # Analytics & GTM Data
    ("Segment", "analytics", re.compile(r"cdn\.segment\.com/analytics\.js|api\.segment\.io", re.I)),
    ("PostHog", "analytics", re.compile(r"app\.posthog\.com|us\.i\.posthog\.com|eu\.i\.posthog\.com|posthog-js", re.I)),
    ("Mixpanel", "analytics", re.compile(r"cdn\.mxpnl\.com|mixpanel\.com", re.I)),
    ("Amplitude", "analytics", re.compile(r"cdn\.amplitude\.com|api2\.amplitude\.com", re.I)),
    ("Google Analytics 4", "analytics", re.compile(r"googletagmanager\.com/gtag/js|G-[A-Z0-9]{8,12}", re.I)),
    ("Google Tag Manager", "analytics", re.compile(r"googletagmanager\.com/gtm\.js|GTM-[A-Z0-9]{5,10}", re.I)),
    ("Clearbit", "analytics", re.compile(r"tag\.clearbitscripts\.com|reveal\.clearbit\.com", re.I)),
    ("6sense", "analytics", re.compile(r"j\.6sc\.co|6sense\.com", re.I)),
    ("Plausible", "analytics", re.compile(r"plausible\.io/js/", re.I)),
    ("Hotjar", "analytics", re.compile(r"static\.hotjar\.com", re.I)),
    # CMS & Frameworks
    ("Next.js", "cms", re.compile(r"__NEXT_DATA__|/_next/static/", re.I)),
    ("Webflow", "cms", re.compile(r"assets\.website-files\.com|cdn\.prod\.website-files\.com|data-wf-site", re.I)),
    ("Shopify", "cms", re.compile(r"cdn\.shopify\.com|Shopify\.theme|myshopify\.com", re.I)),
    ("WordPress", "cms", re.compile(r"/wp-content/|/wp-includes/|content=\"WordPress", re.I)),
    ("Framer", "cms", re.compile(r"framerusercontent\.com|content=\"Framer", re.I)),
    ("Ghost", "cms", re.compile(r"content=\"Ghost\s|ghost-portal", re.I)),
    ("Nuxt", "cms", re.compile(r"__NUXT__|/_nuxt/", re.I)),
    ("Squarespace", "cms", re.compile(r"static1\.squarespace\.com", re.I)),
    ("Wix", "cms", re.compile(r"static\.wixstatic\.com", re.I)),
    # CDN & Hosting
    ("Cloudflare", "cdn", re.compile(r"cf-ray:|__cf_bm|cdnjs\.cloudflare\.com|server:\s*cloudflare", re.I)),
    ("Vercel", "cdn", re.compile(r"x-vercel-id:|server:\s*vercel", re.I)),
    ("Netlify", "cdn", re.compile(r"x-nf-request-id:|server:\s*netlify", re.I)),
    ("AWS CloudFront", "cdn", re.compile(r"x-amz-cf-id:|via:.*cloudfront", re.I)),
    ("Fastly", "cdn", re.compile(r"x-served-by:.*cache-|fastly-debug", re.I)),
]

DNS_TXT_SAAS_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("OpenAI", re.compile(r"openai-domain-verification=", re.I)),
    ("Anthropic", re.compile(r"anthropic-domain-verification=", re.I)),
    ("Google Workspace", re.compile(r"google-site-verification=", re.I)),
    ("Microsoft 365", re.compile(r"MS=ms\d+", re.I)),
    ("Atlassian", re.compile(r"atlassian-domain-verification=", re.I)),
    ("Slack", re.compile(r"slack-domain-verification=", re.I)),
    ("Notion", re.compile(r"notion-domain-verification=", re.I)),
    ("Stripe", re.compile(r"stripe-verification=", re.I)),
    ("HubSpot", re.compile(r"hubspot-developer-verification=|include:.*hubspot", re.I)),
    ("Salesforce", re.compile(r"include:_spf\.salesforce\.com|salesforce-domain-verification", re.I)),
    ("Zendesk", re.compile(r"include:mail\.zendesk\.com|zendeskverification", re.I)),
    ("DocuSign", re.compile(r"docusign=", re.I)),
    ("Miro", re.compile(r"miro-verification=", re.I)),
    ("Figma", re.compile(r"figma-domain-verification=", re.I)),
    ("Zoom", re.compile(r"ZOOM_verify_", re.I)),
    ("Dropbox", re.compile(r"dropbox-domain-verification=", re.I)),
    ("Adobe", re.compile(r"adobe-idp-site-verification=", re.I)),
    ("Apple Business", re.compile(r"apple-domain-verification=", re.I)),
    ("GitHub", re.compile(r"github-domain-verification=|globalsign-domain-verification", re.I)),
    ("SendGrid", re.compile(r"include:sendgrid\.net", re.I)),
    ("Amazon SES", re.compile(r"include:amazonses\.com|amazonses:", re.I)),
    ("Mailgun", re.compile(r"include:mailgun\.org", re.I)),
    ("Postmark", re.compile(r"include:spf\.mtasv\.net", re.I)),
    ("Intercom", re.compile(r"include:.*intercom\.io", re.I)),
    ("Canva", re.compile(r"canva-site-verification=", re.I)),
    ("Linear", re.compile(r"linear-domain-verification=", re.I)),
    ("Vercel", re.compile(r"vc-domain-verify=", re.I)),
]

TRUST_PLATFORM_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("Vanta", re.compile(r"trust\.vanta\.com|app\.vanta\.com|vanta\.com/trust|powered by vanta", re.I)),
    ("Drata", re.compile(r"app\.drata\.com|trust\.drata\.com|drata\.com/trust|powered by drata", re.I)),
    ("SafeBase", re.compile(r"safebase\.io|trust\.safebase|powered by safebase", re.I)),
    ("Secureframe", re.compile(r"trust\.secureframe\.com|secureframe\.com/trust", re.I)),
    ("Sprinto", re.compile(r"sprinto\.com|trust\.sprinto", re.I)),
    ("Conveyor", re.compile(r"conveyor\.com|app\.conveyor", re.I)),
    ("Whistic", re.compile(r"whistic\.com", re.I)),
    ("Hyperproof", re.compile(r"hyperproof\.io", re.I)),
    ("OneTrust", re.compile(r"onetrust\.com", re.I)),
]

COMPLIANCE_BADGE_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("SOC 2 Type II", re.compile(r"\bSOC\s*2\s*Type\s*(?:II|2)\b", re.I)),
    ("SOC 2", re.compile(r"\bSOC\s*2\b", re.I)),
    ("ISO 27001", re.compile(r"\bISO(?:/IEC)?\s*27001\b", re.I)),
    ("ISO 42001", re.compile(r"\bISO(?:/IEC)?\s*42001\b", re.I)),
    ("HIPAA", re.compile(r"\bHIPAA\b")),
    ("GDPR", re.compile(r"\bGDPR\b")),
    ("PCI DSS", re.compile(r"\bPCI[\s-]*DSS\b", re.I)),
    ("FedRAMP", re.compile(r"\bFedRAMP\b", re.I)),
    ("CCPA", re.compile(r"\bCCPA\b")),
]

ATS_URL_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("Greenhouse", re.compile(r"(?:boards|job-boards)\.greenhouse\.io/([a-z0-9_-]+)", re.I)),
    ("Lever", re.compile(r"jobs\.lever\.co/([a-z0-9_-]+)", re.I)),
    ("Ashby", re.compile(r"jobs\.ashbyhq\.com/([a-z0-9_.-]+)", re.I)),
    ("Workable", re.compile(r"apply\.workable\.com/([a-z0-9_-]+)", re.I)),
    ("Workday", re.compile(r"([a-z0-9-]+)\.wd\d+\.myworkdayjobs\.com", re.I)),
    ("BambooHR", re.compile(r"([a-z0-9-]+)\.bamboohr\.com/careers", re.I)),
    ("SmartRecruiters", re.compile(r"jobs\.smartrecruiters\.com/([a-z0-9_-]+)", re.I)),
    ("Rippling", re.compile(r"ats\.rippling\.com/([a-z0-9_-]+)", re.I)),
]

FREE_TRIAL_RE = re.compile(
    r"\b(free\s+(?:plan|tier|trial|forever|account)|start\s+(?:for\s+)?free|try\s+(?:it\s+)?free|get\s+started\s+free|\$0\s*/\s*mo)\b",
    re.I,
)
SELF_SERVE_RE = re.compile(
    r"\b(sign\s*up|create\s+(?:free\s+)?account|get\s+started|start\s+building|try\s+now)\b",
    re.I,
)
ENTERPRISE_RE = re.compile(
    r"\b(contact\s+sales|book\s+a\s+demo|request\s+a\s+demo|schedule\s+a\s+demo|talk\s+to\s+sales|custom\s+pricing|enterprise\s+plan)\b",
    re.I,
)

ENG_ROLE_RE = re.compile(
    r"\b(engineer|developer|software|backend|frontend|fullstack|devops|sre|infrastructure|platform|ml|ai|machine learning|data scientist|architect|security)\b",
    re.I,
)
SALES_GTM_ROLE_RE = re.compile(
    r"\b(sales|account executive|\bae\b|sdr|bdr|growth|marketing|revenue|revops|customer success|solutions engineer|partnerships|gtm|go-to-market|business development)\b",
    re.I,
)


class _SimpleHtmlExtractor(HTMLParser):
    """Zero-dependency HTML fallback parser matching BeautifulSoup extraction."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.in_title = False
        self.in_json_ld = False
        self.in_ignored = False
        self.title_parts: list[str] = []
        self.text_parts: list[str] = []
        self.json_ld_blocks: list[str] = []
        self._current_json_ld: list[str] = []
        self.links: list[tuple[str, str]] = []
        self._current_href: str | None = None
        self._current_link_text: list[str] = []
        self.meta_description: str | None = None
        self.html_lang: str | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr_map = {k.lower(): (v or "") for k, v in attrs}
        t = tag.lower()
        if t == "html" and attr_map.get("lang") and not self.html_lang:
            self.html_lang = attr_map["lang"].strip()[:16]
        elif t == "title":
            self.in_title = True
        elif t == "meta":
            name = attr_map.get("name", "").lower()
            prop = attr_map.get("property", "").lower()
            if (name == "description" or prop == "og:description") and not self.meta_description:
                content = attr_map.get("content", "").strip()
                if content:
                    self.meta_description = content[:300]
        elif t == "script":
            if "ld+json" in attr_map.get("type", "").lower():
                self.in_json_ld = True
                self._current_json_ld = []
            else:
                self.in_ignored = True
        elif t == "style":
            self.in_ignored = True
        elif t == "a" and attr_map.get("href"):
            self._current_href = attr_map["href"].strip()
            self._current_link_text = []

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t == "title":
            self.in_title = False
        elif t == "script":
            if self.in_json_ld:
                self.json_ld_blocks.append("".join(self._current_json_ld).strip())
                self.in_json_ld = False
            self.in_ignored = False
        elif t == "style":
            self.in_ignored = False
        elif t == "a" and self._current_href is not None:
            self.links.append((self._current_href, " ".join(self._current_link_text).strip()))
            self._current_href = None
            self._current_link_text = []

    def handle_data(self, data: str) -> None:
        if self.in_title:
            self.title_parts.append(data)
        elif self.in_json_ld:
            self._current_json_ld.append(data)
        elif not self.in_ignored:
            cleaned = data.strip()
            if cleaned:
                self.text_parts.append(cleaned)
                if self._current_href is not None:
                    self._current_link_text.append(cleaned)


def _extract_json_ld_types(blocks: list[str]) -> list[str]:
    types: list[str] = []

    def _walk(obj: Any) -> None:
        if isinstance(obj, dict):
            t = obj.get("@type")
            if isinstance(t, str) and t not in types:
                types.append(t)
            elif isinstance(t, list):
                for item in t:
                    if isinstance(item, str) and item not in types:
                        types.append(item)
            for v in obj.values():
                if isinstance(v, (dict, list)):
                    _walk(v)
        elif isinstance(obj, list):
            for item in obj:
                _walk(item)

    for block in blocks[:15]:
        try:
            parsed = json.loads(block)
            _walk(parsed)
        except Exception:
            continue
    return types[:12]


def parse_homepage_html(
    html: str,
    base_url: str,
    headers: dict[str, str],
) -> dict[str, Any]:
    """Parse homepage HTML + response headers into structured commercial signals."""
    extractor = _SimpleHtmlExtractor()
    try:
        extractor.feed(html)
    except Exception:
        pass

    title = " ".join("".join(extractor.title_parts).split())[:200] or None
    visible_text = " ".join(extractor.text_parts)
    header_blob = "\n".join(f"{k}: {v}" for k, v in headers.items())
    fingerprint_blob = f"{header_blob}\n{html}"

    # Tech stack fingerprinting
    tech_all: list[str] = []
    payments: list[str] = []
    crm: list[str] = []
    analytics: list[str] = []
    cms: list[str] = []
    cdn: list[str] = []
    cat_map = {
        "payment": payments,
        "crm": crm,
        "analytics": analytics,
        "cms": cms,
        "cdn": cdn,
    }
    for name, category, pattern in TECH_FINGERPRINTS:
        if pattern.search(fingerprint_blob):
            if name not in tech_all:
                tech_all.append(name)
            bucket = cat_map[category]
            if name not in bucket:
                bucket.append(name)

    # Link discovery (pricing, careers, trust center, changelog, socials, ATS links)
    pricing_url: str | None = None
    careers_url: str | None = None
    trust_url: str | None = None
    changelog_url: str | None = None
    ats_provider: str | None = None
    ats_slug: str | None = None

    linkedin_url: str | None = None
    x_url: str | None = None
    github_url: str | None = None
    youtube_url: str | None = None
    discord_url: str | None = None

    base_host = (urlparse(base_url).hostname or "").lower()

    for raw_href, link_text in extractor.links:
        if not raw_href or raw_href.startswith(("#", "javascript:", "tel:")):
            continue
        if raw_href.lower().startswith("mailto:"):
            continue
        abs_url = urljoin(base_url, raw_href)
        parsed = urlparse(abs_url)
        href_lower = abs_url.lower()
        path_lower = parsed.path.lower()
        text_lower = link_text.lower()
        host_lower = (parsed.hostname or "").lower()

        # ATS direct link detection
        if not ats_provider:
            for provider, pat in ATS_URL_PATTERNS:
                m = pat.search(abs_url)
                if m:
                    ats_provider = provider
                    ats_slug = m.group(1)
                    if not careers_url:
                        careers_url = abs_url
                    break

        # Pricing link
        if not pricing_url and (
            re.search(r"/(pricing|plans)(/|$)", path_lower)
            or text_lower in {"pricing", "plans", "plans & pricing"}
        ):
            if host_lower.endswith(base_host.removeprefix("www.")):
                pricing_url = abs_url

        # Careers link
        if not careers_url and (
            re.search(r"/(careers|jobs|hiring|work-with-us)(/|$)", path_lower)
            or text_lower in {"careers", "jobs", "we're hiring", "join us"}
        ):
            careers_url = abs_url

        # Trust / Security portal link
        if not trust_url and (
            re.search(r"(^|\.)(trust|security)\.", host_lower)
            or re.search(r"/(trust|trust-center|security|compliance)(/|$)", path_lower)
            or any(k in href_lower for k in ("vanta.com", "drata.com", "safebase.io", "secureframe.com"))
            or text_lower in {"trust", "trust center", "security"}
        ):
            trust_url = abs_url

        # Changelog / Blog / Updates link
        if not changelog_url and (
            re.search(r"/(changelog|releases|updates|whats-new)(/|$)", path_lower)
            or text_lower in {"changelog", "releases", "what's new"}
        ):
            if host_lower.endswith(base_host.removeprefix("www.")):
                changelog_url = abs_url

        # Official social links
        if not linkedin_url and "linkedin.com/company/" in href_lower:
            linkedin_url = abs_url.split("?")[0]
        elif not x_url and re.search(r"^https?://(?:www\.)?(?:x\.com|twitter\.com)/[a-z0-9_]+/?$", href_lower):
            if not any(bad in href_lower for bad in ("/intent/", "/share", "/home")):
                x_url = abs_url.split("?")[0]
        elif not github_url and re.search(r"^https?://(?:www\.)?github\.com/[a-z0-9_.-]+/?$", href_lower):
            github_url = abs_url.split("?")[0]
        elif not youtube_url and ("youtube.com/@" in href_lower or "youtube.com/c/" in href_lower or "youtube.com/channel/" in href_lower):
            youtube_url = abs_url.split("?")[0]
        elif not discord_url and ("discord.gg/" in href_lower or "discord.com/invite/" in href_lower):
            discord_url = abs_url.split("?")[0]

    # Public role-based business emails ONLY (zero personal PII)
    public_emails: list[str] = []
    for prefix, email_domain in EMAIL_RE.findall(html):
        prefix_l = prefix.lower()
        domain_l = email_domain.lower()
        if prefix_l in ALLOWED_CORPORATE_EMAIL_PREFIXES:
            if any(ext in domain_l for ext in (".png", ".jpg", ".svg", ".webp", ".css", ".js")):
                continue
            addr = f"{prefix_l}@{domain_l}"
            if addr not in public_emails:
                public_emails.append(addr)

    # GTM motion detection from visible text + links
    has_free = bool(FREE_TRIAL_RE.search(visible_text))
    has_self_serve = bool(SELF_SERVE_RE.search(visible_text)) or any(
        re.search(r"/(signup|sign-up|register|get-started)(/|$)", u.lower())
        for u, _ in extractor.links
    )
    has_enterprise = bool(ENTERPRISE_RE.search(visible_text)) or any(
        re.search(r"/(demo|contact-sales|enterprise)(/|$)", u.lower())
        for u, _ in extractor.links
    )

    gtm_motion = classify_gtm_motion(has_free, has_self_serve, has_enterprise)
    schema_types = _extract_json_ld_types(extractor.json_ld_blocks)

    # Trust & compliance signals already visible on homepage
    trust_platform = detect_trust_platform(html)
    compliance_badges = detect_compliance_badges(visible_text)

    return {
        "pageTitle": title,
        "metaDescription": extractor.meta_description,
        "htmlLang": extractor.html_lang,
        "pricingUrl": pricing_url,
        "careersUrl": careers_url,
        "trustCenterUrl": trust_url,
        "changelogUrl": changelog_url,
        "detectedAtsProvider": ats_provider,
        "detectedAtsSlug": ats_slug,
        "hasFreeTierOrTrial": has_free,
        "hasSelfServeSignup": has_self_serve,
        "hasEnterpriseMotion": has_enterprise,
        "gtmMotion": gtm_motion,
        "techStack": tech_all,
        "paymentProviders": payments,
        "crmAndSupportTools": crm,
        "analyticsTools": analytics,
        "cmsOrFramework": cms,
        "cdnOrHosting": cdn,
        "hasJsonLdSchema": len(schema_types) > 0,
        "schemaTypes": schema_types,
        "homepageTrustPlatform": trust_platform,
        "homepageComplianceBadges": compliance_badges,
        "publicBusinessEmails": public_emails[:5],
        "linkedinCompanyUrl": linkedin_url,
        "xTwitterUrl": x_url,
        "githubOrgUrl": github_url,
        "youtubeUrl": youtube_url,
        "discordUrl": discord_url,
    }


def classify_gtm_motion(
    has_free_tier_or_trial: bool,
    has_self_serve_signup: bool,
    has_enterprise_motion: bool,
) -> str:
    plg = has_free_tier_or_trial or has_self_serve_signup
    if plg and has_enterprise_motion:
        return "Hybrid PLG+Sales"
    if plg:
        return "PLG"
    if has_enterprise_motion:
        return "Sales-Led"
    return "Unknown"


def merge_pricing_page_signals(homepage_signals: dict[str, Any], pricing_html: str) -> dict[str, Any]:
    """Refine GTM motion using actual pricing page copy."""
    extractor = _SimpleHtmlExtractor()
    try:
        extractor.feed(pricing_html)
    except Exception:
        pass
    text = " ".join(extractor.text_parts)
    has_free = homepage_signals["hasFreeTierOrTrial"] or bool(FREE_TRIAL_RE.search(text))
    has_self_serve = homepage_signals["hasSelfServeSignup"] or bool(SELF_SERVE_RE.search(text))
    has_enterprise = homepage_signals["hasEnterpriseMotion"] or bool(ENTERPRISE_RE.search(text))
    return {
        "hasFreeTierOrTrial": has_free,
        "hasSelfServeSignup": has_self_serve,
        "hasEnterpriseMotion": has_enterprise,
        "gtmMotion": classify_gtm_motion(has_free, has_self_serve, has_enterprise),
    }


def detect_trust_platform(text: str) -> str | None:
    for name, pattern in TRUST_PLATFORM_PATTERNS:
        if pattern.search(text):
            return name
    return None


def detect_compliance_badges(text: str) -> list[str]:
    badges: list[str] = []
    for name, pattern in COMPLIANCE_BADGE_PATTERNS:
        if pattern.search(text):
            if name == "SOC 2" and "SOC 2 Type II" in badges:
                continue
            badges.append(name)
    return badges


def parse_dns_signals(records: DnsRecords) -> dict[str, Any]:
    """Analyze MX, TXT, and DMARC records for email posture and hidden internal SaaS stack."""
    mx_blob = " ".join(records.mx).lower()
    if not records.mx:
        email_provider = "None"
    elif "google.com" in mx_blob or "googlemail.com" in mx_blob:
        email_provider = "Google Workspace"
    elif "mail.protection.outlook.com" in mx_blob or "outlook.com" in mx_blob:
        email_provider = "Microsoft 365"
    elif "pphosted.com" in mx_blob or "proofpoint" in mx_blob:
        email_provider = "Proofpoint"
    elif "mimecast.com" in mx_blob:
        email_provider = "Mimecast"
    elif "protonmail.ch" in mx_blob:
        email_provider = "ProtonMail"
    elif "zoho.com" in mx_blob or "zoho.eu" in mx_blob:
        email_provider = "Zoho Mail"
    elif "messagingengine.com" in mx_blob:
        email_provider = "Fastmail"
    elif "mx.cloudflare.net" in mx_blob:
        email_provider = "Cloudflare Email Routing"
    else:
        email_provider = "Self-Hosted / Other"

    txt_blob = "\n".join(records.txt)
    has_spf = bool(re.search(r"v=spf1\b", txt_blob, re.I))

    dmarc_blob = "\n".join(records.dmarc_txt)
    has_dmarc = bool(re.search(r"v=dmarc1\b", dmarc_blob, re.I))
    dmarc_policy: str | None = None
    if has_dmarc:
        m = re.search(r"\bp=(reject|quarantine|none)\b", dmarc_blob, re.I)
        if m:
            dmarc_policy = m.group(1).lower()

    # Email security score (0-100)
    sec_score = 0
    if records.mx:
        sec_score += 20
    if has_spf:
        sec_score += 30
    if has_dmarc:
        sec_score += 25
        if dmarc_policy == "reject":
            sec_score += 25
        elif dmarc_policy == "quarantine":
            sec_score += 15
        elif dmarc_policy == "none":
            sec_score += 5

    hidden_saas: list[str] = []
    for name, pattern in DNS_TXT_SAAS_PATTERNS:
        if pattern.search(txt_blob) and name not in hidden_saas:
            hidden_saas.append(name)

    return {
        "hasMx": len(records.mx) > 0,
        "emailProvider": email_provider,
        "hasSpf": has_spf,
        "hasDmarc": has_dmarc,
        "dmarcPolicy": dmarc_policy,
        "emailSecurityScore": sec_score,
        "dnsHiddenSaasStack": hidden_saas,
    }


def parse_robots_ai_policy(robots_txt: str) -> dict[str, bool]:
    """Parse robots.txt to determine whether major AI crawlers are allowed."""
    rules: dict[str, list[tuple[str, str]]] = {}
    current_agents: list[str] = []

    for raw_line in robots_txt.splitlines():
        line = raw_line.split("#", 1)[0].strip()
        if not line or ":" not in line:
            continue
        key, val = line.split(":", 1)
        key = key.strip().lower()
        val = val.strip()
        if key == "user-agent":
            agent = val.lower()
            if not current_agents or rules.get(current_agents[-1]):
                current_agents = [agent]
            else:
                current_agents.append(agent)
            rules.setdefault(agent, [])
        elif key in {"allow", "disallow"} and current_agents:
            for agent in current_agents:
                rules.setdefault(agent, []).append((key, val))

    def _is_allowed(bot_name: str) -> bool:
        bot_key = bot_name.lower()
        agent_rules = rules.get(bot_key)
        if agent_rules is None:
            agent_rules = rules.get("*", [])
        if not agent_rules:
            return True
        # Check root "/" rules; specific Allow: / overrides Disallow: /
        disallows_root = any(k == "disallow" and v == "/" for k, v in agent_rules)
        allows_root = any(k == "allow" and v == "/" for k, v in agent_rules)
        if allows_root:
            return True
        return not disallows_root

    return {
        "robotsAllowsGptBot": _is_allowed("GPTBot"),
        "robotsAllowsClaudeBot": _is_allowed("ClaudeBot"),
        "robotsAllowsPerplexityBot": _is_allowed("PerplexityBot"),
    }


def parse_sitemap_freshness(
    sitemap_xml: str,
    *,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Extract the most recent <lastmod> timestamp from sitemap XML."""
    now_dt = now or datetime.now(timezone.utc)
    dates: list[datetime] = []

    for match in re.findall(r"<lastmod>\s*([^<\s]+)\s*</lastmod>", sitemap_xml, re.I)[:300]:
        dt = _parse_iso_date(match)
        if dt and dt <= now_dt.replace(year=now_dt.year + 1):
            dates.append(dt)

    if not dates:
        return {
            "latestContentUpdateDate": None,
            "daysSinceLastUpdate": None,
            "activityStatus": "Unknown",
        }

    latest = max(dates)
    delta_days = max(0, (now_dt - latest).days)

    if delta_days <= 30:
        status = "Active (<30d)"
    elif delta_days <= 90:
        status = "Warm (30-90d)"
    elif delta_days <= 365:
        status = "Stale (90-365d)"
    else:
        status = "Dormant (>365d)"

    return {
        "latestContentUpdateDate": latest.strftime("%Y-%m-%d"),
        "daysSinceLastUpdate": delta_days,
        "activityStatus": status,
    }


def _parse_iso_date(raw: str) -> datetime | None:
    cleaned = raw.strip()
    if cleaned.endswith("Z"):
        cleaned = cleaned[:-1] + "+00:00"
    for candidate in (cleaned, cleaned[:10]):
        try:
            dt = datetime.fromisoformat(candidate)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt.astimezone(timezone.utc)
        except ValueError:
            continue
    return None


def parse_ats_jobs_payload(provider: str, payload: Any) -> dict[str, Any] | None:
    """Parse public JSON responses from Greenhouse, Lever, Ashby, or Workable."""
    titles: list[str] = []

    if provider == "Greenhouse" and isinstance(payload, dict):
        jobs = payload.get("jobs")
        if not isinstance(jobs, list):
            return None
        for job in jobs:
            if isinstance(job, dict):
                t = str(job.get("title") or "")
                depts = " ".join(
                    str(d.get("name", "")) for d in (job.get("departments") or []) if isinstance(d, dict)
                )
                titles.append(f"{t} {depts}".strip())

    elif provider == "Lever" and isinstance(payload, list):
        for job in payload:
            if isinstance(job, dict):
                t = str(job.get("text") or "")
                cats = job.get("categories") or {}
                dept = str(cats.get("department") or cats.get("team") or "") if isinstance(cats, dict) else ""
                titles.append(f"{t} {dept}".strip())

    elif provider == "Ashby" and isinstance(payload, dict):
        jobs = payload.get("jobs")
        if not isinstance(jobs, list):
            return None
        for job in jobs:
            if isinstance(job, dict):
                t = str(job.get("title") or "")
                dept = str(job.get("department") or job.get("team") or "")
                titles.append(f"{t} {dept}".strip())

    elif provider == "Workable" and isinstance(payload, dict):
        jobs = payload.get("jobs")
        if not isinstance(jobs, list):
            return None
        for job in jobs:
            if isinstance(job, dict):
                t = str(job.get("title") or "")
                dept = str(job.get("department") or "")
                titles.append(f"{t} {dept}".strip())
    else:
        return None

    open_count = len(titles)
    eng_count = sum(1 for item in titles if ENG_ROLE_RE.search(item))
    sales_count = sum(1 for item in titles if SALES_GTM_ROLE_RE.search(item))

    if open_count >= 20:
        velocity = "High (20+)"
    elif open_count >= 5:
        velocity = "Moderate (5-19)"
    elif open_count >= 1:
        velocity = "Light (1-4)"
    else:
        velocity = "None"

    return {
        "atsProvider": provider,
        "openJobCount": open_count,
        "engineeringJobCount": eng_count,
        "salesGtmJobCount": sales_count,
        "isActivelyHiring": open_count > 0,
        "hiringVelocitySignal": velocity,
    }
