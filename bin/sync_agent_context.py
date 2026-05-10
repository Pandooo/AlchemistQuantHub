#!/usr/bin/env python3
"""注册 agent/plugins + agent/subagents 到项目根 .claude/ 与 .claude-plugin/。

参考 AAQ bin/sync_agent_context.py 做法, AQH 简化版:
- agent/plugins/auto-data + agent/plugins/auto-factor → .claude-plugin/marketplace.json (注册)
- agent/skills/* 暴露给 Claude → .claude/skills/<skill> symlink (集中可发现)
- agent/subagents/*.md → .claude/agents/<sub>.md symlink (Claude 自动按这个目录加载 subagent)

Idempotent: 重复运行不破坏已正确的链接, 自动清理过期的。
"""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLUGINS_SRC = ROOT / "agent" / "plugins"
SKILLS_SRC = ROOT / "agent" / "skills"
SUBAGENTS_SRC = ROOT / "agent" / "subagents"

CLAUDE_DIR = ROOT / ".claude"
CLAUDE_SKILLS_DIR = CLAUDE_DIR / "skills"
CLAUDE_AGENTS_DIR = CLAUDE_DIR / "agents"
CLAUDE_PLUGIN_DIR = ROOT / ".claude-plugin"
MARKETPLACE_PATH = CLAUDE_PLUGIN_DIR / "marketplace.json"

OWNER_NAME = "panyue"
PROJECT_NAME = "alchemist-quant-hub"
PROJECT_VERSION = "1.0.0a5"


def _remove(path: Path) -> None:
    if path.is_symlink() or path.is_file():
        path.unlink()
    elif path.is_dir():
        shutil.rmtree(path)


def _ensure_symlink(link_path: Path, target: Path) -> str:
    """建立 link_path → target (相对路径) symlink, idempotent。

    返回 'created' / 'updated' / 'unchanged'。
    """
    link_path.parent.mkdir(parents=True, exist_ok=True)
    rel = Path(os.path.relpath(target.resolve(), start=link_path.parent.resolve()))
    if link_path.is_symlink():
        if Path(os.readlink(link_path)) == rel:
            return "unchanged"
        link_path.unlink()
        link_path.symlink_to(rel)
        return "updated"
    if link_path.exists():
        _remove(link_path)
    link_path.symlink_to(rel)
    return "created"


def _collect_plugin_owned_skills() -> set[str]:
    """收集 agent/plugins/*/skills/ 引用过的 skill 实际目标 (str-resolved)。"""
    owned: set[str] = set()
    if not PLUGINS_SRC.exists():
        return owned
    for plugin_dir in sorted(PLUGINS_SRC.iterdir()):
        if not plugin_dir.is_dir():
            continue
        skills_subdir = plugin_dir / "skills"
        if not skills_subdir.is_dir():
            continue
        for entry in skills_subdir.iterdir():
            try:
                target = entry.resolve()
            except OSError:
                continue
            owned.add(str(target))
    return owned


def sync_skills() -> dict[str, list[str]]:
    """同步 agent/skills/ 到 .claude/skills/。

    策略 (避免同名冲突 data/align vs factor/align):
    - 已被某 plugin 引用的 skill → 由 plugin 自身 skills/ 子目录发现 (不重复注册根)
    - 未被任何 plugin 引用的根级独立 skill → 扁平 symlink 到 .claude/skills/<name>
    """
    CLAUDE_SKILLS_DIR.mkdir(parents=True, exist_ok=True)
    plugin_owned = _collect_plugin_owned_skills()
    desired: dict[str, Path] = {}
    if SKILLS_SRC.exists():
        for domain_dir in sorted(SKILLS_SRC.iterdir()):
            if not domain_dir.is_dir():
                continue
            for skill_dir in sorted(domain_dir.iterdir()):
                if not skill_dir.is_dir():
                    continue
                if not (skill_dir / "SKILL.md").is_file():
                    continue
                if str(skill_dir.resolve()) in plugin_owned:
                    continue
                if skill_dir.name in desired:
                    raise RuntimeError(
                        f"根级 skill 名冲突: {skill_dir.name} 同时在 "
                        f"{desired[skill_dir.name]} 和 {skill_dir}"
                    )
                desired[skill_dir.name] = skill_dir

    actions: dict[str, list[str]] = {"created": [], "updated": [], "removed": [], "unchanged": []}
    for name, src in desired.items():
        result = _ensure_symlink(CLAUDE_SKILLS_DIR / name, src)
        actions[result].append(name)
    for existing in list(CLAUDE_SKILLS_DIR.iterdir()):
        if existing.name not in desired:
            _remove(existing)
            actions["removed"].append(existing.name)
    return actions


