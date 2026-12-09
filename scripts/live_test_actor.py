"""Run a live cloud test of an Apify Actor and print dataset output + exact cost metrics."""

from __future__ import annotations

import json
import os
import sys
import urllib.request
from typing import Any


def _api(method: str, path: str, token: str, body: dict[str, Any] | None = None, timeout: int = 120) -> Any:
    url = f"https://api.apify.com/v2{path}"
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
    data = None
    if body is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def main() -> int:
    token = os.environ.get("APIFY_TOKEN", "").strip()
    if not token:
        print("APIFY_TOKEN required", file=sys.stderr)
        return 2

    me = _api("GET", "/users/me", token)
    username = me["data"]["username"]
    actor_slug = f"{username}~b2b-domain-gtm-enricher"

    run_input = {
        "domains": ["stripe.com", "linear.app", "vercel.com"],
        "checkAtsJobs": True,
        "checkTrustCenter": True,
        "checkAiReadiness": True,
        "checkSitemapFreshness": True,
        "maxConcurrency": 5,
        "requestTimeoutSecs": 12,
    }
    print(f"Triggering live cloud run for {actor_slug} ...")
    run_resp = _api(
        "POST",
        f"/acts/{actor_slug}/runs?memory=256&timeout=120&waitForFinish=120",
        token,
        run_input,
        timeout=150,
    )
    run_data = run_resp["data"]
    run_id = run_data["id"]
    status = run_data["status"]
    stats = run_data.get("stats") or {}
    usage_usd = run_data.get("usageTotalUsd")
    dataset_id = run_data["defaultDatasetId"]

    print(f"Run ID: {run_id}")
    print(f"Status: {status}")
    print(f"Duration: {stats.get('runTimeSecs')}s | ComputeUnits: {stats.get('computeUnits')} | UsageUSD: {usage_usd}")
    print(f"Run URL: https://console.apify.com/actors/runs/{run_id}")

    items = _api("GET", f"/datasets/{dataset_id}/items?format=json", token)
    print(f"\nReturned {len(items)} items:")
    for item in items:
        compact = {
            "domain": item.get("domain"),
            "isReachable": item.get("isReachable"),
            "httpStatus": item.get("httpStatus"),
            "gtmMotion": item.get("gtmMotion"),
            "pricingUrl": item.get("pricingUrl"),
            "atsProvider": item.get("atsProvider"),
            "openJobCount": item.get("openJobCount"),
            "engineeringJobCount": item.get("engineeringJobCount"),
            "salesGtmJobCount": item.get("salesGtmJobCount"),
            "hasTrustCenter": item.get("hasTrustCenter"),
            "trustCenterPlatform": item.get("trustCenterPlatform"),
            "complianceBadges": item.get("complianceBadges"),
            "hasSecurityTxt": item.get("hasSecurityTxt"),
            "emailProvider": item.get("emailProvider"),
            "dmarcPolicy": item.get("dmarcPolicy"),
            "dnsHiddenSaasStack": item.get("dnsHiddenSaasStack"),
            "techStack": item.get("techStack"),
            "hasLlmsTxt": item.get("hasLlmsTxt"),
            "activityStatus": item.get("activityStatus"),
            "latestContentUpdateDate": item.get("latestContentUpdateDate"),
            "icpScore": item.get("icpScore"),
            "icpTier": item.get("icpTier"),
            "signalSummary": item.get("signalSummary"),
        }
        print(json.dumps(compact, ensure_ascii=False, indent=2))

    return 0 if status == "SUCCEEDED" and len(items) == 3 else 1


if __name__ == "__main__":
    sys.exit(main())
