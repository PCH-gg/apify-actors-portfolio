"""Daily Apify Cloud smoke checker & optional Feishu/DingTalk/Slack webhook notifier.

Uses Python standard library only so it runs cleanly in GitHub Actions or any VPS.
"""

from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
from typing import Any

SMOKE_SPECS: list[dict[str, Any]] = [
    {
        "actor_name": "b2b-domain-gtm-enricher",
        "input": {
            "domains": ["stripe.com", "linear.app"],
            "checkAtsJobs": True,
            "checkTrustCenter": True,
            "checkAiReadiness": True,
            "checkSitemapFreshness": True,
            "maxConcurrency": 4,
            "requestTimeoutSecs": 12,
        },
        "expected_min_items": 2,
        "required_fields": [
            "domain",
            "isReachable",
            "gtmMotion",
            "emailProvider",
            "icpScore",
            "icpTier",
            "signalSummary",
        ],
        "score_field": "icpScore",
        "min_score": 30,
    },
    {
        "actor_name": "eu-us-product-safety-recalls",
        "input": {
            "mode": "feed",
            "sources": ["eu_safety_gate", "us_fda_device"],
            "keywords": [],
            "excludeMotorVehicles": True,
            "euWeeksBack": 1,
            "maxResults": 10,
        },
        "expected_min_items": 5,
        "required_fields": [
            "recordType",
            "source",
            "jurisdiction",
            "alertId",
            "severity",
            "complianceRiskScore",
            "summaryLine",
        ],
        "score_field": "complianceRiskScore",
        "min_score": 30,
    },
    {
        "actor_name": "us-hts-tariff-duty-intelligence",
        "input": {
            "mode": "hts_lookup",
            "queries": ["8507.60"],
            "includeRelatedTradeNotices": True,
            "onlyTenDigitCodes": False,
            "maxResultsPerQuery": 10,
        },
        "expected_min_items": 3,
        "required_fields": [
            "recordType",
            "htsno",
            "description",
            "effectiveGeneralRate",
            "summaryLine",
        ],
        "score_field": None,
        "min_score": 0,
    },
    {
        "actor_name": "ema-eu-pharma-intelligence",
        "input": {
            "mode": "feed",
            "datasets": ["shortages", "dhpc_safety"],
            "keywords": [],
            "onlyActiveShortages": False,
            "maxResults": 10,
        },
        "expected_min_items": 5,
        "required_fields": [
            "recordType",
            "dataset",
            "medicineName",
            "status",
            "officialUrl",
            "summaryLine",
        ],
        "score_field": None,
        "min_score": 0,
    },
    {
        "actor_name": "llm-pricing-context-benchmark-mcp",
        "input": {
            "mode": "model_advisor",
            "sources": ["openrouter", "litellm"],
            "providers": ["openai", "anthropic", "google", "deepseek"],
            "minContextWindow": 64000,
            "requireTools": True,
            "maxResults": 10,
        },
        "expected_min_items": 5,
        "required_fields": [
            "recordType",
            "source",
            "provider",
            "modelId",
            "inputCostPer1mUsd",
            "outputCostPer1mUsd",
            "blendedCostPer1mUsd",
            "summaryLine",
        ],
        "score_field": None,
        "min_score": 0,
    },
    {
        "actor_name": "sec-edgar-funding-8k-intelligence",
        "input": {
            "mode": "sec_8k_events",
            "daysBack": 7,
            "maxResults": 10,
        },
        "expected_min_items": 5,
        "required_fields": [
            "recordType",
            "formType",
            "accessionNumber",
            "filingDate",
            "entityName",
            "officialFilingUrl",
            "summaryLine",
        ],
        "score_field": None,
        "min_score": 0,
    },
]


