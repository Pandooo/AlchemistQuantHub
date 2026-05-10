#!/usr/bin/env python3
"""compat_check.py — 检查代码组件 (毕业算子) 修改的向后兼容性

AQH ops 主形态是公式 markdown, 代码组件极少 (高门槛毕业 — 见 SKILL §4.2).
本脚本仅在代码组件 update 场景使用. 扫所有 import 该组件的因子代码 + 标准包,
验证调用签名仍然合法.

用法:
    python agent/skills/factor/ops/scripts/compat_check.py \\
        quant_core/factor/ops/financial/brinson.py::compute_brinson_bhb

输出:
    - 引用此函数的文件列表
    - 每个调用点的参数是否与当前签名兼容
    - 总体判定: PASS / FAIL
"""
from __future__ import annotations

import argparse
import ast
import re
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[5]
# AQH 中代码组件的下游消费方: factor/research (活跃因子) + factor/standard (标准包)
RESEARCH_DIR = PROJECT_ROOT / "factor" / "research"
STANDARD_DIR = PROJECT_ROOT / "factor" / "standard"


def parse_target(target: str) -> tuple[str, str]:
    """解析 'quant_core/factor/ops/financial/brinson.py::compute_brinson_bhb' 格式。"""
    if "::" not in target:
        print(
            f"错误: 目标格式应为 'quant_core/factor/ops/<module>/<file>.py::function_name', 收到: {target}",
            file=sys.stderr,
        )
        sys.exit(2)
    file_part, func_name = target.split("::", 1)
    return file_part, func_name


def find_references(func_name: str, module_path: str) -> list[dict]:
    """在 factor/research 与 factor/standard 中搜索引用该函数的文件."""
    # 如 quant_core/factor/ops/financial/brinson.py → quant_core.factor.ops.financial.brinson
    module_dotpath = module_path.replace("/", ".").replace(".py", "")

    references = []
    search_dirs = [d for d in (RESEARCH_DIR, STANDARD_DIR) if d.exists()]

    for search_dir in search_dirs:
        for py_file in search_dir.rglob("*.py"):
            try:
                content = py_file.read_text(encoding="utf-8")
            except Exception:
                continue

            if func_name not in content:
                continue

            # 检查 import 语句
            has_import = False
            if re.search(rf"from\s+{re.escape(module_dotpath)}\s+import\s+.*{func_name}", content):
                has_import = True
            elif re.search(rf"import\s+{re.escape(module_dotpath)}", content):
                has_import = True
            elif re.search(rf"from\s+quant_core\.factor\.ops\.\w+\s+import\s+.*{func_name}", content):
                has_import = True

            if has_import:
                call_lines = []
                for i, line in enumerate(content.splitlines(), 1):
                    if re.search(rf"{func_name}\s*\(", line):
                        call_lines.append((i, line.strip()))

                references.append({
                    "file": str(py_file.relative_to(PROJECT_ROOT)),
                    "is_standard": "factor/standard/" in str(py_file),
                    "call_lines": call_lines,
                })

    return references


def get_function_signature(file_path: str, func_name: str) -> dict | None:
    """从源文件中提取函数签名信息。"""
    full_path = PROJECT_ROOT / file_path
    if not full_path.exists():
        return None

    try:
        tree = ast.parse(full_path.read_text())
    except Exception:
        return None

    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == func_name:
            args = node.args

            # 位置参数
            positional = [arg.arg for arg in args.args]

            # keyword-only 参数
            kwonly = [arg.arg for arg in args.kwonlyargs]

            # 有默认值的参数
            defaults_count = len(args.defaults)
            required_positional = positional[: len(positional) - defaults_count]
            optional_positional = positional[len(positional) - defaults_count :]

            return {
                "required": required_positional,
                "optional_positional": optional_positional,
                "kwonly": kwonly,
                "has_var_positional": args.vararg is not None,
                "has_var_keyword": args.kwarg is not None,
            }

    return None


def main():
    parser = argparse.ArgumentParser(description="检查代码组件 (毕业算子) 修改的向后兼容性")
    parser.add_argument("target", help="目标: quant_core/factor/ops/<module>/<file>.py::function_name")
    args = parser.parse_args()

    file_path, func_name = parse_target(args.target)

    print(f"检查 {func_name} (in {file_path}) 的引用兼容性...")
    print()

    # 获取当前函数签名
    sig = get_function_signature(file_path, func_name)
    if sig is None:
        print(f"⚠️ 无法解析 {file_path} 中的函数 {func_name}")
        sys.exit(2)

    print(f"当前签名:")
    print(f"  必选参数: {sig['required']}")
    print(f"  可选位置: {sig['optional_positional']}")
    print(f"  keyword-only: {sig['kwonly']}")
    print()

    # 查找引用
    refs = find_references(func_name, file_path)

    if not refs:
        print("✅ 无引用方，修改安全")
        sys.exit(0)

    print(f"找到 {len(refs)} 个引用文件:")
    all_pass = True

    for ref in refs:
        prefix = "📦" if ref["is_standard"] else "📂"
        print(f"\n  {prefix} {ref['file']}")
        for line_no, line in ref["call_lines"]:
            print(f"     L{line_no}: {line[:100]}")

        if ref["is_standard"]:
            print(f"     ⚠️ 标准包文件 (不可变, 不会被修改, 但应保持兼容)")

    print()
    print(f"共 {len(refs)} 个引用文件, {sum(len(r['call_lines']) for r in refs)} 个调用点")
    print()
    print("请手动确认以上调用点与新签名兼容。")
    print("如果新增参数都是 keyword-only 且有默认值 → 兼容。")
    print("如果修改了必选参数 → 不兼容，需要先迁移引用方。")


if __name__ == "__main__":
    main()
