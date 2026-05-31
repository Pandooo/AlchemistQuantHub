#!/usr/bin/env python3
"""Refresh AI committee strategy research manifests and StateIndex."""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path


SPEC_HEADER_FIELDS = [
    "strategy_code",
    "strategy_name",
    "author",
    "version",
    "category",
    "horizon",
    "asset",
    "turnover",
]
DEFAULT_PIPELINE_PLUGIN = "auto-strategy-ai-committee"
DEFAULT_PIPELINE_METHOD = "committee_factor_allocation"
DEFAULT_PIPELINE_WORKFLOW_KIND = "custom"
DEFAULT_PIPELINE_COMMAND = "/auto-strategy-ai-committee:strategy"
DEFAULT_PIPELINE_SKILLS = [
    "ai-committee-spec",
    "ai-committee-feature-pack",
    "ai-committee-committee-run",
    "ai-committee-decision-ledger",
    "ai-committee-construct",
    "backtest",
    "ai-committee-align",
    "ai-committee-standard",
    "experience",
]


def parse_spec_header(spec_md: Path) -> dict:
    out: dict[str, str] = {}
    text = spec_md.read_text(encoding="utf-8", errors="ignore")
    for field in SPEC_HEADER_FIELDS:
        m = re.search(
            rf">\s*-\s*\*\*{field}\*\*\s*:\s*`?([^`\n]+?)`?\s*(?:<-|←|$)",
            text,
            re.MULTILINE,
        )
        if m:
            out[field] = m.group(1).strip()
    m = re.search(r">\s*-\s*\*\*来源类型\*\*\s*:\s*`?([^`\n]+?)`?\s*$", text, re.MULTILINE)
    if m:
        out["origin"] = m.group(1).strip()
    return out


def _load_manifest(path: Path) -> dict:
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}
    return data if isinstance(data, dict) else {}


def _write_manifest_if_changed(path: Path, payload: dict) -> None:
    text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    if path.exists() and path.read_text(encoding="utf-8") == text:
        return
    path.write_text(text, encoding="utf-8")


def default_pipeline_method() -> dict:
    return {
        "plugin": DEFAULT_PIPELINE_PLUGIN,
        "method": DEFAULT_PIPELINE_METHOD,
        "workflow_kind": DEFAULT_PIPELINE_WORKFLOW_KIND,
        "entry_command": DEFAULT_PIPELINE_COMMAND,
        "skills": DEFAULT_PIPELINE_SKILLS,
    }


def ensure_manifest(strategy_dir: Path, user: str, category: str, header: dict) -> dict:
    path = strategy_dir / "manifest.json"
    existing = _load_manifest(path)
    old_pm = existing.get("pipeline_method") or {}
    pipeline_method = {**default_pipeline_method(), **old_pm}
    payload = {
        **existing,
        "schema_version": existing.get("schema_version", "research_manifest.v1"),
        "domain": "strategy",
        "author": existing.get("author", user),
        "category": existing.get("category", category),
        "name": existing.get("name", strategy_dir.name),
        "strategy_code": header.get("strategy_code", existing.get("strategy_code", strategy_dir.name)),
        "strategy_name": header.get("strategy_name", existing.get("strategy_name", strategy_dir.name)),
        "path": str(strategy_dir),
        "spec_path": str(strategy_dir / "SPEC.md"),
        "pipeline_method": pipeline_method,
        "origin": header.get("origin", existing.get("origin", DEFAULT_PIPELINE_METHOD)),
    }
    _write_manifest_if_changed(path, payload)
    return payload


def scan_strategy_dir(strategy_dir: Path, user: str, category: str) -> bool:
    spec = strategy_dir / "SPEC.md"
    if not spec.exists():
        return False
    text = spec.read_text(encoding="utf-8", errors="ignore")
    if DEFAULT_PIPELINE_PLUGIN not in text and "AI 委员会" not in text and "ai committee" not in text.lower():
        existing = _load_manifest(strategy_dir / "manifest.json")
        pm = existing.get("pipeline_method") or {}
        if pm.get("plugin") != DEFAULT_PIPELINE_PLUGIN:
            return False
    ensure_manifest(strategy_dir, user, category, parse_spec_header(spec))
    return True


def rebuild(research_root: Path, only_user: str | None = None) -> int:
    if not research_root.exists():
        print(f"ERROR: research root not found: {research_root}", file=sys.stderr)
        return 2
    count = 0
    for user_dir in sorted(research_root.iterdir()):
        if not user_dir.is_dir() or user_dir.name.startswith(("_", ".")):
            continue
        if only_user and user_dir.name != only_user:
            continue
        for category_dir in sorted(user_dir.iterdir()):
            if not category_dir.is_dir() or category_dir.name.startswith(("_", ".")):
                continue
            for strategy_dir in sorted(category_dir.iterdir()):
                if strategy_dir.is_dir() and scan_strategy_dir(strategy_dir, user_dir.name, category_dir.name):
                    count += 1
    print(f"manifest refreshed (ai_committee_strategies={count})")
    return 0


def _sync_state_index() -> None:
    try:
        from quant_core.state_index.scanner import scan_strategy_research

        scan_strategy_research()
        print("StateIndex strategy_research synced")
    except Exception as exc:  # noqa: BLE001
        print(f"StateIndex sync failed: {exc}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Refresh AI committee strategy manifests")
    parser.add_argument("--root", default="strategy/research")
    parser.add_argument("--user", default=None)
    args = parser.parse_args()
    rc = rebuild(Path(args.root), args.user)
    if rc == 0:
        _sync_state_index()
    return rc


if __name__ == "__main__":
    sys.exit(main())

