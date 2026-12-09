"""Comprehensive offline unit tests for B2B Domain GTM & Buying-Intent Enricher."""

from __future__ import annotations

import asyncio
import json
import unittest
from datetime import datetime, timezone

from src.clients import DnsRecords, HttpResponse
from src.enricher import EnricherConfig, enrich_domain
from src.normalizer import deduplicate_domains, extract_apex_and_slug, normalize_domain
from src.parsers import (
    detect_compliance_badges,
    detect_trust_platform,
    parse_ats_jobs_payload,
    parse_dns_signals,
    parse_homepage_html,
    parse_robots_ai_policy,
    parse_sitemap_freshness,
)


class FakeHttpClient:
    """Deterministic mock HTTP client for full end-to-end offline testing."""

    def __init__(self, routes: dict[str, HttpResponse]) -> None:
        self._routes = routes

    async def get(
        self,
        url: str,
        *,
        max_bytes: int = 524288,
        timeout: float | None = None,
        follow_redirects: bool = True,
    ) -> HttpResponse:
        if url in self._routes:
            return self._routes[url]
        return HttpResponse(url=url, final_url=url, status_code=404, text="Not Found")


class FakeDnsClient:
    """Deterministic mock DNS client."""

    def __init__(self, records_by_domain: dict[str, DnsRecords]) -> None:
        self._records = records_by_domain

    async def lookup(self, domain: str) -> DnsRecords:
        return self._records.get(domain, DnsRecords())


class TestNormalizer(unittest.TestCase):
    def test_normalize_various_inputs(self) -> None:
        self.assertEqual(normalize_domain("https://www.Stripe.com/pricing?utm=1"), "stripe.com")
        self.assertEqual(normalize_domain("sales@Linear.app"), "linear.app")
        self.assertEqual(normalize_domain("  VERCEL.COM/docs "), "vercel.com")
        self.assertEqual(normalize_domain("app.acme.co.uk"), "app.acme.co.uk")
        self.assertIsNone(normalize_domain("not-a-domain"))
        self.assertIsNone(normalize_domain("127.0.0.1"))
        self.assertIsNone(normalize_domain(""))

    def test_extract_apex_and_slug(self) -> None:
        self.assertEqual(extract_apex_and_slug("app.stripe.com"), ("stripe.com", "stripe"))
        self.assertEqual(extract_apex_and_slug("portal.acme.co.uk"), ("acme.co.uk", "acme"))
        self.assertEqual(extract_apex_and_slug("linear.app"), ("linear.app", "linear"))

    def test_deduplicate_domains_preserves_order(self) -> None:
        valid, invalid = deduplicate_domains(
            [
                "https://www.stripe.com/pricing",
                "sales@stripe.com",
                "bad_input",
                "linear.app",
                "LINEAR.APP/",
            ]
        )
        self.assertEqual(valid, ["stripe.com", "linear.app"])
        self.assertEqual(invalid, ["bad_input"])


