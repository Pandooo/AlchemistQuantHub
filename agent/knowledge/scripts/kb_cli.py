#!/usr/bin/env python3
"""agent/knowledge 确定性管理 CLI (lint / index / stats / export-pointers)。

定位:
- P1 原则: 确定性检查、索引生成、敏感信息扫描、指针同步全部由脚本执行。
- 物理根目录: agent/knowledge/ (仅本机多 Agent 共享, 数据目录 gitignore)。
"""

from __future__ import annotations

import argparse
import re
import sys
from collections import defaultdict
from datetime import date
from pathlib import Path

KB_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = KB_ROOT.parents[1]
CONTENT_DIRS = ("global", "aqh", "agents", "other_projects")
INDEX_PATH = KB_ROOT / "INDEX.md"

REQUIRED_FIELDS = ("name", "description", "type", "scope", "status")
VALID_TYPES = {"rule", "reference", "project", "agent", "preference"}
VALID_STATUS = {"active", "superseded", "archived"}

SECRET_PATTERNS = [
    re.compile(r"(?i)(password|passwd|secret|api[_-]?key|access[_-]?key|token)\s*[:=]\s*['\"]?[A-Za-z0-9_\-./+]{12,}"),
    re.compile(r"sk-[A-Za-z0-9]{20,}"),
    re.compile(r"ghp_[A-Za-z0-9]{20,}"),
    re.compile(r"-----BEGIN (RSA |EC |OPENSSH )?PRIVATE KEY-----"),
]


def parse_frontmatter(text: str) -> tuple[dict[str, str], str]:
    """轻量解析 YAML frontmatter（支持扁平字段与单层列表，无外部依赖）。"""
    if not text.startswith("---\n"):
        return {}, text
    end = text.find("\n---", 4)
    if end == -1:
        return {}, text
    raw = text[4:end]
    body = text[end + 4 :].lstrip("\n")
    meta: dict[str, str] = {}
    for line in raw.splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if ":" in line and not line.startswith((" ", "\t", "-")):
            k, v = line.split(":", 1)
            meta[k.strip()] = v.strip().strip('"').strip("'")
    return meta, body


def iter_kb_files(include_inbox: bool = False) -> list[Path]:
    files: list[Path] = []
    roots = list(CONTENT_DIRS) + (["inbox"] if include_inbox else [])
    for sub in roots:
        base = KB_ROOT / sub
        if not base.is_dir():
            continue
        for p in sorted(base.rglob("*.md")):
            if p.name in {"README.md", "INDEX.md"}:
                continue
            files.append(p)
    return files


def cmd_lint(_args: argparse.Namespace) -> int:
    errors: list[str] = []
    warnings: list[str] = []
    seen_names: dict[str, Path] = {}

    files = iter_kb_files(include_inbox=True)
    for p in files:
        rel = p.relative_to(KB_ROOT)
        text = p.read_text(encoding="utf-8", errors="replace")
        meta, body = parse_frontmatter(text)
        if not meta:
            errors.append(f"[NO_FRONTMATTER] {rel}")
            continue
        for field in REQUIRED_FIELDS:
            if not meta.get(field):
                errors.append(f"[MISSING:{field}] {rel}")
        t = meta.get("type", "")
        if t and t not in VALID_TYPES:
            errors.append(f"[INVALID_TYPE:{t}] {rel}")
        st = meta.get("status", "")
        if st and st not in VALID_STATUS:
            errors.append(f"[INVALID_STATUS:{st}] {rel}")
        name = meta.get("name", "")
        if name:
            if name in seen_names:
                errors.append(f"[DUPLICATE_NAME:{name}] {rel} vs {seen_names[name].relative_to(KB_ROOT)}")
            else:
                seen_names[name] = p
        for pat in SECRET_PATTERNS:
            if pat.search(text):
                errors.append(f"[POTENTIAL_SECRET] {rel} matched {pat.pattern[:32]}...")
        if len(body.strip()) < 20:
            warnings.append(f"[SHORT_BODY] {rel}")

    print(f"KB lint: 扫描 {len(files)} 条, errors={len(errors)}, warnings={len(warnings)}")
    for w in warnings[:20]:
        print(f"  WARN  {w}")
    for e in errors[:50]:
        print(f"  ERROR {e}")
    return 1 if errors else 0


