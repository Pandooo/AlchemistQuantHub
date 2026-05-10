#!/usr/bin/env python3
"""scan_candidates.py — 扫描因子代码, 识别可提取为 ops 算子的候选函数

AQH 设计 (P8): 主形态是公式 markdown, 代码组件高门槛毕业 (≥5 因子重复 + 数值一致性).
本脚本仅识别**重复出现**的函数 — 候选不代表必须毕业, 还要过 SKILL §0 收录门槛.

用法:
    python agent/skills/factor/ops/scripts/scan_candidates.py factor/research/{user}/{name}/exploration/
    python agent/skills/factor/ops/scripts/scan_candidates.py --all   # 扫所有研究因子

输出: 候选函数列表 + 边界检查结果 + 与已有 ops 算子的相似度
"""
from __future__ import annotations

import argparse
import ast
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[5]
OPS_ROOT = PROJECT_ROOT / "quant_core" / "factor" / "ops"
OPERATORS_DIR = OPS_ROOT / "operators"
RESEARCH_DIR = PROJECT_ROOT / "factor" / "research"

# 边界规则检查
MAX_PARAMS = 7


def _count_params(node: ast.FunctionDef) -> int:
    """计算函数的参数总数（不含 self）。"""
    args = node.args
    count = len(args.args) + len(args.kwonlyargs)
    if args.args and args.args[0].arg == "self":
        count -= 1
    return count


def _has_state_dependency(node: ast.FunctionDef, source: str) -> bool:
    """粗略检查函数是否依赖外部状态（class 属性、全局变量）。"""
    func_source = ast.get_source_segment(source, node) or ""
    # 检查 self. 引用（class 方法）
    if "self." in func_source:
        return True
    # 检查全局变量赋值（粗略）
    for child in ast.walk(node):
        if isinstance(child, ast.Global):
            return True
    return False


def _extract_candidate_functions(py_file: Path) -> list[dict]:
    """从文件中提取候选函数。"""
    source = py_file.read_text()
    try:
        tree = ast.parse(source)
    except Exception:
        return []

    candidates = []
    for node in ast.iter_child_nodes(tree):
        if not isinstance(node, ast.FunctionDef):
            continue
        if node.name.startswith("_"):
            continue

        doc = ast.get_docstring(node) or ""
        first_line = doc.split("\n")[0].strip() if doc else "(no docstring)"
        n_params = _count_params(node)
        has_state = _has_state_dependency(node, source)

        # 边界检查
        checks = {
            "params_ok": n_params <= MAX_PARAMS,
            "stateless": not has_state,
            "n_params": n_params,
        }

        candidates.append({
            "name": node.name,
            "file": str(py_file.relative_to(PROJECT_ROOT)),
            "line": node.lineno,
            "n_params": n_params,
            "summary": first_line,
            "checks": checks,
            "qualified": checks["params_ok"] and checks["stateless"],
        })

    return candidates


def _find_similar_in_ops(func_name: str) -> list[str]:
    """在 quant_core/factor/ops/ 中搜索名称相似的算子 (公式 markdown + 偶有代码组件)."""
    similar = []
    target_words = set(func_name.lower().split("_"))
    target_words -= {"compute", "get", "make", "build"}

    # 1. 扫公式 markdown (主形态): operators/<NAME>.md
    if OPERATORS_DIR.is_dir():
        for md in OPERATORS_DIR.glob("*.md"):
            op_name = md.stem
            op_words = set(op_name.lower().split("_"))
            if target_words & op_words:
                similar.append(f"operators/{md.name} (公式 markdown)")

    # 2. 扫代码组件 (例外): ops 下子目录的 .py
    for py_file in OPS_ROOT.rglob("*.py"):
        if py_file.name == "__init__.py":
            continue
        try:
            tree = ast.parse(py_file.read_text(encoding="utf-8"))
        except Exception:
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and not node.name.startswith("_"):
                op_words = set(node.name.lower().split("_"))
                if target_words & op_words:
                    rel_path = py_file.relative_to(OPS_ROOT)
                    similar.append(f"quant_core/factor/ops/{rel_path}::{node.name} (代码组件)")
    return similar


def scan_directory(dir_path: Path) -> list[dict]:
    """扫描目录下所有 .py 文件。"""
    all_candidates = []
    for py_file in sorted(dir_path.glob("*.py")):
        candidates = _extract_candidate_functions(py_file)
        all_candidates.extend(candidates)
    return all_candidates


def main():
    parser = argparse.ArgumentParser(description="扫描策略代码中的候选组件")
    parser.add_argument("path", nargs="?", help="策略 exploration 目录路径")
    parser.add_argument("--all", action="store_true", help="扫描所有策略")
    args = parser.parse_args()

    if args.all:
        # AQH: factor/research/{user}/{name}/exploration/
        dirs = sorted(RESEARCH_DIR.glob("*/*/exploration"))
    elif args.path:
        dirs = [Path(args.path).resolve()]
    else:
        parser.print_help()
        sys.exit(1)

    total_candidates = 0
    total_qualified = 0

    for dir_path in dirs:
        if not dir_path.exists():
            continue

        # 因子目录是 dir_path.parent, user 是 parent.parent.name
        factor_name = dir_path.parent.name
        candidates = scan_directory(dir_path)

        if not candidates:
            continue

        print(f"\n{'='*60}")
        print(f"因子: {factor_name}")
        print(f"{'='*60}")

        for c in candidates:
            status = "✅" if c["qualified"] else "❌"
            print(f"\n  {status} {c['name']} ({c['file']}:{c['line']})")
            print(f"     摘要: {c['summary']}")
            print(f"     参数数: {c['n_params']} {'(≤7 ✓)' if c['checks']['params_ok'] else '(>7 ✗)'}")
            print(f"     无状态: {'✓' if c['checks']['stateless'] else '✗'}")

            similar = _find_similar_in_ops(c["name"])
            if similar:
                print(f"     ops 相似: {', '.join(similar)}")
            else:
                print(f"     ops 相似: (无)")

            total_candidates += 1
            if c["qualified"]:
                total_qualified += 1

    print(f"\n{'='*60}")
    print(f"总计: {total_candidates} 个候选函数, {total_qualified} 个通过边界检查")
    print()
    print("⚠️ 候选 ≠ 必须毕业. 必须过 SKILL §0.1 收录门槛 (教科书/研报/共识三选一)")
    print("   + §0.2 反模式排除 (简单 pandas 调参 / 单因子专属 / 单位耦合 等)")
    print("   + §4.2 毕业条件 (≥5 因子重复 + 数值一致性 + 公式复杂 + 6mo 稳定)")


if __name__ == "__main__":
    main()
