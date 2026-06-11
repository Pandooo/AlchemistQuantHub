"""check_marketplace — Claude/Codex 顶层 + 各 plugin marketplace/manifest 字段一致性."""
from __future__ import annotations

import json
import re
from pathlib import Path

PLUGIN_NAME_RE = re.compile(r"^auto-[a-z][a-z0-9-]*$")
VERSION_RE = re.compile(r"^\d+\.\d+(\.\d+)?(a\d+|b\d+|rc\d+)?$")

PLUGIN_REQUIRED = {
    "name",
    "version",
    "tier",
    "research_domain",
    "workflow_kind",
    "description",
    "commands_dir",
    "input_contracts",
    "output_contracts",
    "required_skills",
    "web_monitor",
}
TOP_PLUGIN_REQUIRED = {"name", "source", "description", "version"}
CODEX_PLUGIN_REQUIRED = {"name", "source", "policy", "category"}
CODEX_POLICY_REQUIRED = {"installation", "authentication"}
CODEX_MANIFEST_REQUIRED = {"name", "version", "description", "interface"}
VALID_TIERS = {"common", "public", "private"}
VALID_PRIVATE_DOMAINS = {"factor", "strategy", "model"}
PRIVATE_ALLOWED_INPUTS = {
    "data.matrix",
    "data.cache",
    "factor.standard",
    "strategy.standard",
    "model.standard",
}
PRIVATE_OUTPUT_BY_DOMAIN = {
    "factor": "factor.standard",
    "strategy": "strategy.standard",
    "model": "model.standard",
}


def _iter_plugin_dirs(plugins_root: Path) -> list[Path]:
    plugin_dirs: list[Path] = []
    for tier_dir in (plugins_root / "common", plugins_root / "private"):
        if not tier_dir.is_dir():
            continue
        plugin_dirs.extend(
            plugin_dir
            for plugin_dir in sorted(tier_dir.iterdir())
            if plugin_dir.is_dir() and (plugin_dir / "marketplace.json").is_file()
        )
    plugin_dirs.extend(
        plugin_dir
        for plugin_dir in sorted(plugins_root.iterdir())
        if plugin_dir.is_dir()
        and plugin_dir.name not in {"common", "private"}
        and (plugin_dir / "marketplace.json").is_file()
    )
    return sorted(plugin_dirs, key=lambda p: (p.parent.name, p.name))


def _plugin_dir_by_name(plugins_root: Path) -> dict[str, Path]:
    return {plugin_dir.name: plugin_dir for plugin_dir in _iter_plugin_dirs(plugins_root)}


