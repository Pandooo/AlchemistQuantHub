#!/usr/bin/env python3
"""注册 agent/plugins + agent/subagents 到 Claude、Codex 与 Antigravity 的本地发现面。

扁平插件架构 (2026-12-10):
- agent/plugins/*/marketplace.json → .claude-plugin/marketplace.json (Claude 注册)
- agent/plugins/*/.codex-plugin/plugin.json → Codex plugin manifest
- agent/plugins/* → .agents/plugins/marketplace.json (Codex repo-local marketplace)
- agent/plugins/* → .agents/plugins.json + .agents/plugin-commands/<plugin>/SKILL.md (Antigravity)
- agent/skills/* 暴露给 Claude → .claude/skills/<skill> symlink (仅未归属任何 plugin 的独立 skill)
- agent/subagents/*.md → .claude/agents/<sub>.md symlink

Idempotent: 重复运行不破坏已正确的链接, 自动清理过期的。
"""

from __future__ import annotations

import json
import os
import shutil
import tomllib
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
CODEX_MARKETPLACE_DIR = ROOT / ".agents" / "plugins"
CODEX_MARKETPLACE_PATH = CODEX_MARKETPLACE_DIR / "marketplace.json"
CODEX_SKILLS_DIRNAME = "codex-skills"
ANTIGRAVITY_DIR = ROOT / ".agents"
ANTIGRAVITY_PLUGINS_JSON = ANTIGRAVITY_DIR / "plugins.json"
ANTIGRAVITY_SKILLS_JSON = ANTIGRAVITY_DIR / "skills.json"
ANTIGRAVITY_PLUGIN_COMMANDS_DIR = ANTIGRAVITY_DIR / "plugin-commands"

def _read_project_version() -> str:
    pyproject = ROOT / "pyproject.toml"
    if pyproject.exists():
        try:
            data = tomllib.loads(pyproject.read_text(encoding="utf-8"))
            ver = (data.get("project") or {}).get("version")
            if ver:
                return str(ver)
        except Exception:
            pass
    return "2.0.0a0"


OWNER_NAME = "panyue"
PROJECT_NAME = "alchemist-quant-hub"
PROJECT_VERSION = _read_project_version()

PLUGIN_SKILL_DOMAINS = {
    "auto-aliyun": "aliyun",
    "auto-compute": "compute",
    "auto-data": "data",
    "auto-factor": "factor",
    "auto-literature": "literature",
    "auto-quant-core": "core",
    "auto-scaffold": "scaffold",
    "auto-strategy": "strategy",
}

PLUGIN_DISPLAY_NAMES = {
    "auto-aliyun": "AQH Auto Aliyun",
    "auto-compute": "AQH Auto Compute",
    "auto-data": "AQH Auto Data",
    "auto-factor": "AQH Auto Factor",
    "auto-literature": "AQH Auto Literature",
    "auto-quant-core": "AQH Auto Quant Core",
    "auto-scaffold": "AQH Auto Scaffold",
    "auto-strategy": "AQH Auto Strategy",
}

