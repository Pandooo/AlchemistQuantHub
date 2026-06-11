#!/usr/bin/env python3
"""plugin-contract-audit — common/private plugin deterministic contract checks."""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[5]
REPORT_DIR = REPO_ROOT / ".platform" / "scaffold_reports"

PRIVATE_ALLOWED_INPUTS = {
    "data.matrix",
    "data.cache",
    "factor.standard",
    "strategy.standard",
    "model.standard",
}
PRIVATE_REQUIRED_OUTPUT_BY_DOMAIN = {
    "factor": "factor.standard",
    "strategy": "strategy.standard",
    "model": "model.standard",
}


def _load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _iter_text_files(root: Path):
    suffixes = {".py", ".yaml", ".yml", ".json", ".md", ".sh", ".toml"}
    for path in root.rglob("*"):
        if path.is_file() and path.suffix in suffixes:
            yield path


def _plugin_dir_by_name() -> dict[str, Path]:
    plugins_root = REPO_ROOT / "agent" / "plugins"
    plugin_dirs: dict[str, Path] = {}
    for tier_dir in (plugins_root / "common", plugins_root / "public", plugins_root / "private"):
        if not tier_dir.is_dir():
            continue
        for plugin_dir in tier_dir.iterdir():
            if plugin_dir.is_dir() and (plugin_dir / "marketplace.json").is_file():
                plugin_dirs[plugin_dir.name] = plugin_dir
    for plugin_dir in plugins_root.iterdir():
        if (
            plugin_dir.is_dir()
            and plugin_dir.name not in {"common", "public", "private"}
            and (plugin_dir / "marketplace.json").is_file()
        ):
            plugin_dirs[plugin_dir.name] = plugin_dir
    return plugin_dirs


def audit_plugin(plugin_name: str) -> dict:
    failures: list[str] = []
    warnings: list[str] = []
    plugin_dirs = _plugin_dir_by_name()
    plugin_dir = plugin_dirs.get(plugin_name)
    if plugin_dir is None:
        plugin_dir = REPO_ROOT / "agent" / "plugins" / plugin_name
    market_path = plugin_dir / "marketplace.json"
    if not market_path.exists():
        return {
            "status": "FAIL",
            "plugin": plugin_name,
            "failures": [f"plugin marketplace 不存在: {market_path}"],
            "warnings": [],
        }

    meta = _load_json(market_path)
    if meta.get("alias_for"):
        alias_target = plugin_dirs.get(str(meta["alias_for"]))
        if alias_target is None:
            failures.append(f"alias_for 指向不存在的 plugin: {meta['alias_for']}")
        return {
            "status": "PASS" if not failures else "FAIL",
            "plugin": plugin_name,
            "alias_for": meta.get("alias_for"),
            "failures": failures,
            "warnings": warnings,
        }

    tier = meta.get("tier")
    if tier not in {"common", "public", "private"}:
        failures.append("tier 必须为 common 或 private")
    plugins_root = REPO_ROOT / "agent" / "plugins"
    if plugin_dir.parent == plugins_root:
        failures.append("plugin 必须位于 agent/plugins/{common,public,private}/ 之一, 禁止放在根目录")
    if plugin_dir.parent.name in {"common", "public", "private"} and tier != plugin_dir.parent.name:
        failures.append(
            f"marketplace.json#tier={tier!r} 与目录 agent/plugins/{plugin_dir.parent.name}/ 不一致"
        )

    for field in (
        "research_domain",
        "workflow_kind",
        "input_contracts",
        "output_contracts",
        "required_skills",
        "research_catalog",
        "web_monitor",
    ):
        if field not in meta:
            failures.append(f"marketplace.json 缺字段 {field}")

    skills = set(meta.get("skills") or [])
    required_skills = set(meta.get("required_skills") or [])
    missing_required = required_skills - skills
    if missing_required:
        failures.append(f"required_skills 未包含在 skills 中: {sorted(missing_required)}")

    web_monitor = meta.get("web_monitor")
    if not isinstance(web_monitor, dict):
        failures.append("web_monitor 必须为对象")
    else:
        for field in ("domain", "menu", "route_id", "status"):
            if not web_monitor.get(field):
                failures.append(f"web_monitor 缺字段 {field}")

    if tier == "common":
        if meta.get("research_domain") is not None:
            failures.append("common plugin 的 research_domain 必须为 null")
    elif tier == "private":
        domain = meta.get("research_domain")
        if domain not in PRIVATE_REQUIRED_OUTPUT_BY_DOMAIN:
            failures.append("private plugin 的 research_domain 必须为 factor/strategy/model")
        if "standard" not in skills:
            failures.append("private plugin 必须在 skills 中包含 standard")

        input_contracts = set(meta.get("input_contracts") or [])
        illegal_inputs = sorted(input_contracts - PRIVATE_ALLOWED_INPUTS)
        if illegal_inputs:
            failures.append(f"private plugin 输入契约非法: {illegal_inputs}")
        if "data.raw" in input_contracts:
            failures.append("private plugin 禁止声明 data.raw 输入")

        expected_output = PRIVATE_REQUIRED_OUTPUT_BY_DOMAIN.get(domain)
        output_contracts = set(meta.get("output_contracts") or [])
        if expected_output and expected_output not in output_contracts:
            failures.append(f"private plugin 输出契约必须包含 {expected_output}")

        catalog = meta.get("research_catalog")
        if not catalog:
            failures.append("private plugin 必须声明 research_catalog")
        elif not (REPO_ROOT / str(catalog)).parent.is_dir():
            warnings.append(f"research_catalog 父目录不存在: {catalog}")

    quant_core = REPO_ROOT / "quant_core"
    if quant_core.is_dir():
        needle = plugin_name.replace("-", "_")
        for path in _iter_text_files(quant_core):
            rel = path.relative_to(REPO_ROOT)
            text = path.read_text(encoding="utf-8", errors="ignore")
            if plugin_name in text or needle in text or "agent.plugins" in text:
                failures.append(f"quant_core 出现 plugin 反向依赖痕迹: {rel}")
                break

    return {
        "status": "PASS" if not failures else "FAIL",
        "plugin": plugin_name,
        "tier": tier,
        "research_domain": meta.get("research_domain"),
        "failures": failures,
        "warnings": warnings,
    }


def write_report(result: dict) -> Path:
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    plugin = result.get("plugin", "unknown")
    path = REPORT_DIR / f"plugin_contract__{plugin}__{date.today().isoformat()}.json"
    payload = {
        "audit_at": datetime.now().isoformat(timespec="seconds"),
        **result,
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def main() -> int:
    parser = argparse.ArgumentParser(description="plugin contract audit")
    parser.add_argument("--plugin", required=True)
    parser.add_argument("--strict", action="store_true")
    args = parser.parse_args()

    result = audit_plugin(args.plugin)
    report = write_report(result)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    print(f"[OK] report: {report}")
    return 1 if args.strict and result["status"] != "PASS" else 0


if __name__ == "__main__":
    sys.exit(main())