def cmd_index(_args: argparse.Namespace) -> int:
    sections: dict[str, list[tuple[str, str, str, str]]] = defaultdict(list)
    total_active = 0
    for p in iter_kb_files(include_inbox=False):
        rel = p.relative_to(KB_ROOT).as_posix()
        meta, _ = parse_frontmatter(p.read_text(encoding="utf-8", errors="replace"))
        if meta.get("status", "active") != "active":
            continue
        total_active += 1
        priority = meta.get("priority", "normal")
        name = meta.get("name") or p.stem
        desc = meta.get("description", "").replace("\n", " ").strip()
        if len(desc) > 95:
            desc = desc[:92] + "..."

        top = rel.split("/", 1)[0]
        if top == "global":
            sec = "1. 全局个人偏好与通用规范 (`global/`)"
        elif top == "aqh":
            sub = rel.split("/", 2)[1] if "/" in rel else ""
            if sub == "rules":
                sec = "2. AQH 核心规则与踩坑铁律 (`aqh/rules/`)"
            elif sub == "reference":
                sec = "3. AQH 运维入口与数据源参考 (`aqh/reference/`)"
            else:
                sec = "4. AQH 活跃架构与专项基线 (`aqh/projects/`)"
        elif top == "agents":
            sec = "5. 专职 Subagent 领域经验 (`agents/`)"
        else:
            sec = "6. 其他项目精炼知识 (`other_projects/`)"
        sections[sec].append((priority, name, rel, desc))

    lines = [
        "# 个人共享知识库总索引 (Shared Knowledge Base)",
        "",
        f"> 路径: `{KB_ROOT}` · 更新: {date.today().isoformat()} · 活跃条目: **{total_active}**",
        "> 用法: 先扫本索引，或 `grep -rni \"关键词\" agent/knowledge/{global,aqh,agents,other_projects}/`；新经验写入 `inbox/<agent>/`。",
        "",
    ]

    for sec in sorted(sections.keys()):
        items = sorted(sections[sec], key=lambda x: (0 if x[0] == "high" else 1, x[1]))
        lines.append(f"## {sec}")
        lines.append("")
        for prio, name, rel, desc in items:
            mark = "★ " if prio == "high" else ""
            lines.append(f"- [{name}]({rel}) — {mark}{desc}")
        lines.append("")

    INDEX_PATH.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")
    print(f"已生成 {INDEX_PATH} ({total_active} 条活跃知识, {len(lines)} 行)")
    return 0


def cmd_stats(_args: argparse.Namespace) -> int:
    by_dir: dict[str, int] = defaultdict(int)
    by_type: dict[str, int] = defaultdict(int)
    for p in iter_kb_files(include_inbox=True):
        rel = p.relative_to(KB_ROOT).as_posix()
        parts = rel.split("/")
        bucket = "/".join(parts[:2]) if len(parts) > 2 else parts[0]
        by_dir[bucket] += 1
        meta, _ = parse_frontmatter(p.read_text(encoding="utf-8", errors="replace"))
        by_type[meta.get("type", "unknown")] += 1
    print("按目录分布:")
    for k, v in sorted(by_dir.items()):
        print(f"  {k:32s} {v}")
    print("按类型分布:")
    for k, v in sorted(by_type.items()):
        print(f"  {k:16s} {v}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="AQH 共享知识库管理 CLI")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("lint", help="校验 frontmatter、重名、敏感信息")
    sub.add_parser("index", help="重建 agent/knowledge/INDEX.md")
    sub.add_parser("stats", help="统计知识库条目分布")
    args = parser.parse_args()
    if args.cmd == "lint":
        return cmd_lint(args)
    if args.cmd == "index":
        return cmd_index(args)
    if args.cmd == "stats":
        return cmd_stats(args)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