def _http_json(
    url: str,
    *,
    method: str = "GET",
    headers: dict[str, str] | None = None,
    body: dict[str, Any] | None = None,
    timeout: int = 120,
) -> Any:
    import time

    data = json.dumps(body).encode("utf-8") if body is not None else None
    req_headers = {"Accept": "application/json"}
    if body is not None:
        req_headers["Content-Type"] = "application/json"
    if headers:
        req_headers.update(headers)

    last_exc: Exception | None = None
    for attempt in range(3):
        req = urllib.request.Request(url, data=data, headers=req_headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError:
            raise
        except Exception as exc:
            last_exc = exc
            if attempt < 2:
                time.sleep(1.5 * (attempt + 1))
    assert last_exc is not None
    raise last_exc


def _notify_webhook(webhook_url: str, title: str, message: str) -> None:
    if not webhook_url:
        return
    # Compatible payload across Feishu/Lark, DingTalk, Slack, and Discord
    if "feishu.cn" in webhook_url or "larksuite.com" in webhook_url:
        payload: dict[str, Any] = {
            "msg_type": "text",
            "content": {"text": f"[{title}]\n{message}"},
        }
    elif "dingtalk.com" in webhook_url:
        payload = {
            "msgtype": "text",
            "text": {"content": f"[{title}]\n{message}"},
        }
    elif "discord.com" in webhook_url:
        payload = {"content": f"**{title}**\n{message}"}
    else:
        payload = {"text": f"*{title}*\n{message}"}

    try:
        _http_json(webhook_url, method="POST", body=payload, timeout=15)
    except Exception as exc:
        print(f"Warning: webhook notification failed: {exc}", file=sys.stderr)


def main() -> int:
    token = os.environ.get("APIFY_TOKEN", "").strip()
    webhook_url = os.environ.get("ALERT_WEBHOOK_URL", "").strip()
    if not token:
        print("Error: APIFY_TOKEN environment variable is required.", file=sys.stderr)
        return 2

    auth_headers = {"Authorization": f"Bearer {token}"}

    try:
        me = _http_json("https://api.apify.com/v2/users/me", headers=auth_headers, timeout=30)
        username = (me.get("data") or {}).get("username")
        if not username:
            raise RuntimeError(f"Could not resolve Apify username from /v2/users/me: {me}")
    except Exception as exc:
        msg = f"Failed to authenticate with Apify API: {exc}"
        print(msg, file=sys.stderr)
        _notify_webhook(webhook_url, "Apify Smoke Auth Error", msg)
        return 1

    failures: list[str] = []
    summaries: list[str] = []

    for spec in SMOKE_SPECS:
        actor_slug = f"{username}~{spec['actor_name']}"
        run_url = (
            f"https://api.apify.com/v2/acts/{actor_slug}/runs"
            f"?memory=256&timeout=90&waitForFinish=90"
        )
        print(f"Running smoke test for {actor_slug} ...")
        try:
            run_resp = _http_json(
                run_url,
                method="POST",
                headers=auth_headers,
                body=spec["input"],
                timeout=120,
            )
            run_data = (run_resp or {}).get("data") or {}
            run_id = run_data.get("id", "")
            status = run_data.get("status")
            if status != "SUCCEEDED":
                failures.append(f"{actor_slug}: run {run_id} ended with status={status}")
                continue

            ds_id = run_data.get("defaultDatasetId")
            if not ds_id:
                failures.append(f"{actor_slug}: run {run_id} missing defaultDatasetId")
                continue

            items = _http_json(
                f"https://api.apify.com/v2/datasets/{ds_id}/items?clean=true&limit=50",
                method="GET",
                headers=auth_headers,
                timeout=60,
            )
            if not isinstance(items, list):
                failures.append(f"{actor_slug}: expected JSON list, got {type(items).__name__}")
                continue
            if len(items) < spec["expected_min_items"]:
                failures.append(
                    f"{actor_slug}: expected >= {spec['expected_min_items']} items, got {len(items)}"
                )
                continue

            missing_fields: set[str] = set()
            valid_score_count = 0
            score_field = spec.get("score_field")
            min_score = int(spec.get("min_score", 0))
            for item in items:
                for field in spec["required_fields"]:
                    if field not in item:
                        missing_fields.add(field)
                if not score_field or int(item.get(score_field) or 0) >= min_score:
                    valid_score_count += 1

            if missing_fields:
                failures.append(f"{actor_slug}: schema drift, missing fields {sorted(missing_fields)}")
            elif valid_score_count < spec["expected_min_items"]:
                failures.append(
                    f"{actor_slug}: only {valid_score_count}/{len(items)} items reached {score_field} >= {min_score}"
                )
            else:
                extra = f", scores={[i.get(score_field) for i in items[:5]]}" if score_field else ""
                charged = run_data.get("chargedEventCounts") or {}
                usage_usd = run_data.get("usageTotalUsd")
                cost_str = f", cost=${usage_usd:.6f}" if isinstance(usage_usd, (int, float)) else ""
                ppe_str = f", ppe={charged}" if charged else ""
                summaries.append(f"{actor_slug}: OK (run={run_id}, {len(items)} items{extra}{ppe_str}{cost_str})")
        except urllib.error.HTTPError as exc:
            err_body = exc.read().decode("utf-8", errors="replace")[:300]
            failures.append(f"{actor_slug}: HTTP {exc.code} -> {err_body}")
        except Exception as exc:
            failures.append(f"{actor_slug}: {type(exc).__name__}: {exc}")

    if failures:
        report = "\n".join(f"- {f}" for f in failures)
        print(f"SMOKE CHECK FAILED:\n{report}", file=sys.stderr)
        _notify_webhook(webhook_url, "Apify Daily Smoke FAILED", report)
        # Write failure report for GitHub Actions issue creation
        with open("smoke_failure_report.md", "w", encoding="utf-8") as fh:
            fh.write("## Daily Apify Cloud Smoke Check Failed\n\n")
            fh.write(report + "\n\n")
            fh.write("Action: Inspect logs and trigger Antigravity self-healing fix PR.\n")
        return 1

    ok_report = "\n".join(f"- {s}" for s in summaries)
    print(f"ALL SMOKE CHECKS PASSED:\n{ok_report}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
