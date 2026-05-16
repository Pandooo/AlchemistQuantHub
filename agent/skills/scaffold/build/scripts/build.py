#!/usr/bin/env python3
"""scaffold/build — 统一脚手架生成入口.

详见 ../SKILL.md §4-§6.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from datetime import date
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[5]
TEMPLATES_DIR = Path(__file__).resolve().parent.parent / "templates"

VALID_DOMAINS = {"data", "factor", "strategy", "core", "scaffold", "shared", "compute"}
SKILL_NAME_RE = r"^[a-z][a-z0-9-]*$"
PLUGIN_NAME_RE = r"^auto-[a-z][a-z0-9-]*$"


def _render(template_path: Path, ctx: dict[str, str]) -> str:
    text = template_path.read_text(encoding="utf-8")
    for key, value in ctx.items():
        text = text.replace(f"{{{{{key}}}}}", value)
    return text


def _atomic_write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(content, encoding="utf-8")
    tmp.replace(path)


def _sync_agent_context() -> None:
    sync_script = REPO_ROOT / "bin" / "sync_agent_context.py"
    if sync_script.exists():
        subprocess.run([sys.executable, str(sync_script)], cwd=REPO_ROOT, check=False)


def build_skill(args: argparse.Namespace) -> int:
    import re

    if not re.match(SKILL_NAME_RE, args.name):
        print(f"[ERROR] skill name 必须 kebab-case: {args.name}", file=sys.stderr)
        return 2
    if args.domain not in VALID_DOMAINS:
        print(
            f"[ERROR] domain 不在 {sorted(VALID_DOMAINS)}: {args.domain}",
            file=sys.stderr,
        )
        return 2

    skill_dir = REPO_ROOT / "agent" / "skills" / args.domain / args.name
    plugin_dir = REPO_ROOT / "agent" / "plugins" / args.plugin
    if not plugin_dir.exists():
        print(f"[ERROR] plugin 不存在: {plugin_dir}", file=sys.stderr)
        return 2
    if skill_dir.exists():
        print(f"[ERROR] skill 已存在: {skill_dir} (覆盖请先删)", file=sys.stderr)
        return 2

    if args.dry_run:
        print(f"[dry-run] 将创建: {skill_dir}")
        print(f"[dry-run] 将注册: {plugin_dir}/marketplace.json#skills += [{args.name!r}]")
        print(f"[dry-run] 将软链: {plugin_dir}/skills/{args.name}")
        print("[dry-run] 将同步 Claude/Codex agent context")
        return 0

    ctx = {
        "SKILL_NAME": args.name,
        "DOMAIN": args.domain,
        "PLUGIN": args.plugin,
        "DESCRIPTION": args.description or f"{args.name} skill",
        "PHASE": args.phase or "forward",
        "DATE": date.today().isoformat(),
    }
    _atomic_write(
        skill_dir / "SKILL.md",
        _render(TEMPLATES_DIR / "skill.SKILL.md", ctx),
    )
    _atomic_write(
        skill_dir / "scripts" / f"{args.name.replace('-', '_')}.py",
        _render(TEMPLATES_DIR / "skill.script.py", ctx),
    )

    # 注册到 plugin marketplace.json
    mp_path = plugin_dir / "marketplace.json"
    mp = json.loads(mp_path.read_text(encoding="utf-8"))
    skills = mp.setdefault("skills", [])
    if args.name not in skills:
        skills.append(args.name)
        skills.sort()
        mp_path.write_text(
            json.dumps(mp, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )

    # plugin/skills 软链
    link_dir = plugin_dir / "skills"
    link_dir.mkdir(exist_ok=True)
    link_path = link_dir / args.name
    if not link_path.exists():
        rel_target = os.path.relpath(skill_dir, link_dir)
        os.symlink(rel_target, link_path)

    print(f"[OK] skill 创建: {skill_dir}")
    print(f"[OK] 软链: {link_path} -> {os.readlink(link_path)}")
    print(f"[OK] 注册: {mp_path}#skills")
    _sync_agent_context()
    print("[next] 跑 /auto-scaffold:audit --check skills 校验")
    return 0


def build_plugin(args: argparse.Namespace) -> int:
    import re

    full_name = args.name if args.name.startswith("auto-") else f"auto-{args.name}"
    if not re.match(PLUGIN_NAME_RE, full_name):
        print(f"[ERROR] plugin 名必须形如 auto-<stem>: {full_name}", file=sys.stderr)
        return 2

    plugin_dir = REPO_ROOT / "agent" / "plugins" / full_name
    if plugin_dir.exists():
        print(f"[ERROR] plugin 已存在: {plugin_dir}", file=sys.stderr)
        return 2

    stem = full_name[len("auto-") :]
    if args.dry_run:
        print(f"[dry-run] 将创建 plugin: {plugin_dir}")
        print(f"[dry-run] 将注册顶层 .claude-plugin/marketplace.json 与 .agents/plugins/marketplace.json")
        return 0

    ctx = {
        "PLUGIN_NAME": full_name,
        "PLUGIN_STEM": stem,
        "DESCRIPTION": args.description or f"{full_name} plugin",
        "DATE": date.today().isoformat(),
    }
    _atomic_write(
        plugin_dir / "README.md",
        _render(TEMPLATES_DIR / "plugin.README.md", ctx),
    )
    _atomic_write(
        plugin_dir / "marketplace.json",
        _render(TEMPLATES_DIR / "plugin.marketplace.json", ctx),
    )
    _atomic_write(
        plugin_dir / "commands" / f"{stem}.md",
        _render(TEMPLATES_DIR / "plugin.commands.md", ctx),
    )

    # 注册顶层 marketplace.json
    top_mp_path = REPO_ROOT / ".claude-plugin" / "marketplace.json"
    top_mp = json.loads(top_mp_path.read_text(encoding="utf-8"))
    plugins = top_mp.setdefault("plugins", [])
    if not any(p.get("name") == full_name for p in plugins):
        plugins.append(
            {
                "name": full_name,
                "source": f"./agent/plugins/{full_name}",
                "description": ctx["DESCRIPTION"],
                "version": "0.1.0",
            }
        )
        top_mp_path.write_text(
            json.dumps(top_mp, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

    print(f"[OK] plugin 创建: {plugin_dir}")
    print(f"[OK] 顶层注册: {top_mp_path}#plugins")
    _sync_agent_context()
    return 0


def build_factor(args: argparse.Namespace) -> int:
    user = args.user or os.popen("git config user.name").read().strip() or "unknown"
    target = REPO_ROOT / "factor" / "research" / user / args.name
    if target.exists():
        print(f"[ERROR] factor 池条目已存在: {target}", file=sys.stderr)
        return 2

    if args.dry_run:
        print(f"[dry-run] 将创建: {target}")
        return 0

    ctx = {
        "FACTOR_NAME": args.name,
        "USER": user,
        "DATE": date.today().isoformat(),
        "DOC_ID": args.from_doc or "(待补)",
    }
    _atomic_write(target / "SPEC.md", _render(TEMPLATES_DIR / "factor.SPEC.md", ctx))
    (target / "exploration").mkdir(parents=True, exist_ok=True)
    (target / "rounds").mkdir(parents=True, exist_ok=True)
    (target / ".gitkeep").touch()

    print(f"[OK] factor 池条目: {target}")
    print("[next] 跑 /auto-factor:spec 完善 SPEC.md")
    return 0


def build_strategy(args: argparse.Namespace) -> int:
    user = args.user or os.popen("git config user.name").read().strip() or "unknown"
    target = REPO_ROOT / "strategy" / "research" / user / args.category / args.name
    if target.exists():
        print(f"[ERROR] strategy 池条目已存在: {target}", file=sys.stderr)
        return 2

    if args.dry_run:
        print(f"[dry-run] 将创建: {target}")
        return 0

    ctx = {
        "STRATEGY_NAME": args.name,
        "USER": user,
        "CATEGORY": args.category,
        "DATE": date.today().isoformat(),
    }
    _atomic_write(target / "SPEC.md", _render(TEMPLATES_DIR / "strategy.SPEC.md", ctx))
    (target / "exploration").mkdir(parents=True, exist_ok=True)
    (target / "rounds").mkdir(parents=True, exist_ok=True)
    (target / ".gitkeep").touch()

    print(f"[OK] strategy 池条目: {target}")
    print("[next] 跑 /auto-strategy:spec 完善 SPEC.md")
    return 0


def build_core(args: argparse.Namespace) -> int:
    target = REPO_ROOT / "quant_core" / args.name
    if target.exists():
        print(f"[ERROR] quant_core 子模块已存在: {target}", file=sys.stderr)
        return 2

    if args.dry_run:
        print(f"[dry-run] 将创建: {target}")
        return 0

    ctx = {
        "MODULE_NAME": args.name,
        "DESCRIPTION": args.description or f"{args.name} 子模块",
        "DATE": date.today().isoformat(),
    }
    _atomic_write(
        target / "README.md", _render(TEMPLATES_DIR / "core.module.README.md", ctx)
    )
    _atomic_write(target / "__init__.py", '"""{{MODULE_NAME}} 子模块."""\n'.replace("{{MODULE_NAME}}", args.name))
    (target / "tests").mkdir(parents=True, exist_ok=True)

    print(f"[OK] quant_core 子模块: {target}")
    return 0


def main() -> int:
    p = argparse.ArgumentParser(description="auto-scaffold:build — 五种 target 脚手架生成")
    sub = p.add_subparsers(dest="target", required=True)

    p_skill = sub.add_parser("skill", help="新建一个 skill")
    p_skill.add_argument("name")
    p_skill.add_argument("--domain", required=True, choices=sorted(VALID_DOMAINS))
    p_skill.add_argument("--plugin", required=True, help="挂载到哪个 plugin (如 auto-data)")
    p_skill.add_argument("--description", default="")
    p_skill.add_argument("--phase", choices=["forward", "align", "backward"])
    p_skill.add_argument("--dry-run", action="store_true")
    p_skill.set_defaults(func=build_skill)

    p_plugin = sub.add_parser("plugin", help="新建一个 plugin (慎用)")
    p_plugin.add_argument("name", help="plugin stem 或全名 (auto-xxx)")
    p_plugin.add_argument("--description", default="")
    p_plugin.add_argument("--dry-run", action="store_true")
    p_plugin.set_defaults(func=build_plugin)

    p_factor = sub.add_parser("factor", help="新建一个 factor 研究池条目")
    p_factor.add_argument("name")
    p_factor.add_argument("--user")
    p_factor.add_argument("--from-doc", default="")
    p_factor.add_argument("--dry-run", action="store_true")
    p_factor.set_defaults(func=build_factor)

    p_strategy = sub.add_parser("strategy", help="新建一个 strategy 研究池条目")
    p_strategy.add_argument("name")
    p_strategy.add_argument("--user")
    p_strategy.add_argument("--category", required=True)
    p_strategy.add_argument("--dry-run", action="store_true")
    p_strategy.set_defaults(func=build_strategy)

    p_core = sub.add_parser("core", help="新建一个 quant_core 子模块")
    p_core.add_argument("name")
    p_core.add_argument("--description", default="")
    p_core.add_argument("--dry-run", action="store_true")
    p_core.set_defaults(func=build_core)

    args = p.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
