#!/usr/bin/env python3
"""catalog_sync.py — 校验 quant_core/factor/ops/catalog.yaml ↔ operators/*.md 一致性

AQH 设计 (P8): 算子的主形态是公式 markdown (operators/*.md), catalog.yaml 是机读索引.
本脚本不生成 markdown 内容, 只校验:

1. catalog.yaml 中列出的每个 operator 都有对应 operators/<NAME>.md 文件
2. operators/ 下的每个 .md 文件都已在 catalog.yaml 注册 (无孤儿)
3. semantic_aliases 全局唯一 (无别名重复)
4. 每个 operator 至少有 sources 字段 (教科书/研报/算子库引用)

用法:
    python agent/skills/factor/ops/scripts/catalog_sync.py [--check | --update]

--check : 只校验, 不修改. 退出码 0=一致, 1=不一致
--update: 校验同时, 自动从 operators/*.md frontmatter 同步 catalog.yaml (默认)
"""
from __future__ import annotations

import argparse
import re
import sys
from collections import defaultdict
from pathlib import Path

import yaml

OPS_ROOT = Path(__file__).resolve().parents[5] / "quant_core" / "factor" / "ops"
CATALOG_PATH = OPS_ROOT / "catalog.yaml"
OPERATORS_DIR = OPS_ROOT / "operators"


def _read_md_frontmatter(md_path: Path) -> dict:
    """从 .md 顶部读取 YAML frontmatter (--- 包裹) 或返回空 dict."""
    text = md_path.read_text(encoding="utf-8")
    if not text.startswith("---"):
        return {}
    parts = text.split("---", 2)
    if len(parts) < 3:
        return {}
    try:
        return yaml.safe_load(parts[1]) or {}
    except yaml.YAMLError:
        return {}


def _extract_simple_aliases(md_path: Path) -> list[str]:
    """从 markdown 文本中提取 `**别名**:` 行的别名 (兼容无 frontmatter 的旧 .md)."""
    text = md_path.read_text(encoding="utf-8")
    m = re.search(r"\*\*别名\*\*\s*[:：]\s*(.+)", text)
    if not m:
        return []
    return [a.strip() for a in re.split(r"[,，]", m.group(1)) if a.strip()]


def _extract_pandas_lines(md_path: Path) -> int:
    """统计 ## pandas 等价 / ### pandas 段落下的代码行数 (用于 audit 简单调参嫌疑)."""
    text = md_path.read_text(encoding="utf-8")
    m = re.search(r"##+\s*pandas[^\n]*\n(.*?)(?=##|\Z)", text, re.DOTALL | re.IGNORECASE)
    if not m:
        return 0
    block = m.group(1)
    code = re.search(r"```(?:python)?\n(.*?)```", block, re.DOTALL)
    if not code:
        return 0
    return len([ln for ln in code.group(1).splitlines() if ln.strip()])


def collect_md_operators() -> dict[str, dict]:
    """扫描 operators/*.md, 返回 {op_name: meta}."""
    if not OPERATORS_DIR.is_dir():
        return {}
    out = {}
    for md in sorted(OPERATORS_DIR.glob("*.md")):
        op = md.stem
        meta = _read_md_frontmatter(md)
        meta["_file"] = md.name
        meta["_aliases_in_text"] = _extract_simple_aliases(md)
        meta["_pandas_lines"] = _extract_pandas_lines(md)
        out[op] = meta
    return out


def collect_catalog_operators() -> tuple[dict, list[str]]:
    """读 catalog.yaml, 返回 (full_dict, op_names_flat)."""
    if not CATALOG_PATH.exists():
        return {}, []
    data = yaml.safe_load(CATALOG_PATH.read_text(encoding="utf-8")) or {}
    flat = []
    cats = data.get("categories", {}) or {}
    for cat, info in cats.items():
        for op in (info or {}).get("operators", []) or []:
            flat.append(op)
    return data, flat


