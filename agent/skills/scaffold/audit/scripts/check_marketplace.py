"""check_marketplace — Claude/Codex 顶层 + 各 plugin marketplace/manifest 字段一致性."""
from __future__ import annotations

import json
import re
from pathlib import Path

PLUGIN_NAME_RE = re.compile(r"^auto-[a-z][a-z0-9-]*$")
VERSION_RE = re.compile(r"^\d+\.\d+(\.\d+)?(a\d+|b\d+|rc\d+)?$")

PLUGIN_REQUIRED = {"name", "version", "description", "commands_dir"}
TOP_PLUGIN_REQUIRED = {"name", "source", "description", "version"}
CODEX_PLUGIN_REQUIRED = {"name", "source", "policy", "category"}
CODEX_POLICY_REQUIRED = {"installation", "authentication"}
CODEX_MANIFEST_REQUIRED = {"name", "version", "description", "interface"}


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
    for plugin_dir in sorted(plugins_root.iterdir()):
        if not plugin_dir.is_dir():
            continue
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