def run(repo_root: Path) -> dict:
    violations: list[str] = []
    top_path = repo_root / ".claude-plugin" / "marketplace.json"
    if not top_path.exists():
        return {"status": "FAIL", "reason": "顶层 .claude-plugin/marketplace.json 缺失"}

    try:
        top = json.loads(top_path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        return {"status": "FAIL", "reason": f"顶层 JSON 解析失败: {exc}"}

    plugins = top.get("plugins", [])
    if not plugins:
        violations.append("Claude 顶层 plugins 列表为空")

    plugins_root = repo_root / "agent" / "plugins"
    plugin_dirs_by_name = _plugin_dir_by_name(plugins_root)
    declared_names = set()

    for entry in plugins:
        missing = TOP_PLUGIN_REQUIRED - entry.keys()
        if missing:
            violations.append(f"顶层条目缺字段 {sorted(missing)}: {entry.get('name', '?')}")
            continue
        name = entry["name"]
        declared_names.add(name)
        if not PLUGIN_NAME_RE.match(name):
            violations.append(f"Claude 顶层 plugin 名不合规: {name}")
        if not VERSION_RE.match(str(entry["version"])):
            violations.append(f"Claude 顶层 {name} version 不合规: {entry['version']}")
        # source 路径检查
        src = entry["source"].lstrip("./")
        if not (repo_root / src).is_dir():
            violations.append(f"Claude 顶层 {name} source 不存在: {entry['source']}")

    codex_path = repo_root / ".agents" / "plugins" / "marketplace.json"
    codex_declared_names = set()
    if not codex_path.exists():
        violations.append("Codex 顶层 .agents/plugins/marketplace.json 缺失")
    else:
        try:
            codex = json.loads(codex_path.read_text(encoding="utf-8"))
        except Exception as exc:  # noqa: BLE001
            violations.append(f"Codex 顶层 JSON 解析失败: {exc}")
            codex = {}
        for entry in codex.get("plugins", []):
            missing = CODEX_PLUGIN_REQUIRED - entry.keys()
            if missing:
                violations.append(f"Codex 顶层条目缺字段 {sorted(missing)}: {entry.get('name', '?')}")
                continue
            name = entry["name"]
            codex_declared_names.add(name)
            if not PLUGIN_NAME_RE.match(name):
                violations.append(f"Codex 顶层 plugin 名不合规: {name}")
            source = entry.get("source", {})
            if source.get("source") != "local":
                violations.append(f"Codex 顶层 {name} source.source 必须为 local")
            src_path = str(source.get("path", "")).lstrip("./")
            if not src_path or not (repo_root / src_path).is_dir():
                violations.append(f"Codex 顶层 {name} source.path 不存在: {source.get('path')}")
            policy = entry.get("policy", {})
            missing_policy = CODEX_POLICY_REQUIRED - policy.keys()
            if missing_policy:
                violations.append(f"Codex 顶层 {name} policy 缺字段 {sorted(missing_policy)}")

    # 反向: 物理 plugin 都在顶层 declared
    for plugin_dir in sorted(plugin_dirs_by_name.values(), key=lambda p: (p.parent.name, p.name)):
        if plugin_dir.name not in declared_names:
            violations.append(f"plugin {plugin_dir.name} 未在 Claude 顶层 marketplace 注册")
        if codex_path.exists() and plugin_dir.name not in codex_declared_names:
            violations.append(f"plugin {plugin_dir.name} 未在 Codex 顶层 marketplace 注册")
        # 子 marketplace.json 校验
        sub_mp = plugin_dir / "marketplace.json"
        if not sub_mp.exists():
            violations.append(f"{plugin_dir.name}/marketplace.json 缺失")
            continue
        try:
            sub = json.loads(sub_mp.read_text(encoding="utf-8"))
        except Exception as exc:  # noqa: BLE001
            violations.append(f"{plugin_dir.name}/marketplace.json 解析失败: {exc}")
            continue
        missing = PLUGIN_REQUIRED - sub.keys()
        if missing:
            violations.append(f"{plugin_dir.name}/marketplace.json 缺字段 {sorted(missing)}")
        if sub.get("name") != plugin_dir.name:
            violations.append(
                f"{plugin_dir.name}/marketplace.json name={sub.get('name')!r} 与目录名不一致"
            )
        if plugin_dir.parent == plugins_root:
            violations.append(
                f"{plugin_dir.name} 必须位于 agent/plugins/{{common,public,private}}/ 之一, "
                "禁止继续放在 agent/plugins/ 根目录"
            )
        if plugin_dir.parent.name in VALID_TIERS and sub.get("tier") != plugin_dir.parent.name:
            violations.append(
                f"{plugin_dir.name}/marketplace.json tier={sub.get('tier')!r} "
                f"与目录 agent/plugins/{plugin_dir.parent.name}/ 不一致"
            )
        alias_for = sub.get("alias_for")
        if alias_for:
            if str(alias_for) not in plugin_dirs_by_name:
                violations.append(f"{plugin_dir.name}/marketplace.json alias_for 不存在: {alias_for}")
        else:
            tier = sub.get("tier")
            if tier not in VALID_TIERS:
                violations.append(f"{plugin_dir.name}/marketplace.json tier 必须为 common/private")
            if not isinstance(sub.get("input_contracts"), list):
                violations.append(f"{plugin_dir.name}/marketplace.json input_contracts 必须为数组")
            if not isinstance(sub.get("output_contracts"), list):
                violations.append(f"{plugin_dir.name}/marketplace.json output_contracts 必须为数组")
            if not isinstance(sub.get("required_skills"), list):
                violations.append(f"{plugin_dir.name}/marketplace.json required_skills 必须为数组")
            if not isinstance(sub.get("web_monitor"), dict):
                violations.append(f"{plugin_dir.name}/marketplace.json web_monitor 必须为对象")
            else:
                for web_field in ("domain", "menu", "route_id", "status"):
                    if not sub["web_monitor"].get(web_field):
                        violations.append(
                            f"{plugin_dir.name}/marketplace.json web_monitor 缺字段 {web_field}"
                        )
            skills = set(sub.get("skills") or [])
            required_skills = set(sub.get("required_skills") or [])
            missing_required_skills = required_skills - skills
            if missing_required_skills:
                violations.append(
                    f"{plugin_dir.name}/marketplace.json required_skills 未在 skills 中声明: "
                    f"{sorted(missing_required_skills)}"
                )
            if tier == "common" and sub.get("research_domain") is not None:
                violations.append(f"{plugin_dir.name}/marketplace.json common plugin research_domain 必须为 null")
            if tier == "private":
                domain = sub.get("research_domain")
                if domain not in VALID_PRIVATE_DOMAINS:
                    violations.append(
                        f"{plugin_dir.name}/marketplace.json private plugin research_domain 必须为 factor/strategy/model"
                    )
                if "standard" not in skills:
                    violations.append(f"{plugin_dir.name}/marketplace.json private plugin 必须包含 standard skill")
                illegal_inputs = sorted(set(sub.get("input_contracts") or []) - PRIVATE_ALLOWED_INPUTS)
                if illegal_inputs:
                    violations.append(
                        f"{plugin_dir.name}/marketplace.json private plugin 输入契约非法: {illegal_inputs}"
                    )
                expected_output = PRIVATE_OUTPUT_BY_DOMAIN.get(domain)
                if expected_output and expected_output not in set(sub.get("output_contracts") or []):
                    violations.append(
                        f"{plugin_dir.name}/marketplace.json private plugin 输出契约必须包含 {expected_output}"
                    )
                if not sub.get("research_catalog"):
                    violations.append(f"{plugin_dir.name}/marketplace.json private plugin 必须声明 research_catalog")
        codex_manifest = plugin_dir / ".codex-plugin" / "plugin.json"
        if not codex_manifest.exists():
            violations.append(f"{plugin_dir.name}/.codex-plugin/plugin.json 缺失")
            continue
        try:
            manifest = json.loads(codex_manifest.read_text(encoding="utf-8"))
        except Exception as exc:  # noqa: BLE001
            violations.append(f"{plugin_dir.name}/.codex-plugin/plugin.json 解析失败: {exc}")
            continue
        missing_manifest = CODEX_MANIFEST_REQUIRED - manifest.keys()
        if missing_manifest:
            violations.append(
                f"{plugin_dir.name}/.codex-plugin/plugin.json 缺字段 {sorted(missing_manifest)}"
            )
        if manifest.get("name") != plugin_dir.name:
            violations.append(
                f"{plugin_dir.name}/.codex-plugin/plugin.json name={manifest.get('name')!r} 与目录名不一致"
            )
        skills_path = manifest.get("skills")
        if sub.get("skills"):
            if skills_path != "./codex-skills/":
                violations.append(
                    f"{plugin_dir.name}/.codex-plugin/plugin.json skills 必须为 './codex-skills/'"
                )
            codex_skills_dir = plugin_dir / "codex-skills"
            if not codex_skills_dir.is_dir():
                violations.append(f"{plugin_dir.name}/codex-skills 缺失")
            else:
                for skill_name in sub.get("skills", []):
                    wrapper = codex_skills_dir / str(skill_name) / "SKILL.md"
                    if not wrapper.is_file():
                        violations.append(
                            f"{plugin_dir.name}/codex-skills/{skill_name}/SKILL.md 缺失"
                        )

    return {
        "status": "PASS" if not violations else "FAIL",
        "violations": violations,
        "plugin_count": len(plugins),
    }
