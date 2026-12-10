"""Validate all Apify Actor metadata, schemas, and n8n templates in the monorepo."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ACTORS_DIR = ROOT / "actors"
TEMPLATES_DIR = ROOT / "templates"


def _load_json(path: Path) -> dict:
    with path.open("r", encoding="utf-8") as fh:
        data = json.load(fh)
    if not isinstance(data, dict):
        raise ValueError(f"{path} must contain a JSON object")
    return data


def validate_actor(actor_dir: Path) -> list[str]:
    errors: list[str] = []
    actor_json_path = actor_dir / ".actor" / "actor.json"
    if not actor_json_path.exists():
        return [f"{actor_dir.name}: missing .actor/actor.json"]

    try:
        actor_cfg = _load_json(actor_json_path)
    except Exception as exc:
        return [f"{actor_dir.name}: invalid .actor/actor.json ({exc})"]

    for key in ("actorSpecification", "name", "title", "version", "dockerfile", "input", "output"):
        if key not in actor_cfg:
            errors.append(f"{actor_dir.name}: .actor/actor.json missing '{key}'")

    title = actor_cfg.get("title") or ""
    if len(title) > 63:
        errors.append(f"{actor_dir.name}: .actor/actor.json title exceeds 63 chars ({len(title)})")

    desc = actor_cfg.get("description") or ""
    if len(desc) > 300:
        errors.append(f"{actor_dir.name}: .actor/actor.json description exceeds 300 chars ({len(desc)})")

    # Check referenced files relative to .actor/
    dot_actor = actor_dir / ".actor"
    for ref_key in ("dockerfile", "input", "output", "readme"):
        rel = actor_cfg.get(ref_key)
        if rel:
            target = (dot_actor / rel).resolve()
            if not target.exists():
                errors.append(f"{actor_dir.name}: referenced {ref_key} not found at {target}")
            elif target.suffix == ".json":
                try:
                    loaded = _load_json(target)
                    if ref_key == "input":
                        valid_types = {"string", "boolean", "integer", "object", "array"}
                        for prop_name, prop_def in (loaded.get("properties") or {}).items():
                            if not isinstance(prop_def, dict):
                                continue
                            if not str(prop_def.get("description") or "").strip():
                                errors.append(
                                    f"{actor_dir.name}: input_schema property '{prop_name}' missing required 'description'"
                                )
                            ptype = prop_def.get("type")
                            if ptype not in valid_types:
                                errors.append(
                                    f"{actor_dir.name}: input_schema property '{prop_name}' has invalid Apify type '{ptype}'"
                                )
                except Exception as exc:
                    errors.append(f"{actor_dir.name}: invalid JSON in {target.name} ({exc})")

    dataset_rel = (actor_cfg.get("storages") or {}).get("dataset")
    if dataset_rel:
        ds_path = (dot_actor / dataset_rel).resolve()
        if not ds_path.exists():
            errors.append(f"{actor_dir.name}: dataset schema not found at {ds_path}")
        else:
            try:
                _load_json(ds_path)
            except Exception as exc:
                errors.append(f"{actor_dir.name}: invalid dataset_schema.json ({exc})")

    req_path = actor_dir / "requirements.txt"
    if not req_path.exists():
        errors.append(f"{actor_dir.name}: missing requirements.txt")

    return errors


def main() -> int:
    all_errors: list[str] = []

    actor_dirs = sorted(p for p in ACTORS_DIR.iterdir() if p.is_dir()) if ACTORS_DIR.exists() else []
    if not actor_dirs:
        all_errors.append("No actor directories found under actors/")

    for actor_dir in actor_dirs:
        all_errors.extend(validate_actor(actor_dir))

    if TEMPLATES_DIR.exists():
        for tmpl in sorted(TEMPLATES_DIR.rglob("*.json")):
            try:
                _load_json(tmpl)
            except Exception as exc:
                all_errors.append(f"Invalid template JSON {tmpl.relative_to(ROOT)}: {exc}")

    if all_errors:
        print("PORTFOLIO VALIDATION FAILED:")
        for err in all_errors:
            print(f"  - {err}")
        return 1

    print(f"PORTFOLIO VALIDATION PASSED ({len(actor_dirs)} actor(s) verified).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
