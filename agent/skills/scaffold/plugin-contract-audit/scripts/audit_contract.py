#!/usr/bin/env python3
"""plugin-contract-audit — flat plugin deterministic contract checks (personal AQH layout)."""
from __future__ import annotations

import argparse
import ast
import json
import sys
from datetime import date, datetime
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[5]
REPORT_DIR = REPO_ROOT / ".platform" / "scaffold_reports"

RESEARCH_DOMAINS = {"factor", "strategy", "model"}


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
    if not plugins_root.is_dir():
        return plugin_dirs
    for plugin_dir in sorted(plugins_root.iterdir()):
        if plugin_dir.is_dir() and (plugin_dir / "marketplace.json").is_file():
            plugin_dirs[plugin_dir.name] = plugin_dir
    return plugin_dirs


def audit_plugin(plugin_name: str) -> dict:
    failures: list[str] = []
    warnings: list[str] = []
    plugin_dirs = _plugin_dir_by_name()
    plugin_dir = plugin_dirs.get(plugin_name) or (REPO_ROOT / "agent" / "plugins" / plugin_name)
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

    plugins_root = REPO_ROOT / "agent" / "plugins"
    if plugin_dir.parent != plugins_root:
        failures.append(f"扁平化规范要求 plugin 位于 agent/plugins/<name>/, 实际为 {plugin_dir}")

    if meta.get("name") != plugin_dir.name:
        failures.append(f"marketplace.json#name={meta.get('name')!r} 与目录名 {plugin_dir.name!r} 不一致")

    for field in (
        "research_domain",
        "workflow_kind",
        "input_contracts",
        "output_contracts",
        "required_skills",
        "research_catalog",
    ):
        if field not in meta:
            failures.append(f"marketplace.json 缺字段 {field}")

    skills = set(meta.get("skills") or [])
    required_skills = set(meta.get("required_skills") or [])
    missing_required = required_skills - skills
    if missing_required:
        failures.append(f"required_skills 未包含在 skills 中: {sorted(missing_required)}")

    domain = meta.get("research_domain")
    if domain is not None:
        if domain not in RESEARCH_DOMAINS:
            failures.append(f"research_domain 非法: {domain!r}, 允许 {sorted(RESEARCH_DOMAINS)} 或 null")
        input_contracts = set(meta.get("input_contracts") or [])
        if "data.raw" in input_contracts:
            failures.append("研究类 plugin 禁止声明 data.raw 输入 (P3)")
        if not meta.get("research_catalog"):
            failures.append("研究类 plugin 必须声明 research_catalog")

    commands_dir = plugin_dir / str(meta.get("commands_dir") or "commands")
    expected_cmd = commands_dir / f"{plugin_dir.name}.md"
    if not expected_cmd.is_file():
        failures.append(f"缺少主命令文件: {expected_cmd.relative_to(REPO_ROOT)}")

    # 2026-12-10: matrix skill 的 scripts/ 为独立自包含、可跨人分发的标准数据引擎（零强依赖 quant_core），
    # 允许聚焦综合回测的 quant_core 只读消费及保留兼容转发壳；其余一切 agent.plugins / agent.skills 仍严禁反向依赖。
    allowed_standalone_engines = ("agent.skills.data.matrix.scripts",)

    quant_core = REPO_ROOT / "quant_core"
    if quant_core.is_dir():
        needle = plugin_name.replace("-", "_")
        forbidden_prefixes = ("agent.plugins", "agent.skills", plugin_name, needle)
        for path in quant_core.rglob("*.py"):
            rel = path.relative_to(REPO_ROOT)
            try:
                tree = ast.parse(path.read_text(encoding="utf-8", errors="ignore"), filename=str(rel))
            except SyntaxError:
                continue
            hit = None
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        if any(alias.name == a or alias.name.startswith(f"{a}.") for a in allowed_standalone_engines):
                            continue
                        if any(alias.name == p or alias.name.startswith(f"{p}.") for p in forbidden_prefixes):
                            hit = alias.name
                            break
                elif isinstance(node, ast.ImportFrom) and node.module:
                    if any(node.module == a or node.module.startswith(f"{a}.") for a in allowed_standalone_engines):
                        continue
                    if any(node.module == p or node.module.startswith(f"{p}.") for p in forbidden_prefixes):
                        hit = node.module
                if hit:
                    break
            if hit:
                failures.append(f"quant_core 出现 plugin 反向 import ({hit}): {rel}")
                break

    return {
        "status": "PASS" if not failures else "FAIL",
        "plugin": plugin_name,
        "research_domain": domain,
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
    parser.add_argument("--plugin", help="plugin name (or use --all)")
    parser.add_argument("--all", action="store_true", help="audit all plugins under agent/plugins/")
    parser.add_argument("--strict", action="store_true")
    args = parser.parse_args()

    targets = sorted(_plugin_dir_by_name().keys()) if args.all else ([args.plugin] if args.plugin else [])
    if not targets:
        parser.error("请指定 --plugin <name> 或 --all")

    any_fail = False
    for name in targets:
        result = audit_plugin(name)
        report = write_report(result)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        print(f"[OK] report: {report}")
        if result["status"] != "PASS":
            any_fail = True
    return 1 if args.strict and any_fail else 0


if __name__ == "__main__":
    sys.exit(main())
