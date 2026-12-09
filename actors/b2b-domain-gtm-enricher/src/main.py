"""Apify Actor entrypoint for B2B Domain GTM & Buying-Intent Enricher (10-in-1)."""

from __future__ import annotations

import asyncio
import time
from typing import Any

from apify import Actor

from .clients import DnspythonClient, HttpxClient
from .enricher import EnricherConfig, enrich_domain
from .normalizer import deduplicate_domains

PPE_EVENT_NAME = "domain-enriched"


async def main() -> None:
    async with Actor:
        start_time = time.monotonic()
        actor_input: dict[str, Any] = await Actor.get_input() or {}

        raw_domains = actor_input.get("domains") or []
        if isinstance(raw_domains, str):
            raw_domains = [line.strip() for line in raw_domains.splitlines() if line.strip()]

        if not isinstance(raw_domains, list) or not raw_domains:
            await Actor.fail(status_message="Input 'domains' must be a non-empty list of domains or URLs.")
            return

        domains, invalid = deduplicate_domains(raw_domains)
        if invalid:
            Actor.log.warning(f"Skipped {len(invalid)} invalid domain entries: {invalid[:5]}")

        if not domains:
            await Actor.fail(status_message="No valid domains remained after normalization.")
            return

        max_concurrency = max(1, min(int(actor_input.get("maxConcurrency", 10)), 30))
        timeout_secs = max(3.0, min(float(actor_input.get("requestTimeoutSecs", 10)), 30.0))

        config = EnricherConfig(
            check_ats_jobs=bool(actor_input.get("checkAtsJobs", True)),
            check_trust_center=bool(actor_input.get("checkTrustCenter", True)),
            check_ai_readiness=bool(actor_input.get("checkAiReadiness", True)),
            check_sitemap_freshness=bool(actor_input.get("checkSitemapFreshness", True)),
            request_timeout_secs=timeout_secs,
        )

        Actor.log.info(
            f"Starting B2B Domain GTM Enricher for {len(domains)} unique domains "
            f"(concurrency={max_concurrency}, timeout={timeout_secs}s)"
        )

        semaphore = asyncio.Semaphore(max_concurrency)
        stop_event = asyncio.Event()
        pushed_count = 0
        reachable_count = 0
        score_sum = 0
        ppe_enabled = True
        push_lock = asyncio.Lock()

        async with HttpxClient(timeout_secs=timeout_secs) as http_client:
            dns_client = DnspythonClient(timeout_secs=min(timeout_secs, 4.0))

            async def _worker(domain: str) -> None:
                nonlocal pushed_count, reachable_count, score_sum, ppe_enabled
                if stop_event.is_set():
                    return
                async with semaphore:
                    if stop_event.is_set():
                        return
                    try:
                        record = await enrich_domain(domain, http_client, dns_client, config)
                    except Exception as exc:
                        Actor.log.error(f"Unexpected error enriching {domain}: {exc}")
                        record = {
                            "domain": domain,
                            "isReachable": False,
                            "icpScore": 0,
                            "icpTier": "Unreachable / Parked",
                            "errorReason": f"{type(exc).__name__}: {str(exc)[:160]}",
                            "signalSummary": f"Error enriching {domain}",
                        }

                    async with push_lock:
                        if stop_event.is_set():
                            return
                        charge_result = None
                        if ppe_enabled:
                            try:
                                charge_result = await Actor.push_data(
                                    record,
                                    charged_event_name=PPE_EVENT_NAME,
                                )
                            except Exception as charge_exc:
                                # Graceful fallback before Pay-Per-Event is enabled in Apify Console
                                ppe_enabled = False
                                Actor.log.warning(
                                    f"PPE event '{PPE_EVENT_NAME}' not configured yet ({charge_exc}); "
                                    "falling back to standard dataset push."
                                )
                                await Actor.push_data(record)
                        else:
                            await Actor.push_data(record)

                        pushed_count += 1
                        if record.get("isReachable"):
                            reachable_count += 1
                        score_sum += int(record.get("icpScore") or 0)

                        if charge_result and getattr(charge_result, "event_charge_limit_reached", False):
                            Actor.log.info("User spending limit reached; stopping remaining domains cleanly.")
                            stop_event.set()

            await asyncio.gather(*(_worker(d) for d in domains))

        elapsed = round(time.monotonic() - start_time, 2)
        avg_score = round(score_sum / pushed_count, 1) if pushed_count else 0.0
        Actor.log.info(
            f"Finished: {pushed_count}/{len(domains)} domains enriched in {elapsed}s "
            f"(reachable={reachable_count}, avg_icp_score={avg_score})"
        )