class TestParsers(unittest.TestCase):
    def test_parse_homepage_html_and_privacy_filter(self) -> None:
        html = """
        <!doctype html>
        <html lang="en">
        <head>
            <title>Acme Cloud — Enterprise AI Platform</title>
            <meta name="description" content="Build faster with Acme Cloud.">
            <script type="application/ld+json">
                {"@context":"https://schema.org","@type":"Organization","name":"Acme"}
            </script>
            <script src="https://js.stripe.com/v3/"></script>
            <script src="https://js.hs-scripts.com/12345.js"></script>
            <script src="https://app.posthog.com/static/array.js"></script>
        </head>
        <body>
            <a href="/pricing">Pricing</a>
            <a href="https://boards.greenhouse.io/acmecloud">Careers</a>
            <a href="https://trust.acmecloud.com">Trust Center</a>
            <a href="/changelog">Changelog</a>
            <a href="https://www.linkedin.com/company/acmecloud">LinkedIn</a>
            <a href="https://github.com/acmecloud">GitHub</a>
            <p>Start free today or Contact Sales for Enterprise SOC 2 Type II compliance.</p>
            <p>Reach us at sales@acmecloud.com or john.doe@acmecloud.com or security@acmecloud.com</p>
        </body>
        </html>
        """
        headers = {"server": "cloudflare", "x-vercel-id": "iad1::abc"}
        parsed = parse_homepage_html(html, "https://acmecloud.com/", headers)

        self.assertEqual(parsed["pageTitle"], "Acme Cloud — Enterprise AI Platform")
        self.assertEqual(parsed["htmlLang"], "en")
        self.assertEqual(parsed["pricingUrl"], "https://acmecloud.com/pricing")
        self.assertEqual(parsed["detectedAtsProvider"], "Greenhouse")
        self.assertEqual(parsed["detectedAtsSlug"], "acmecloud")
        self.assertEqual(parsed["gtmMotion"], "Hybrid PLG+Sales")
        self.assertIn("Stripe", parsed["paymentProviders"])
        self.assertIn("HubSpot", parsed["crmAndSupportTools"])
        self.assertIn("PostHog", parsed["analyticsTools"])
        self.assertIn("Cloudflare", parsed["cdnOrHosting"])
        self.assertIn("Vercel", parsed["cdnOrHosting"])
        self.assertEqual(parsed["schemaTypes"], ["Organization"])
        self.assertEqual(parsed["linkedinCompanyUrl"], "https://www.linkedin.com/company/acmecloud")
        self.assertEqual(parsed["githubOrgUrl"], "https://github.com/acmecloud")
        # Privacy check: personal email john.doe@ MUST be excluded, role emails kept
        self.assertIn("sales@acmecloud.com", parsed["publicBusinessEmails"])
        self.assertIn("security@acmecloud.com", parsed["publicBusinessEmails"])
        self.assertNotIn("john.doe@acmecloud.com", parsed["publicBusinessEmails"])

    def test_parse_dns_signals_and_hidden_saas(self) -> None:
        records = DnsRecords(
            mx=["1 aspmx.l.google.com", "5 alt1.aspmx.l.google.com"],
            txt=[
                "v=spf1 include:_spf.google.com include:sendgrid.net include:_spf.salesforce.com ~all",
                "openai-domain-verification=dv-abc123",
                "atlassian-domain-verification=xyz789",
                "slack-domain-verification=s123",
                "stripe-verification=st999",
            ],
            dmarc_txt=["v=DMARC1; p=reject; rua=mailto:dmarc@acmecloud.com"],
        )
        dns_out = parse_dns_signals(records)
        self.assertEqual(dns_out["emailProvider"], "Google Workspace")
        self.assertTrue(dns_out["hasSpf"])
        self.assertTrue(dns_out["hasDmarc"])
        self.assertEqual(dns_out["dmarcPolicy"], "reject")
        self.assertEqual(dns_out["emailSecurityScore"], 100)
        for tool in ("OpenAI", "Atlassian", "Slack", "Stripe", "SendGrid", "Salesforce"):
            self.assertIn(tool, dns_out["dnsHiddenSaasStack"])

    def test_parse_robots_ai_policy(self) -> None:
        robots = """
        User-agent: *
        Allow: /

        User-agent: GPTBot
        Disallow: /

        User-agent: ClaudeBot
        Allow: /
        """
        policy = parse_robots_ai_policy(robots)
        self.assertFalse(policy["robotsAllowsGptBot"])
        self.assertTrue(policy["robotsAllowsClaudeBot"])
        self.assertTrue(policy["robotsAllowsPerplexityBot"])

    def test_parse_sitemap_freshness(self) -> None:
        sitemap = """
        <urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
            <url><loc>https://acme.com/</loc><lastmod>2026-12-01T10:00:00Z</lastmod></url>
            <url><loc>https://acme.com/old</loc><lastmod>2024-05-01</lastmod></url>
        </urlset>
        """
        fixed_now = datetime(2026, 12, 9, 12, 0, tzinfo=timezone.utc)
        fresh = parse_sitemap_freshness(sitemap, now=fixed_now)
        self.assertEqual(fresh["latestContentUpdateDate"], "2026-12-01")
        self.assertEqual(fresh["daysSinceLastUpdate"], 8)
        self.assertEqual(fresh["activityStatus"], "Active (<30d)")

    def test_parse_ats_greenhouse_and_lever(self) -> None:
        gh_payload = {
            "jobs": [
                {"title": "Senior Backend Engineer", "departments": [{"name": "Engineering"}]},
                {"title": "Account Executive - Enterprise", "departments": [{"name": "Sales"}]},
                {"title": "Staff ML Engineer", "departments": [{"name": "AI Platform"}]},
                {"title": "Solutions Engineer", "departments": [{"name": "GTM"}]},
                {"title": "Office Coordinator", "departments": [{"name": "Operations"}]},
            ]
        }
        gh = parse_ats_jobs_payload("Greenhouse", gh_payload)
        assert gh is not None
        self.assertEqual(gh["openJobCount"], 5)
        self.assertEqual(gh["engineeringJobCount"], 3)  # includes Solutions Engineer
        self.assertEqual(gh["salesGtmJobCount"], 2)
        self.assertEqual(gh["hiringVelocitySignal"], "Moderate (5-19)")

    def test_trust_and_compliance_detection(self) -> None:
        blob = "Powered by Vanta. Certified SOC 2 Type II, ISO/IEC 27001, HIPAA and GDPR compliant."
        self.assertEqual(detect_trust_platform(blob), "Vanta")
        badges = detect_compliance_badges(blob)
        self.assertEqual(badges, ["SOC 2 Type II", "ISO 27001", "HIPAA", "GDPR"])


