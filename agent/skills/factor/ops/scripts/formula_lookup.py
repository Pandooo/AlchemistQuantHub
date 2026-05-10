#!/usr/bin/env python3
"""算子公式查询工具.

从 quant_core/factor/ops/operators/*.md 加载所有算子公式条目, 支持按名称/别名/category 搜索.
用于 SPEC 编写时统一术语 / construct 时确认计算口径.

AQH 设计 (P8): 每个 .md 文件就是一个算子 (文件名即 op_name 大写). 同时读
catalog.yaml 的 categories + semantic_aliases 用于过滤和反查.

用法:
    python agent/skills/factor/ops/scripts/formula_lookup.py "MA"
    python agent/skills/factor/ops/scripts/formula_lookup.py "x.rolling(n).mean()"
    python agent/skills/factor/ops/scripts/formula_lookup.py --list
    python agent/skills/factor/ops/scripts/formula_lookup.py --list --category time_series
    python agent/skills/factor/ops/scripts/formula_lookup.py --category   # 按 category 汇总
"""

import argparse
import re
import sys
from pathlib import Path

import yaml

OPS_ROOT = Path(__file__).resolve().parents[5] / "quant_core" / "factor" / "ops"
OPERATORS_DIR = OPS_ROOT / "operators"
CATALOG_PATH = OPS_ROOT / "catalog.yaml"


def load_catalog() -> dict:
    if not CATALOG_PATH.exists():
        return {}
    return yaml.safe_load(CATALOG_PATH.read_text(encoding="utf-8")) or {}


def parse_md(md_path: Path) -> dict:
    """解析 operators/<NAME>.md 为结构化条目."""
    text = md_path.read_text(encoding="utf-8")
    op_name = md_path.stem

    # frontmatter (可选)
    frontmatter = {}
    body = text
    if text.startswith("---"):
        parts = text.split("---", 2)
        if len(parts) >= 3:
            try:
                frontmatter = yaml.safe_load(parts[1]) or {}
            except yaml.YAMLError:
                pass
            body = parts[2]

    # 别名 (可在正文中)
    aliases = []
    m = re.search(r"\*\*别名\*\*\s*[:：]\s*(.+)", body)
    if m:
        aliases = [a.strip() for a in re.split(r"[,，]", m.group(1)) if a.strip()]
    aliases.extend(frontmatter.get("aliases", []) or [])

    canonical = frontmatter.get("canonical", op_name)

    return {
        "name": op_name,
        "canonical": canonical,
        "aliases": list(dict.fromkeys(aliases)),  # 去重保序
        "category": frontmatter.get("category", ""),
        "sources": frontmatter.get("sources", []) or [],
        "file": md_path.name,
        "content": text,
    }


def load_all() -> list[dict]:
    """加载 operators/*.md, 同时把 category 从 catalog.yaml 反向注入."""
    if not OPERATORS_DIR.is_dir():
        return []
    catalog = load_catalog()
    op_to_cat = {}
    for cat, info in (catalog.get("categories") or {}).items():
        for op in (info or {}).get("operators", []) or []:
            op_to_cat[op] = cat

    sem_alias_map = {}  # op_name → list of pandas aliases
    for alias, op in (catalog.get("semantic_aliases") or {}).items():
        sem_alias_map.setdefault(op, []).append(alias)

    entries = []
    for md in sorted(OPERATORS_DIR.glob("*.md")):
        entry = parse_md(md)
        # category 优先 frontmatter, fallback 到 catalog
        if not entry["category"]:
            entry["category"] = op_to_cat.get(entry["name"], "")
        # 把 catalog 的 semantic_aliases 也并入算子 aliases
        entry["pandas_aliases"] = sem_alias_map.get(entry["name"], [])
        entries.append(entry)
    return entries


def search(query: str, entries: list[dict]) -> list[dict]:
    """按 name / canonical / alias / pandas 表达式 查找."""
    q = query.lower().strip()
    exact, substring = [], []
    for e in entries:
        searchable = [e["name"].lower(), e["canonical"].lower()]
        searchable += [a.lower() for a in e["aliases"]]
        searchable += [a.lower() for a in e.get("pandas_aliases", [])]
        if q in searchable:
            exact.append(e)
        elif any(q in s for s in searchable):
            substring.append(e)
    return exact + substring


def print_entry(entry: dict) -> None:
    print(f"━━━ [{entry['category'] or 'uncategorized'}] {entry['name']} ━━━")
    if entry.get("pandas_aliases"):
        print(f"pandas 别名: {', '.join(entry['pandas_aliases'])}")
    if entry.get("sources"):
        print(f"sources: {', '.join(entry['sources'])}")
    print(entry["content"])
    print()


def print_list(entries: list[dict], cat_filter: str | None = None) -> None:
    for e in entries:
        if cat_filter and cat_filter.lower() not in e["category"].lower():
            continue
        aliases_str = ", ".join(e.get("pandas_aliases", [])[:3])
        if len(e.get("pandas_aliases", [])) > 3:
            aliases_str += ", ..."
        print(f"  [{e['category']:25s}] {e['name']:20s} {aliases_str}")


def print_category_summary(entries: list[dict]) -> None:
    by_cat: dict[str, list[dict]] = {}
    for e in entries:
        by_cat.setdefault(e["category"] or "uncategorized", []).append(e)
    for cat, group in sorted(by_cat.items()):
        print(f"\n## {cat} ({len(group)} 算子)")
        for e in group:
            print(f"  - {e['name']:20s} {', '.join(e.get('pandas_aliases', [])[:2])}")


def main():
    parser = argparse.ArgumentParser(
        description="算子公式查询 — 从 quant_core/factor/ops/operators/ 搜索金融指标定义",
    )
    parser.add_argument("query", nargs="?", help="搜索关键词 (名称/别名/pandas 表达式)")
    parser.add_argument("--list", action="store_true", help="列出所有算子")
    parser.add_argument("--category", nargs="?", const="__SUMMARY__",
                        help="按 category 汇总; 或 --list --category time_series 过滤")
    args = parser.parse_args()

    entries = load_all()
    if not entries:
        print(f"未找到任何算子. 请检查 {OPERATORS_DIR}", file=sys.stderr)
        sys.exit(1)

    if args.category == "__SUMMARY__":
        print_category_summary(entries)
        return

    if args.list:
        cat = args.category if args.category and args.category != "__SUMMARY__" else None
        print_list(entries, cat)
        return

    if not args.query:
        parser.print_help()
        sys.exit(1)

    results = search(args.query, entries)
    if not results:
        print(f"未找到匹配 \"{args.query}\" 的算子.")
        names = [e["name"] for e in entries[:30]]
        print(f"前 30 个算子: {', '.join(names)}")
        sys.exit(1)

    for r in results:
        print_entry(r)


if __name__ == "__main__":
    main()