def sync_subagents() -> dict[str, list[str]]:
    """agent/subagents/*.md → .claude/agents/<name>.md (Claude 自动按 .md 加载 subagent)."""
    CLAUDE_AGENTS_DIR.mkdir(parents=True, exist_ok=True)
    desired: dict[str, Path] = {}
    if SUBAGENTS_SRC.exists():
        for f in sorted(SUBAGENTS_SRC.glob("*.md")):
            desired[f.name] = f
    actions: dict[str, list[str]] = {"created": [], "updated": [], "removed": [], "unchanged": []}
    for name, src in desired.items():
        result = _ensure_symlink(CLAUDE_AGENTS_DIR / name, src)
        actions[result].append(name)
    for existing in list(CLAUDE_AGENTS_DIR.iterdir()):
        if existing.is_symlink() and existing.name not in desired:
            _remove(existing)
            actions["removed"].append(existing.name)
    return actions


def sync_plugin_marketplace() -> dict:
    """生成 .claude-plugin/marketplace.json, 列 agent/plugins/* 下的 plugin。"""
    CLAUDE_PLUGIN_DIR.mkdir(parents=True, exist_ok=True)
    plugins: list[dict] = []
    if PLUGINS_SRC.exists():
        for plugin_dir in sorted(PLUGINS_SRC.iterdir()):
            if not plugin_dir.is_dir():
                continue
            market_path = plugin_dir / "marketplace.json"
            if not market_path.is_file():
                continue
            try:
                meta = json.loads(market_path.read_text(encoding="utf-8"))
            except Exception:
                meta = {}
            plugins.append(
                {
                    "name": meta.get("name", plugin_dir.name),
                    "source": f"./agent/plugins/{plugin_dir.name}",
                    "description": meta.get("description", f"{plugin_dir.name} plugin"),
                    "version": meta.get("version", "0.1.0"),
                }
            )
    payload = {
        "name": PROJECT_NAME,
        "owner": {"name": OWNER_NAME},
        "metadata": {
            "description": "AlchemistQuantHub — agent + 人共治的量化研究平台 2.0",
            "version": PROJECT_VERSION,
            "pluginRoot": "./agent/plugins",
        },
        "plugins": plugins,
    }
    MARKETPLACE_PATH.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return payload


def main() -> int:
    print(f"AQH agent context sync (root: {ROOT})")
    print()

    print("[1/3] 同步 plugin marketplace → .claude-plugin/marketplace.json")
    payload = sync_plugin_marketplace()
    print(f"  注册 {len(payload['plugins'])} plugin:")
    for p in payload["plugins"]:
        print(f"    - {p['name']:20s} {p['source']:40s} v{p['version']}")

    print()
    print("[2/3] 同步 agent/skills/* → .claude/skills/<skill>")
    skill_actions = sync_skills()
    total = sum(len(v) for v in skill_actions.values())
    print(f"  共 {total} skill (created/updated/unchanged/removed: "
          f"{len(skill_actions['created'])}/{len(skill_actions['updated'])}/"
          f"{len(skill_actions['unchanged'])}/{len(skill_actions['removed'])})")
    if skill_actions["created"]:
        print(f"    + 新增: {', '.join(skill_actions['created'])}")
    if skill_actions["removed"]:
        print(f"    - 移除: {', '.join(skill_actions['removed'])}")

    print()
    print("[3/3] 同步 agent/subagents/*.md → .claude/agents/")
    sub_actions = sync_subagents()
    total = sum(len(v) for v in sub_actions.values())
    print(f"  共 {total} subagent (created/updated/unchanged/removed: "
          f"{len(sub_actions['created'])}/{len(sub_actions['updated'])}/"
          f"{len(sub_actions['unchanged'])}/{len(sub_actions['removed'])})")

    print()
    print("✅ agent context 注册完成. .claude/ 和 .claude-plugin/ 已就位")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