PLUGIN_DEFAULT_PROMPTS = {
    "auto-aliyun": [
        "通过 aliyun-access 连接 quant02 并核对 Lakebase 公共与个人目录",
        "使用 aliyun-data-ops 盘点云上可用标准数据，缺口走 aliyun-data-build 构建",
        "使用 aliyun-cloud-run / aliyun-gpu-queue 上云冒烟与训练，或通过 aliyun-submit 提交产物",
    ],
    "auto-compute": [
        "按 dl-train 标准规范构建深度学习训练器并执行上云前本地门禁与显存预算检查",
        "将研究任务打包并同步到第三方云 GPU（Featurize / 通用 SSH 云实例）执行与回收结果",
    ],
    "auto-data": [
        "使用 gild/gogoal 等数据源 skill 查询字段与数据字典",
        "按 matrix / pool / feature 规范设计标准数据构建规则",
        "对标准数据执行 align 与 dq 质量检查",
    ],
    "auto-factor": [
        "启动一个因子研究的 spec 到对齐与经验沉淀流程",
        "检查某个 research 因子的下一步",
    ],
    "auto-literature": [
        "筛选文献池里的新增研报",
        "粗读一个 triage 研报并判断是否入 research",
    ],
    "auto-quant-core": [
        "改进 quant_core 子模块并跑对齐检查",
        "审计 quant_core 改动后的公共接口",
    ],
    "auto-scaffold": [
        "运行全局治理审计",
        "新建一个 plugin 脚手架",
        "审计一个 plugin 的契约",
    ],
    "auto-strategy": [
        "启动一个策略研究的 spec 到对齐与经验沉淀流程",
        "检查某个 strategy research 的下一步",
    ],
}

CODEX_CODE_CAPABILITIES = {
    "auto-aliyun": ["Interactive", "Read", "Write"],
    "auto-data": ["Interactive", "Read", "Write"],
    "auto-literature": ["Interactive", "Read", "Write"],
    "auto-compute": ["Interactive", "Read", "Write"],
    "auto-factor": ["Interactive", "Read", "Write"],
    "auto-quant-core": ["Interactive", "Read", "Write"],
    "auto-strategy": ["Interactive", "Read", "Write"],
    "auto-scaffold": ["Interactive", "Read", "Write"],
}

# 该 plugin 在早期没有 plugin/skills 软链, 其 skill 通过 .claude/skills 根级入口暴露。
# Codex 需要 plugin 内 ./skills/, 但 Claude 侧保留历史根级入口以避免使用方式变化。
CLAUDE_ROOT_COMPAT_PLUGINS = {"auto-literature"}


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


