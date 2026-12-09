"""Domain normalization, deduplication, and company slug extraction."""

from __future__ import annotations

import re
from urllib.parse import urlparse

MULTI_PART_TLDS = {
    "co.uk",
    "org.uk",
    "ac.uk",
    "gov.uk",
    "com.au",
    "net.au",
    "org.au",
    "co.nz",
    "co.jp",
    "ne.jp",
    "or.jp",
    "co.kr",
    "com.cn",
    "net.cn",
    "org.cn",
    "com.hk",
    "com.tw",
    "com.sg",
    "com.br",
    "com.mx",
    "co.in",
    "co.il",
    "co.za",
    "com.tr",
    "com.pl",
    "com.es",
    "com.ar",
    "com.co",
}

DOMAIN_LABEL_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")


def normalize_domain(raw: str) -> str | None:
    """Normalize a raw domain, URL, or email into a clean lowercase host domain.

    Examples:
        'https://www.Stripe.com/pricing?a=1' -> 'stripe.com'
        'sales@Linear.app' -> 'linear.app'
        '  VERCEL.COM/  ' -> 'vercel.com'
    """
    if not isinstance(raw, str):
        return None
    text = raw.strip().lower()
    if not text:
        return None

    # Handle email inputs like sales@stripe.com
    if "@" in text and "://" not in text:
        text = text.rsplit("@", 1)[-1].strip()

    # Parse URL or bare domain
    if "://" in text:
        parsed = urlparse(text)
        host = parsed.hostname or ""
    else:
        parsed = urlparse(f"https://{text}")
        host = parsed.hostname or ""

    host = host.strip().strip(".")
    if host.startswith("www.") and host.count(".") >= 2:
        host = host[4:]

    if not host or "." not in host or len(host) > 253:
        return None

    labels = host.split(".")
    if any(not DOMAIN_LABEL_RE.match(label) for label in labels):
        return None

    # Reject pure IPv4 strings
    if all(label.isdigit() for label in labels):
        return None

    return host


def extract_apex_and_slug(domain: str) -> tuple[str, str]:
    """Return (apex_domain, company_slug) for a normalized domain.

    Examples:
        'app.stripe.com' -> ('stripe.com', 'stripe')
        'acme.co.uk' -> ('acme.co.uk', 'acme')
        'linear.app' -> ('linear.app', 'linear')
    """
    parts = domain.split(".")
    if len(parts) >= 3 and ".".join(parts[-2:]) in MULTI_PART_TLDS:
        apex = ".".join(parts[-3:])
        slug = parts[-3]
    elif len(parts) >= 2:
        apex = ".".join(parts[-2:])
        slug = parts[-2]
    else:
        apex = domain
        slug = domain
    return apex, slug


def deduplicate_domains(raw_domains: list[str]) -> tuple[list[str], list[str]]:
    """Normalize and preserve order while deduplicating domains.

    Returns:
        (valid_unique_domains, invalid_raw_entries)
    """
    seen: set[str] = set()
    valid: list[str] = []
    invalid: list[str] = []

    for item in raw_domains:
        normalized = normalize_domain(item)
        if not normalized:
            if isinstance(item, str) and item.strip():
                invalid.append(item.strip())
            continue
        if normalized not in seen:
            seen.add(normalized)
            valid.append(normalized)

    return valid, invalid