class TestEndToEndEnricher(unittest.TestCase):
    def test_enrich_hot_enterprise_domain(self) -> None:
        homepage_html = """
        <html lang="en">
        <head>
            <title>Acme AI</title>
            <script src="https://js.stripe.com/v3/"></script>
            <script src="https://widget.intercom.io/widget/abc"></script>
            <script type="application/ld+json">{"@type":"SoftwareApplication"}</script>
        </head>
        <body>
            <a href="/pricing">Pricing</a>
            <a href="https://boards.greenhouse.io/acmeai">Careers</a>
            <a href="https://trust.acmeai.com">Trust Center</a>
            <a href="https://www.linkedin.com/company/acmeai">LinkedIn</a>
            <p>Start free today or Book a Demo for Enterprise. Contact sales@acmeai.com</p>
        </body>
        </html>
        """
        gh_json = json.dumps(
            {
                "jobs": [
                    {"title": f"Senior Software Engineer #{i}", "departments": [{"name": "Engineering"}]}
                    for i in range(15)
                ]
                + [
                    {"title": f"Enterprise Account Executive #{i}", "departments": [{"name": "Sales"}]}
                    for i in range(7)
                ]
            }
        )
        routes = {
            "https://acmeai.com": HttpResponse(
                url="https://acmeai.com",
                final_url="https://acmeai.com/",
                status_code=200,
                headers={"server": "cloudflare"},
                text=homepage_html,
                elapsed_ms=110,
            ),
            "https://acmeai.com/pricing": HttpResponse(
                url="https://acmeai.com/pricing",
                final_url="https://acmeai.com/pricing",
                status_code=200,
                text="<html><body><h1>Pricing</h1><p>Free Plan $0/mo. Enterprise Custom Pricing. Contact Sales.</p></body></html>" + " " * 500,
            ),
            "https://boards-api.greenhouse.io/v1/boards/acmeai/jobs": HttpResponse(
                url="https://boards-api.greenhouse.io/v1/boards/acmeai/jobs",
                final_url="https://boards-api.greenhouse.io/v1/boards/acmeai/jobs",
                status_code=200,
                text=gh_json,
            ),
            "https://acmeai.com/.well-known/security.txt": HttpResponse(
                url="https://acmeai.com/.well-known/security.txt",
                final_url="https://acmeai.com/.well-known/security.txt",
                status_code=200,
                text="Contact: mailto:security@acmeai.com\nExpires: 2027-01-01T00:00:00Z\n",
            ),
            "https://trust.acmeai.com": HttpResponse(
                url="https://trust.acmeai.com",
                final_url="https://trust.acmeai.com",
                status_code=200,
                text="<html><body>Powered by Drata — SOC 2 Type II and ISO 27001 certified.</body></html>",
            ),
            "https://acmeai.com/llms.txt": HttpResponse(
                url="https://acmeai.com/llms.txt",
                final_url="https://acmeai.com/llms.txt",
                status_code=200,
                headers={"content-type": "text/plain"},
                text="# Acme AI\n> Enterprise workflow automation docs for LLMs.",
            ),
            "https://acmeai.com/robots.txt": HttpResponse(
                url="https://acmeai.com/robots.txt",
                final_url="https://acmeai.com/robots.txt",
                status_code=200,
                text="User-agent: *\nAllow: /\n",
            ),
            "https://acmeai.com/sitemap.xml": HttpResponse(
                url="https://acmeai.com/sitemap.xml",
                final_url="https://acmeai.com/sitemap.xml",
                status_code=200,
                text="<urlset><url><lastmod>2026-12-05</lastmod></url></urlset>",
            ),
        }
        dns = FakeDnsClient(
            {
                "acmeai.com": DnsRecords(
                    mx=["1 aspmx.l.google.com"],
                    txt=[
                        "v=spf1 include:_spf.google.com ~all",
                        "openai-domain-verification=123",
                        "slack-domain-verification=456",
                        "atlassian-domain-verification=789",
                    ],
                    dmarc_txt=["v=DMARC1; p=reject;"],
                )
            }
        )
        fixed_now = datetime(2026, 12, 9, 12, 0, tzinfo=timezone.utc)
        rec = asyncio.run(
            enrich_domain(
                "acmeai.com",
                FakeHttpClient(routes),
                dns,
                EnricherConfig(),
                now=fixed_now,
            )
        )

        self.assertTrue(rec["isReachable"])
        self.assertEqual(rec["gtmMotion"], "Hybrid PLG+Sales")
        self.assertEqual(rec["atsProvider"], "Greenhouse")
        self.assertEqual(rec["openJobCount"], 22)
        self.assertEqual(rec["engineeringJobCount"], 15)
        self.assertEqual(rec["salesGtmJobCount"], 7)
        self.assertTrue(rec["hasTrustCenter"])
        self.assertEqual(rec["trustCenterPlatform"], "Drata")
        self.assertIn("SOC 2 Type II", rec["complianceBadges"])
        self.assertTrue(rec["hasSecurityTxt"])
        self.assertEqual(rec["emailProvider"], "Google Workspace")
        self.assertTrue(rec["hasLlmsTxt"])
        self.assertEqual(rec["activityStatus"], "Active (<30d)")
        self.assertGreaterEqual(rec["icpScore"], 90)
        self.assertEqual(rec["icpTier"], "Tier 1 - Hot Enterprise/Growth")
        self.assertIn("Drata", rec["signalSummary"])

    def test_enrich_unreachable_domain_graceful(self) -> None:
        routes = {
            "https://dead.example": HttpResponse(
                url="https://dead.example",
                final_url="https://dead.example",
                status_code=None,
                error="ConnectTimeout: timed out",
            )
        }
        rec = asyncio.run(
            enrich_domain(
                "dead.example",
                FakeHttpClient(routes),
                FakeDnsClient({}),
                EnricherConfig(),
            )
        )
        self.assertFalse(rec["isReachable"])
        self.assertEqual(rec["icpScore"], 0)
        self.assertEqual(rec["icpTier"], "Unreachable / Parked")
        self.assertIn("ConnectTimeout", rec["errorReason"])


if __name__ == "__main__":
    unittest.main()