def _write_json_if_changed(path: Path, payload: dict) -> str:
    """写 JSON, 返回 created / updated / unchanged。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    if path.exists():
        old = path.read_text(encoding="utf-8")
        if old == text:
            return "unchanged"
        path.write_text(text, encoding="utf-8")
        return "updated"
    path.write_text(text, encoding="utf-8")
    return "created"


def _write_text_if_changed(path: Path, text: str) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        old = path.read_text(encoding="utf-8")
        if old == text:
            return "unchanged"
        path.write_text(text, encoding="utf-8")
        return "updated"
    path.write_text(text, encoding="utf-8")
    return "created"


def _iter_plugin_dirs() -> list[Path]:
    if not PLUGINS_SRC.exists():
        return []
    plugin_dirs = [
        plugin_dir
        for plugin_dir in sorted(PLUGINS_SRC.iterdir())
        if plugin_dir.is_dir() and (plugin_dir / "marketplace.json").is_file()
    ]
    return sorted(plugin_dirs, key=lambda p: p.name)


def _plugin_rel_path(plugin_dir: Path) -> str:
    return f"./{plugin_dir.relative_to(ROOT).as_posix()}"


def _read_plugin_meta(plugin_dir: Path) -> dict:
    market_path = plugin_dir / "marketplace.json"
    try:
        return json.loads(market_path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _resolve_skill_dir(plugin_name: str, skill_name: str) -> Path | None:
    """按 plugin 默认 domain 解析 skill 目录; 必要时退化为唯一匹配。"""
    preferred = PLUGIN_SKILL_DOMAINS.get(plugin_name)
    domains = [preferred] if preferred else []
    if SKILLS_SRC.exists():
        domains.extend(
            d.name for d in sorted(SKILLS_SRC.iterdir()) if d.is_dir() and d.name not in domains
        )
    for domain in domains:
        if domain is None:
            continue
        candidate = SKILLS_SRC / domain / skill_name
        if (candidate / "SKILL.md").is_file():
            return candidate

    matches = []
    if SKILLS_SRC.exists():
        for domain_dir in sorted(SKILLS_SRC.iterdir()):
            candidate = domain_dir / skill_name
            if (candidate / "SKILL.md").is_file():
                matches.append(candidate)
    return matches[0] if len(matches) == 1 else None


def _extract_frontmatter_description(md_file: Path, fallback: str) -> str:
    try:
        text = md_file.read_text(encoding="utf-8")
    except Exception:
        return fallback
    if not text.startswith("---"):
        return fallback
    parts = text.split("---", 2)
    if len(parts) < 3:
        return fallback
    lines = parts[1].splitlines()
    for index, line in enumerate(lines):
        if not line.startswith("description:"):
            continue
        value = line.split(":", 1)[1].strip()
        if value in {">", ">-", "|", "|-"}:
            continuation: list[str] = []
            for following in lines[index + 1 :]:
                if following and not following[0].isspace():
                    break
                stripped = following.strip()
                if stripped:
                    continuation.append(stripped)
            return " ".join(continuation) or fallback
        return value.strip('"').strip("'") or fallback
    return fallback


def _extract_skill_description(skill_dir: Path, fallback: str) -> str:
    return _extract_frontmatter_description(skill_dir / "SKILL.md", fallback)


def _render_codex_skill_wrapper(plugin_name: str, skill_name: str, skill_dir: Path) -> str:
    rel_skill_md = skill_dir.relative_to(ROOT) / "SKILL.md"
    description = _extract_skill_description(skill_dir, f"{plugin_name}:{skill_name} skill")
    return (
        "---\n"
        f"name: {skill_name}\n"
        f"description: {json.dumps(description, ensure_ascii=False)}\n"
        "---\n\n"
        f"# {plugin_name}:{skill_name}\n\n"
        "这是 Codex 插件注册用的轻量 wrapper。AQH 的 skill 事实源仍在项目内 canonical 路径, "
        "不要在本目录维护第二套业务逻辑。\n\n"
        "## Canonical Source\n\n"
        f"- `{rel_skill_md}`\n\n"
        "## 使用规则\n\n"
        "1. 先按 AGENTS.md 的目录纪律读取相关 README。\n"
        f"2. 打开 `{rel_skill_md}` 并遵循其中完整流程。\n"
        "3. 若 canonical skill 引用 `scripts/` / `templates/` / `references/`, "
        "一律相对 canonical skill 目录解析, 不相对本 wrapper 目录解析。\n"
        "4. 修改业务逻辑时只改 canonical skill 或对应业务模块; 本 wrapper 由 `bin/sync_agent_context.py` 再生成。\n"
    )


def sync_plugin_skill_links() -> dict[str, list[str]]:
    """根据 plugin marketplace.json#skills 同步 plugin/skills/ 软链。

    这层是 Claude/Codex 共用的物理发现面: Claude 仍看原 commands/marketplace,
    Codex manifest 通过 ./skills/ 暴露同一批 SKILL.md。
    """
    actions: dict[str, list[str]] = {
        "created": [],
        "updated": [],
        "removed": [],
        "unchanged": [],
        "missing": [],
    }
    for plugin_dir in _iter_plugin_dirs():
        meta = _read_plugin_meta(plugin_dir)
        desired_names = [str(name) for name in meta.get("skills", [])]
        skills_subdir = plugin_dir / "skills"

        for skill_name in desired_names:
            target = _resolve_skill_dir(plugin_dir.name, skill_name)
            label = f"{plugin_dir.name}/{skill_name}"
            if target is None:
                actions["missing"].append(label)
                continue
            result = _ensure_symlink(skills_subdir / skill_name, target)
            actions[result].append(label)

        if skills_subdir.is_dir():
            desired = set(desired_names)
            for existing in list(skills_subdir.iterdir()):
                if existing.name in desired:
                    continue
                if existing.is_symlink():
                    _remove(existing)
                    actions["removed"].append(f"{plugin_dir.name}/{existing.name}")

    return actions


def sync_codex_skill_wrappers() -> dict[str, list[str]]:
    """生成真实目录的 Codex skill wrappers。

    Codex 安装器不会可靠打包 plugin/skills 下的 symlink, 所以 manifest 指向
    codex-skills/ 里的轻量 wrapper。业务事实源仍是 agent/skills/*/SKILL.md。
    """
    actions: dict[str, list[str]] = {
        "created": [],
        "updated": [],
        "removed": [],
        "unchanged": [],
        "missing": [],
    }
    for plugin_dir in _iter_plugin_dirs():
        meta = _read_plugin_meta(plugin_dir)
        desired_names = [str(name) for name in meta.get("skills", [])]
        wrappers_dir = plugin_dir / CODEX_SKILLS_DIRNAME
        desired = set()

        for skill_name in desired_names:
            target = _resolve_skill_dir(plugin_dir.name, skill_name)
            label = f"{plugin_dir.name}/{skill_name}"
            if target is None:
                actions["missing"].append(label)
                continue
            desired.add(skill_name)
            result = _write_text_if_changed(
                wrappers_dir / skill_name / "SKILL.md",
                _render_codex_skill_wrapper(plugin_dir.name, skill_name, target),
            )
            actions[result].append(label)

        if wrappers_dir.is_dir():
            for existing in list(wrappers_dir.iterdir()):
                if existing.name not in desired:
                    _remove(existing)
                    actions["removed"].append(f"{plugin_dir.name}/{existing.name}")

    return actions


def _collect_plugin_owned_skills() -> set[str]:
    """收集 agent/plugins/{common,private}/*/skills/ 引用过的 skill 实际目标。"""
    owned: set[str] = set()
    for plugin_dir in _iter_plugin_dirs():
        if plugin_dir.name in CLAUDE_ROOT_COMPAT_PLUGINS:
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
            if f.name == "README.md":
                continue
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
    """生成 .claude-plugin/marketplace.json, 列全部扁平 plugin。"""
    CLAUDE_PLUGIN_DIR.mkdir(parents=True, exist_ok=True)
    plugins: list[dict] = []
    for plugin_dir in _iter_plugin_dirs():
        meta = _read_plugin_meta(plugin_dir)
        entry = {
            "name": meta.get("name", plugin_dir.name),
            "source": _plugin_rel_path(plugin_dir),
            "description": meta.get("description", f"{plugin_dir.name} plugin"),
            "version": meta.get("version", "0.1.0"),
        }
        for key in ("tier", "alias_for", "research_domain", "workflow_kind"):
            if key in meta:
                entry[key] = meta[key]
        plugins.append(entry)
    payload = {
        "name": PROJECT_NAME,
        "owner": {"name": OWNER_NAME},
        "metadata": {
            "description": "AlchemistQuantHub — 个人云上优先量化研究平台",
            "version": PROJECT_VERSION,
            "pluginRoot": "./agent/plugins",
            "pluginRoots": ["./agent/plugins"],
        },
        "plugins": plugins,
    }
    _write_json_if_changed(MARKETPLACE_PATH, payload)
    return payload


def _codex_plugin_manifest(plugin_dir: Path, meta: dict) -> dict:
    name = meta.get("name", plugin_dir.name)
    display_name = PLUGIN_DISPLAY_NAMES.get(plugin_dir.name, name.replace("-", " ").title())
    description = meta.get("description", f"{plugin_dir.name} plugin")
    author = str(meta.get("author") or OWNER_NAME)
    prompts = PLUGIN_DEFAULT_PROMPTS.get(plugin_dir.name, [description[:120]])
    payload: dict = {
        "name": name,
        "version": meta.get("version", "0.1.0"),
        "description": description,
        "author": {"name": author},
        "license": "UNLICENSED",
        "keywords": [
            "aqh",
            "quant",
            "agent",
            str(meta.get("tier", "plugin")),
            str(meta.get("research_domain") or "platform"),
            plugin_dir.name,
        ],
        "interface": {
            "displayName": display_name,
            "shortDescription": description[:120],
            "longDescription": (
                f"{description}\n\n"
                "Codex 使用本 manifest 发现 AQH 插件; Claude 继续使用同目录 "
                "marketplace.json 与 commands/ 入口。"
            ),
            "developerName": author,
            "category": "Productivity",
            "capabilities": CODEX_CODE_CAPABILITIES.get(plugin_dir.name, ["Interactive"]),
            "defaultPrompt": prompts[:3],
            "brandColor": "#0F766E",
        },
    }
    if (plugin_dir / CODEX_SKILLS_DIRNAME).is_dir():
        payload["skills"] = f"./{CODEX_SKILLS_DIRNAME}/"
    for key in (
        "tier",
        "alias_for",
        "research_domain",
        "workflow_kind",
        "input_contracts",
        "output_contracts",
        "required_skills",
        "research_catalog",
    ):
        if key in meta:
            payload[key] = meta[key]
    return payload


def sync_codex_plugin_manifests() -> dict[str, list[str]]:
    """为每个 agent plugin 生成 Codex 标准 .codex-plugin/plugin.json。"""
    actions: dict[str, list[str]] = {"created": [], "updated": [], "unchanged": []}
    for plugin_dir in _iter_plugin_dirs():
        meta = _read_plugin_meta(plugin_dir)
        result = _write_json_if_changed(
            plugin_dir / ".codex-plugin" / "plugin.json",
            _codex_plugin_manifest(plugin_dir, meta),
        )
        actions[result].append(plugin_dir.name)
    return actions


def sync_codex_marketplace() -> dict:
    """生成 .agents/plugins/marketplace.json, 供 Codex repo-local marketplace 发现。"""
    CODEX_MARKETPLACE_DIR.mkdir(parents=True, exist_ok=True)
    plugins: list[dict] = []
    for plugin_dir in _iter_plugin_dirs():
        meta = _read_plugin_meta(plugin_dir)
        entry = {
            "name": meta.get("name", plugin_dir.name),
                "source": {
                    "source": "local",
                    "path": _plugin_rel_path(plugin_dir),
                },
            "policy": {
                "installation": "AVAILABLE",
                "authentication": "ON_INSTALL",
            },
            "category": "Productivity",
        }
        for key in ("tier", "alias_for", "research_domain", "workflow_kind"):
            if key in meta:
                entry[key] = meta[key]
        plugins.append(entry)
    payload = {
        "name": PROJECT_NAME,
        "interface": {"displayName": "AlchemistQuantHub"},
        "plugins": plugins,
    }
    _write_json_if_changed(CODEX_MARKETPLACE_PATH, payload)
    return payload


def sync_antigravity_plugin_manifests() -> dict[str, list[str]]:
    """根据 marketplace.json 同步每个 plugin 根目录的 plugin.json，供 Antigravity 原生插件发现。"""
    actions: dict[str, list[str]] = {"created": [], "updated": [], "unchanged": []}
    for plugin_dir in _iter_plugin_dirs():
        manifest_path = plugin_dir / "plugin.json"
        meta = _read_plugin_meta(plugin_dir)
        author = str(meta.get("author") or OWNER_NAME)
        payload = {
            "name": meta.get("name", plugin_dir.name),
            "version": meta.get("version", "0.1.0"),
            "author": author,
            "description": meta.get("description", f"{plugin_dir.name} plugin"),
        }
        result = _write_json_if_changed(manifest_path, payload)
        actions[result].append(plugin_dir.name)
    return actions


def _resolve_plugin_command_file(plugin_dir: Path, meta: dict) -> Path | None:
    """解析 plugin 主命令文件, 统一优先匹配 commands/<plugin_dir.name>.md。"""
    commands_dir = plugin_dir / str(meta.get("commands_dir") or "commands")
    if not commands_dir.is_dir():
        return None
    canonical = commands_dir / f"{plugin_dir.name}.md"
    if canonical.is_file():
        return canonical
    md_files = sorted(p for p in commands_dir.glob("*.md") if p.is_file())
    return md_files[0] if len(md_files) == 1 else None


def _render_antigravity_command_wrapper(plugin_name: str, cmd_file: Path, fallback_desc: str) -> str:
    rel_cmd_md = cmd_file.relative_to(ROOT).as_posix()
    description = _extract_frontmatter_description(cmd_file, fallback_desc)
    return (
        "---\n"
        f"name: {plugin_name}\n"
        f"description: {json.dumps(description, ensure_ascii=False)}\n"
        "---\n\n"
        f"# /{plugin_name} — {plugin_name} 插件主入口\n\n"
        "这是 Antigravity `/` 菜单适配用的轻量入口包装层（由 `bin/sync_agent_context.py` 自动生成）。\n"
        "插件的编排与路由事实源仍在插件自身的 `commands/` 目录，不要在本目录维护第二套逻辑。\n\n"
        "## Canonical Command Source\n\n"
        f"- `{rel_cmd_md}`\n\n"
        "## 使用规则\n\n"
        f"1. 立即读取 `{rel_cmd_md}` 并严格按其中的路由决策表、流程编排与门控规范处理用户请求。\n"
        "2. 路由到子 skill 或引用 `scripts/` / `references/` 时，一律以对应插件目录与 `agent/skills/` 下的 canonical 路径为准。\n"
        f"3. 修改插件主入口逻辑时只改 `{rel_cmd_md}`，再运行 `bin/sync_agent_context.py` 刷新本包装层。\n"
    )


def sync_antigravity_plugin_command_wrappers() -> dict[str, list[str]]:
    """为每个 plugin 的 commands/<plugin-name>.md 生成 .agents/plugin-commands/<plugin-name>/SKILL.md。

    Antigravity 不扫描插件内的 commands/ 目录, 通过 .agents/skills.json 注册本轻量包装层,
    使所有插件主入口可在 Antigravity 中直接通过 /<plugin-name> 唤出, 且不污染 agent/skills/ 与插件自身结构。
    """
    actions: dict[str, list[str]] = {
        "created": [],
        "updated": [],
        "removed": [],
        "unchanged": [],
        "missing": [],
    }
    desired: set[str] = set()
    for plugin_dir in _iter_plugin_dirs():
        meta = _read_plugin_meta(plugin_dir)
        plugin_name = plugin_dir.name
        cmd_file = _resolve_plugin_command_file(plugin_dir, meta)
        if cmd_file is None:
            actions["missing"].append(plugin_name)
            continue
        desired.add(plugin_name)
        fallback_desc = str(meta.get("description") or f"{plugin_name} plugin 主入口")
        result = _write_text_if_changed(
            ANTIGRAVITY_PLUGIN_COMMANDS_DIR / plugin_name / "SKILL.md",
            _render_antigravity_command_wrapper(plugin_name, cmd_file, fallback_desc),
        )
        actions[result].append(plugin_name)

    if ANTIGRAVITY_PLUGIN_COMMANDS_DIR.is_dir():
        for existing in list(ANTIGRAVITY_PLUGIN_COMMANDS_DIR.iterdir()):
            if existing.name not in desired:
                _remove(existing)
                actions["removed"].append(existing.name)

    return actions


def sync_antigravity_configs() -> dict[str, int]:
    """生成 .agents/plugins.json 与 .agents/skills.json，供 Antigravity 发现全量插件、插件入口与独立 skill。"""
    ANTIGRAVITY_DIR.mkdir(parents=True, exist_ok=True)
    plugins_payload = {
        "entries": [
            {"path": "agent/plugins"},
        ]
    }
    _write_json_if_changed(ANTIGRAVITY_PLUGINS_JSON, plugins_payload)

    plugin_owned = _collect_plugin_owned_skills()
    domain_skills: dict[str, list[str]] = {}
    if SKILLS_SRC.exists():
        for domain_dir in sorted(SKILLS_SRC.iterdir()):
            if not domain_dir.is_dir():
                continue
            standalone: list[str] = []
            for skill_dir in sorted(domain_dir.iterdir()):
                if not skill_dir.is_dir() or not (skill_dir / "SKILL.md").is_file():
                    continue
                if str(skill_dir.resolve()) in plugin_owned:
                    continue
                standalone.append(skill_dir.name)
            if standalone:
                domain_skills[domain_dir.name] = standalone

    skill_entries: list[dict] = []
    plugin_command_count = 0
    if ANTIGRAVITY_PLUGIN_COMMANDS_DIR.is_dir():
        plugin_command_names = sorted(
            d.name
            for d in ANTIGRAVITY_PLUGIN_COMMANDS_DIR.iterdir()
            if d.is_dir() and (d / "SKILL.md").is_file()
        )
        if plugin_command_names:
            skill_entries.append({"path": ".agents/plugin-commands"})
            plugin_command_count = len(plugin_command_names)

    skill_entries.extend(
        {
            "path": f"agent/skills/{domain}",
            "include_only": names,
        }
        for domain, names in sorted(domain_skills.items())
    )

    skills_payload = {"entries": skill_entries}
    _write_json_if_changed(ANTIGRAVITY_SKILLS_JSON, skills_payload)
    return {
        "plugin_roots": len(plugins_payload["entries"]),
        "plugin_commands": plugin_command_count,
        "standalone_skills": sum(len(v) for v in domain_skills.values()),
    }


def main() -> int:
    print(f"AQH agent context sync (root: {ROOT})")
    print()

    print("[1/10] 同步 agent/plugins/*/skills 软链")
    plugin_skill_actions = sync_plugin_skill_links()
    total = sum(len(v) for v in plugin_skill_actions.values())
    print(f"  共 {total} plugin skill link (created/updated/unchanged/removed/missing: "
          f"{len(plugin_skill_actions['created'])}/{len(plugin_skill_actions['updated'])}/"
          f"{len(plugin_skill_actions['unchanged'])}/{len(plugin_skill_actions['removed'])}/"
          f"{len(plugin_skill_actions['missing'])})")
    if plugin_skill_actions["missing"]:
        print(f"    ! 缺失: {', '.join(plugin_skill_actions['missing'])}")

    print()
    print("[2/10] 同步 Codex skill wrappers → agent/plugins/*/codex-skills/")
    wrapper_actions = sync_codex_skill_wrappers()
    total = sum(len(v) for v in wrapper_actions.values())
    print(f"  共 {total} wrapper (created/updated/unchanged/removed/missing: "
          f"{len(wrapper_actions['created'])}/{len(wrapper_actions['updated'])}/"
          f"{len(wrapper_actions['unchanged'])}/{len(wrapper_actions['removed'])}/"
          f"{len(wrapper_actions['missing'])})")
    if wrapper_actions["missing"]:
        print(f"    ! 缺失: {', '.join(wrapper_actions['missing'])}")

    print()
    print("[3/10] 同步 Claude plugin marketplace → .claude-plugin/marketplace.json")
    payload = sync_plugin_marketplace()
    print(f"  注册 {len(payload['plugins'])} plugin:")
    for p in payload["plugins"]:
        print(f"    - {p['name']:24s} {p['source']:44s} v{p['version']}")

    print()
    print("[4/10] 同步 Codex plugin manifest → agent/plugins/*/.codex-plugin/plugin.json")
    manifest_actions = sync_codex_plugin_manifests()
    total = sum(len(v) for v in manifest_actions.values())
    print(f"  共 {total} manifest (created/updated/unchanged: "
          f"{len(manifest_actions['created'])}/{len(manifest_actions['updated'])}/"
          f"{len(manifest_actions['unchanged'])})")

    print()
    print("[5/10] 同步 Codex marketplace → .agents/plugins/marketplace.json")
    codex_payload = sync_codex_marketplace()
    print(f"  注册 {len(codex_payload['plugins'])} plugin:")
    for p in codex_payload["plugins"]:
        print(f"    - {p['name']:24s} {p['source']['path']:44s} {p['policy']['installation']}")

    print()
    print("[6/10] 同步 agent/skills/* → .claude/skills/<skill>")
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
    print("[7/10] 同步 agent/subagents/*.md → .claude/agents/")
    sub_actions = sync_subagents()
    total = sum(len(v) for v in sub_actions.values())
    print(f"  共 {total} subagent (created/updated/unchanged/removed: "
          f"{len(sub_actions['created'])}/{len(sub_actions['updated'])}/"
          f"{len(sub_actions['unchanged'])}/{len(sub_actions['removed'])})")

    print()
    print("[8/10] 同步 Antigravity plugin.json → agent/plugins/*/plugin.json")
    agy_manifest_actions = sync_antigravity_plugin_manifests()
    total = sum(len(v) for v in agy_manifest_actions.values())
    print(f"  共 {total} plugin.json "
          f"(created/updated/unchanged: {len(agy_manifest_actions['created'])}/"
          f"{len(agy_manifest_actions['updated'])}/{len(agy_manifest_actions['unchanged'])})")

    print()
    print("[9/10] 同步 Antigravity 插件入口 wrappers → .agents/plugin-commands/<plugin>/SKILL.md")
    agy_cmd_actions = sync_antigravity_plugin_command_wrappers()
    total = sum(len(v) for v in agy_cmd_actions.values())
    print(f"  共 {total} plugin command wrapper (created/updated/unchanged/removed/missing: "
          f"{len(agy_cmd_actions['created'])}/{len(agy_cmd_actions['updated'])}/"
          f"{len(agy_cmd_actions['unchanged'])}/{len(agy_cmd_actions['removed'])}/"
          f"{len(agy_cmd_actions['missing'])})")
    if agy_cmd_actions["missing"]:
        print(f"    ! 缺少 commands/<plugin>.md: {', '.join(agy_cmd_actions['missing'])}")

    print()
    print("[10/11] 同步 Antigravity 发现配置 → .agents/{plugins,skills}.json")
    agy_cfg = sync_antigravity_configs()
    print(
        f"  注册 {agy_cfg['plugin_roots']} 个 plugin 根目录, "
        f"{agy_cfg['plugin_commands']} 个插件 `/` 入口, "
        f"{agy_cfg['standalone_skills']} 个独立 skill"
    )

    print()
    print("[11/11] 同步本地拐角路标 → {factor,strategy,data,data/{matrix,pool,feature},quant_core,ops,agent}/AGENTS.md")
    signposts_script = ROOT / "agent" / "harness" / "sync_signposts.py"
    if signposts_script.is_file():
        import importlib.util
        spec = importlib.util.spec_from_file_location("_sync_signposts", signposts_script)
        if spec and spec.loader:
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            sp = mod.sync_local(check_only=False)
            total_sp = len(sp["created"]) + len(sp["updated"]) + len(sp["unchanged"])
            print(
                f"  共 {total_sp} 份本地路标 "
                f"(created/updated/unchanged: {len(sp['created'])}/{len(sp['updated'])}/{len(sp['unchanged'])})"
            )

    print()
    print("✅ agent context 注册完成. Claude (.claude/.claude-plugin)、Codex (.agents/plugins)、Antigravity (.agents/{plugins,skills}.json + .agents/plugin-commands/) 与本地路标已就位")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