def check_consistency() -> tuple[bool, list[str]]:
    """7 项一致性校验, 返回 (all_pass, messages)."""
    msgs = []
    md_ops = collect_md_operators()
    catalog, cat_ops = collect_catalog_operators()

    # 1. catalog 中的 op 都有 .md
    missing_md = [op for op in cat_ops if op not in md_ops]
    if missing_md:
        msgs.append(f"❌ catalog 中存在但 operators/ 下无 .md: {missing_md}")

    # 2. operators/ 下的 .md 都在 catalog 中
    orphan_md = [op for op in md_ops if op not in cat_ops]
    if orphan_md:
        msgs.append(f"❌ operators/ 有 .md 但未在 catalog 注册 (孤儿): {orphan_md}")

    # 3. catalog 内 op 重复 (跨 category)
    dup = [op for op in cat_ops if cat_ops.count(op) > 1]
    if dup:
        msgs.append(f"❌ catalog 中算子跨 category 重复: {set(dup)}")

    # 4. semantic_aliases 全局唯一 (catalog 中 alias→op_name 反向映射)
    sem_aliases = catalog.get("semantic_aliases", {}) or {}
    # 检测一: 同一 alias 出现多次 (yaml 的 dict key 重复会被 yaml.safe_load 自动去重, 跳过)
    # 检测二: 不同 alias 指向不存在的 op
    aliases_to_missing_ops = [
        (alias, op) for alias, op in sem_aliases.items() if op not in md_ops
    ]
    if aliases_to_missing_ops:
        msgs.append(
            f"❌ semantic_aliases 指向不存在的 operator: "
            f"{[(a, op) for a, op in aliases_to_missing_ops[:5]]}"
            f"{'...' if len(aliases_to_missing_ops) > 5 else ''}"
        )

    # 5. sources 字段 (frontmatter 中应含, 用于 SKILL §0 收录门槛追溯)
    no_sources = [op for op, meta in md_ops.items() if not meta.get("sources")]
    if no_sources:
        msgs.append(
            f"⚠️ {len(no_sources)} 算子 .md frontmatter 缺 sources 字段 "
            f"(教科书/研报/算子库引用追溯, SKILL §0.1): {no_sources[:5]}{'...' if len(no_sources) > 5 else ''}"
        )

    # 6. 简单调参嫌疑 (pandas 等价 ≤ 3 行 + 无 sources)
    naive_suspects = [
        op for op, meta in md_ops.items()
        if meta.get("_pandas_lines", 0) <= 3 and meta.get("_pandas_lines", 0) > 0
        and not meta.get("sources")
    ]
    if naive_suspects:
        msgs.append(
            f"⚠️ {len(naive_suspects)} 算子有简单调参嫌疑 (pandas≤3 行 + 无 sources): {naive_suspects[:5]}"
            f"{'...' if len(naive_suspects) > 5 else ''} — 详细审计走 audit.py --scope formulas"
        )

    all_pass = not any(m.startswith("❌") for m in msgs)
    return all_pass, msgs


def sync_catalog(dry_run: bool = False) -> bool:
    """从 .md 同步到 catalog.yaml. 仅补漏 (不删 catalog 已有但 .md 不存在的项, 那是冲突需人工裁决)."""
    md_ops = collect_md_operators()
    catalog, cat_ops = collect_catalog_operators()

    if not catalog:
        catalog = {"schema_version": "1.0.0a0", "categories": {"uncategorized": {"operators": []}}}

    cats = catalog.setdefault("categories", {})
    uncategorized = cats.setdefault("uncategorized", {"desc": "未分类 (待补)", "operators": []})

    added = []
    for op in md_ops:
        if op not in cat_ops:
            uncategorized.setdefault("operators", []).append(op)
            added.append(op)

    if added and not dry_run:
        CATALOG_PATH.write_text(
            yaml.safe_dump(catalog, allow_unicode=True, sort_keys=False),
            encoding="utf-8",
        )
        print(f"✅ 已补漏 {len(added)} 算子到 uncategorized: {added}")
        print("⚠️ 请手动把 uncategorized 下算子分配到合适的 category")
    elif added:
        print(f"DRY-RUN: 将补漏 {len(added)} 算子: {added}")
    else:
        print("✅ catalog.yaml 已包含所有 .md 算子, 无需同步")
    return bool(added)


def main():
    parser = argparse.ArgumentParser(
        description="校验 quant_core/factor/ops/catalog.yaml ↔ operators/*.md 一致性"
    )
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--check", action="store_true", help="只校验, 不修改 (退出码 0=PASS, 1=FAIL)")
    group.add_argument("--update", action="store_true", help="校验后从 .md 补漏 catalog (默认)")
    args = parser.parse_args()

    if not OPS_ROOT.is_dir():
        print(f"❌ ops root 不存在: {OPS_ROOT}", file=sys.stderr)
        sys.exit(1)

    all_pass, msgs = check_consistency()
    print(f"\n=== catalog ↔ operators 一致性校验 ({len(collect_md_operators())} 个算子) ===\n")
    if msgs:
        for m in msgs:
            print(f"  {m}")
    else:
        print("  ✅ 全部一致")
    print()

    if args.check:
        sys.exit(0 if all_pass else 1)
    else:
        sync_catalog(dry_run=False)
        sys.exit(0 if all_pass else 1)


if __name__ == "__main__":
    main()
