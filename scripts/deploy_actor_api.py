"""Zero-dependency Apify Actor deployer using Apify REST API v2 (SOURCE_FILES).

Reads APIFY_TOKEN from environment variables (never hardcoded).
Usage:
    python3 scripts/deploy_actor_api.py actors/b2b-domain-gtm-enricher
"""

from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

SKIP_DIRS = {"__pycache__", ".git", ".venv", "venv", "tests", "storage", "apify_storage", ".pytest_cache"}
SKIP_SUFFIXES = {".pyc", ".pyo", ".DS_Store"}


def _api_request(
    method: str,
    path: str,
    token: str,
    body: dict[str, Any] | None = None,
    timeout: int = 90,
) -> tuple[int, Any]:
    url = f"https://api.apify.com/v2{path}"
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/json",
    }
    data = None
    if body is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(body).encode("utf-8")

    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8")
            return resp.status, json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        try:
            parsed = json.loads(raw)
        except Exception:
            parsed = {"raw": raw[:500]}
        return exc.code, parsed


def _collect_source_files(actor_dir: Path) -> list[dict[str, str]]:
    files: list[dict[str, str]] = []
    for path in sorted(actor_dir.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(actor_dir)
        if any(part in SKIP_DIRS for part in rel.parts):
            continue
        if path.suffix in SKIP_SUFFIXES or path.name == ".DS_Store":
            continue
        files.append(
            {
                "name": rel.as_posix(),
                "format": "TEXT",
                "content": path.read_text(encoding="utf-8"),
            }
        )
    return files


def _build_example_run_input(actor_dir: Path) -> dict[str, Any] | None:
    """Derive a valid exampleRunInput from input_schema.json prefills/defaults."""
    schema_path = actor_dir / ".actor" / "input_schema.json"
    if not schema_path.exists():
        return None
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    props = schema.get("properties") or {}
    body: dict[str, Any] = {}
    for key, spec in props.items():
        if "prefill" in spec:
            body[key] = spec["prefill"]
        elif "default" in spec:
            body[key] = spec["default"]
    if not body:
        return None
    return {
        "body": json.dumps(body, ensure_ascii=False, indent=2),
        "contentType": "application/json; charset=utf-8",
    }


def deploy_actor(actor_dir: Path, token: str) -> str:
    actor_json_path = actor_dir / ".actor" / "actor.json"
    if not actor_json_path.exists():
        raise FileNotFoundError(f"Missing {actor_json_path}")

    cfg = json.loads(actor_json_path.read_text(encoding="utf-8"))
    name = cfg["name"]
    title = cfg.get("title", name)
    description = cfg.get("description", "")
    version = str(cfg.get("version", "0.1"))
    build_tag = cfg.get("buildTag", "latest")
    min_mem = int(cfg.get("minMemoryMbytes", 256))
    example_run_input = _build_example_run_input(actor_dir)

    status, me = _api_request("GET", "/users/me", token)
    if status != 200:
        raise RuntimeError(f"Auth check failed ({status}): {me}")
    username = me["data"]["username"]
    slug = f"{username}~{name}"

    source_files = _collect_source_files(actor_dir)
    print(f"Prepared {len(source_files)} source files for {slug} (version {version})")

    # Check if Actor already exists
    status, existing = _api_request("GET", f"/acts/{slug}", token)
    version_payload = {
        "versionNumber": version,
        "sourceType": "SOURCE_FILES",
        "buildTag": build_tag,
        "sourceFiles": source_files,
    }

    if status == 404:
        print(f"Creating new Actor '{slug}' on Apify Cloud ...")
        create_payload: dict[str, Any] = {
            "name": name,
            "title": title,
            "description": description,
            "isPublic": False,
            "defaultRunOptions": {
                "build": build_tag,
                "memoryMbytes": min_mem,
                "timeoutSecs": 300,
            },
            "versions": [version_payload],
        }
        if example_run_input:
            create_payload["exampleRunInput"] = example_run_input
        c_status, created = _api_request("POST", "/acts", token, create_payload)
        if c_status not in (200, 201):
            raise RuntimeError(f"Failed to create Actor ({c_status}): {created}")
        actor_id = created["data"]["id"]
        print(f"Created Actor ID: {actor_id}")
    elif status == 200:
        actor_id = existing["data"]["id"]
        print(f"Updating existing Actor '{slug}' (ID: {actor_id}) ...")
        upd_payload: dict[str, Any] = {
            "title": title,
            "description": description,
            "defaultRunOptions": {
                "build": build_tag,
                "memoryMbytes": min_mem,
                "timeoutSecs": 300,
            },
        }
        if example_run_input:
            upd_payload["exampleRunInput"] = example_run_input
        u_status, u_resp = _api_request("PUT", f"/acts/{actor_id}", token, upd_payload)
        if u_status != 200:
            raise RuntimeError(f"Failed to update Actor metadata ({u_status}): {u_resp}")

        # Update or create version
        v_status, v_resp = _api_request(
            "PUT", f"/acts/{actor_id}/versions/{urllib.parse.quote(version)}", token, version_payload
        )
        if v_status == 404:
            v_status, v_resp = _api_request("POST", f"/acts/{actor_id}/versions", token, version_payload)
        if v_status not in (200, 201):
            raise RuntimeError(f"Failed to update Actor version ({v_status}): {v_resp}")
    else:
        raise RuntimeError(f"Unexpected status checking Actor ({status}): {existing}")

    # Trigger cloud Docker build
    print(f"Triggering cloud build for version {version} (tag={build_tag}) ...")
    b_status, build_resp = _api_request(
        "POST",
        f"/acts/{actor_id}/builds?version={urllib.parse.quote(version)}&tag={urllib.parse.quote(build_tag)}&waitForFinish=60",
        token,
        {},
        timeout=90,
    )
    if b_status not in (200, 201):
        raise RuntimeError(f"Failed to start build ({b_status}): {build_resp}")

    build_data = build_resp["data"]
    build_id = build_data["id"]
    build_state = build_data["status"]
    print(f"Build ID: {build_id} -> status={build_state}")

    deadline = time.monotonic() + 240
    while build_state in ("READY", "RUNNING") and time.monotonic() < deadline:
        time.sleep(5)
        p_status, poll = _api_request("GET", f"/actor-builds/{build_id}", token, timeout=30)
        if p_status == 200:
            build_data = poll["data"]
            build_state = build_data["status"]
            print(f"  polling build {build_id}: {build_state}")

    if build_state != "SUCCEEDED":
        # Fetch build log tail for debugging
        log_url = f"https://api.apify.com/v2/logs/{build_id}"
        try:
            with urllib.request.urlopen(log_url, timeout=20) as lresp:
                log_tail = lresp.read().decode("utf-8", errors="replace")[-1500:]
        except Exception:
            log_tail = "(build log unavailable)"
        raise RuntimeError(f"Build {build_id} ended with status={build_state}\n{log_tail}")

    print(f"BUILD SUCCEEDED: https://console.apify.com/actors/{actor_id}")
    return actor_id


def main() -> int:
    token = os.environ.get("APIFY_TOKEN", "").strip()
    if not token:
        print("Error: APIFY_TOKEN environment variable is required.", file=sys.stderr)
        return 2
    if len(sys.argv) < 2:
        print("Usage: python3 scripts/deploy_actor_api.py <actor_dir> [...]", file=sys.stderr)
        return 2

    for arg in sys.argv[1:]:
        deploy_actor(Path(arg).resolve(), token)
    return 0


if __name__ == "__main__":
    sys.exit(main())
