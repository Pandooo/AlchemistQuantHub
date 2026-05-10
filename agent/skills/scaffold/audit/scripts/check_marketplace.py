"""check_marketplace — 顶层 + 各 plugin 的 marketplace.json 字段 + 路径一致性."""
from __future__ import annotations

import json
import re
from pathlib import Path

PLUGIN_NAME_RE = re.compile(r"^auto-[a-z][a-z0-9-]*$")
VERSION_RE = re.compile(r"^\d+\.\d+(\.\d+)?(a\d+|b\d+|rc\d+)?$")

PLUGIN_REQUIRED = {"name", "version", "description", "commands_dir"}
TOP_PLUGIN_REQUIRED = {"name", "source", "description", "version"}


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
        violations.append("顶层 plugins 列表为空")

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
            violations.append(f"顶层 plugin 名不合规: {name}")
        if not VERSION_RE.match(str(entry["version"])):
            violations.append(f"顶层 {name} version 不合规: {entry['version']}")
        # source 路径检查
        src = entry["source"].lstrip("./")
        if not (repo_root / src).is_dir():
            violations.append(f"顶层 {name} source 不存在: {entry['source']}")

    # 反向: 物理 plugin 都在顶层 declared
    for plugin_dir in sorted(plugins_root.iterdir()):
        if not plugin_dir.is_dir():
            continue
        if plugin_dir.name not in declared_names:
            violations.append(f"plugin {plugin_dir.name} 未在顶层 marketplace 注册")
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

    return {
        "status": "PASS" if not violations else "FAIL",
        "violations": violations,
        "plugin_count": len(plugins),
    }
