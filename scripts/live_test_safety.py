"""Run a live cloud test of Actor #2 (compliance_check mode) and print Console URL + exact cost."""

from __future__ import annotations

import json
import os
import sys
import time
import urllib.request
from typing import Any


def _api(method: str, path: str, token: str, body: dict[str, Any] | None = None, timeout: int = 120) -> Any:
    url = f"https://api.apify.com/v2{path}"
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
    data = None
    if body is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(body).encode("utf-8")
    last_exc: Exception | None = None
    for attempt in range(3):
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except Exception as exc:
            last_exc = exc
            if attempt < 2:
                time.sleep(1.5)
    assert last_exc is not None
    raise last_exc


def main() -> int:
    token = os.environ.get("APIFY_TOKEN", "").strip()
    if not token:
        print("APIFY_TOKEN required", file=sys.stderr)
        return 2

    me = _api("GET", "/users/me", token)
    username = me["data"]["username"]
    slug = f"{username}~eu-us-product-safety-recalls"
    actor = _api("GET", f"/acts/{slug}", token)["data"]
    print(f"Actor #2 Console URL: https://console.apify.com/actors/{actor['id']}")
    print(f"Actor #2 Publication URL: https://console.apify.com/actors/{actor['id']}/publication")

    run_input = {
        "mode": "compliance_check",
        "sources": ["eu_safety_gate", "us_fda_device", "us_fda_food", "us_cpsc"],
        "keywords": ["charger", "toy", "cosmetic"],
        "excludeMotorVehicles": True,
        "euWeeksBack": 4,
    }
    run_resp = _api(
        "POST",
        f"/acts/{slug}/runs?memory=256&timeout=120&waitForFinish=120",
        token,
        run_input,
        timeout=150,
    )
    run_data = run_resp["data"]
    stats = run_data.get("stats") or {}
    print(f"Run ID: {run_data['id']} | Status: {run_data['status']}")
    print(
        f"Duration: {stats.get('runTimeSecs')}s | ComputeUnits: {stats.get('computeUnits')} | "
        f"UsageUSD: {run_data.get('usageTotalUsd')}"
    )
    print(f"Run URL: https://console.apify.com/actors/runs/{run_data['id']}")

    items = _api("GET", f"/datasets/{run_data['defaultDatasetId']}/items?format=json", token)
    print(f"\nReturned {len(items)} compliance pre-check report(s):")
    for item in items:
        print(json.dumps({
            "query": item.get("query"),
            "complianceRiskScore": item.get("complianceRiskScore"),
            "riskTier": item.get("riskTier"),
            "totalMatches": item.get("totalMatches"),
            "euSafetyGateMatches": item.get("euSafetyGateMatches"),
            "usFdaMatches": item.get("usFdaMatches"),
            "usCpscMatches": item.get("usCpscMatches"),
            "topRiskTypes": item.get("topRiskTypes"),
            "violatedRegulations": item.get("violatedRegulations"),
            "summaryLine": item.get("summaryLine"),
        }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
