#!/usr/bin/env python3
"""formula_diff.py — SPEC §3 公式 vs factor.py calc AST 自动对比.

在 align(spec-only) 阶段提取 SPEC §3 和 factor.py 的结构化信息, 输出不一致项.
subagent 只审 diff 项, 不需要全量人工逐行对比.

用法:
    .venv/bin/python3 agent/skills/factor/align/scripts/formula_diff.py \\
        factor/research/{user}/{name}/SPEC.md \\
        factor/research/{user}/{name}/exploration/factor.py \\
        [--json]

输出:
    逐因子对比表: factor_code / SPEC 公式摘要 / code 函数调用 / 参数匹配 / 状态
"""

from __future__ import annotations

import argparse
import ast
import json
import re
import sys
from pathlib import Path


def extract_spec_formulas(spec_md: str) -> dict[str, dict]:
    """从 SPEC §3 提取公式引用表或独立公式块.

    返回 {factor_code: {formula_type, input_fields, params, source_page}}.
    """
    formulas: dict[str, dict] = {}

    # 方式 1: 解析公式引用表 (§3.X 因子族公式引用表)
    table_pattern = re.compile(
        r"\|\s*\d+\s*\|\s*(\w+)\s*\|\s*(\w+)\s*\|\s*([^|]+)\|\s*([^|]+)\|\s*([^|]+)\|",
    )
    for m in table_pattern.finditer(spec_md):
        fc = m.group(1).strip()
        formula_type = m.group(2).strip()
        input_fields = m.group(3).strip()
        params = m.group(4).strip()
        source = m.group(5).strip()
        formulas[fc] = {
            "formula_type": formula_type,
            "input_fields": input_fields,
            "params": params,
            "source_page": source,
        }

    # 方式 2: 解析独立公式块 (```...``` 在 §3.X.X 下)
    block_pattern = re.compile(
        r"####?\s+\d+\.\d+\.\d+\s+(\w+).*?\n```\n(.*?)```",
        re.DOTALL,
    )
    for m in block_pattern.finditer(spec_md):
        class_name = m.group(1).strip()
        formula_text = m.group(2).strip()
        if class_name not in formulas:
            formulas[class_name] = {
                "formula_type": "raw_block",
                "formula_text": formula_text[:200],
            }

    return formulas


def extract_code_calc(factor_py: str) -> dict[str, dict]:
    """从 factor.py AST 提取每个 Factor 类的 calc 方法信息.

    返回 {factor_code: {class_name, dependencies, calc_calls, calc_constants}}.
    """
    tree = ast.parse(factor_py)
    results: dict[str, dict] = {}

    for node in ast.walk(tree):
        if not isinstance(node, ast.ClassDef):
            continue
        # 提取 factor_code
        fc = None
        deps = []
        for stmt in node.body:
            if (isinstance(stmt, ast.Assign)
                    and len(stmt.targets) == 1
                    and isinstance(stmt.targets[0], ast.Name)):
                name = stmt.targets[0].id
                if name == "factor_code" and isinstance(stmt.value, ast.Constant):
                    fc = stmt.value.value

        if not fc:
            continue

        # 提取 calc 方法内的函数调用和常数
        calc_calls = []
        calc_constants = []
        for item in node.body:
            if isinstance(item, ast.FunctionDef) and item.name == "calc":
                for sub in ast.walk(item):
                    if isinstance(sub, ast.Call):
                        if isinstance(sub.func, ast.Name):
                            calc_calls.append(sub.func.id)
                        elif isinstance(sub.func, ast.Attribute):
                            calc_calls.append(sub.func.attr)
                    if isinstance(sub, ast.Constant) and isinstance(sub.value, (int, float)):
                        calc_constants.append(sub.value)

        results[fc] = {
            "class_name": node.name,
            "calc_calls": list(set(calc_calls)),
            "calc_constants": sorted(set(calc_constants)),
        }

    return results


def diff_formulas(
    spec_formulas: dict[str, dict],
    code_calcs: dict[str, dict],
) -> list[dict]:
    """对比 SPEC 公式与 code calc, 输出不一致项."""
    diffs = []

    # code 有但 SPEC 无
    for fc in code_calcs:
        if fc not in spec_formulas:
            diffs.append({
                "factor_code": fc,
                "status": "CODE_ONLY",
                "message": f"factor.py 有 {fc} 但 SPEC §3 无对应公式",
            })

    # SPEC 有但 code 无
    for fc in spec_formulas:
        if fc not in code_calcs:
            diffs.append({
                "factor_code": fc,
                "status": "SPEC_ONLY",
                "message": f"SPEC §3 有 {fc} 但 factor.py 无对应类",
            })

    # 两者都有: 对比常数
    for fc in set(spec_formulas) & set(code_calcs):
        spec = spec_formulas[fc]
        code = code_calcs[fc]

        # 检查 SPEC params 中的数值是否在 code constants 中出现
        spec_params = spec.get("params", "")
        spec_nums = set(re.findall(r"[\d.]+", spec_params))
        code_nums = set(str(c) for c in code.get("calc_constants", []))

        missing_in_code = spec_nums - code_nums - {"0", "1"}
        if missing_in_code:
            diffs.append({
                "factor_code": fc,
                "status": "PARAM_MISMATCH",
                "message": f"SPEC 参数 {missing_in_code} 未在 calc 常数中出现",
                "spec_params": spec_params,
                "code_constants": code.get("calc_constants", []),
            })

    return diffs


def main():
    parser = argparse.ArgumentParser(description="SPEC §3 公式 vs factor.py calc 对比")
    parser.add_argument("spec", help="SPEC.md 路径")
    parser.add_argument("factor_py", help="factor.py 路径")
    parser.add_argument("--json", action="store_true", help="JSON 输出")
    args = parser.parse_args()

    spec_md = Path(args.spec).read_text(encoding="utf-8")
    factor_src = Path(args.factor_py).read_text(encoding="utf-8")

    spec_formulas = extract_spec_formulas(spec_md)
    code_calcs = extract_code_calc(factor_src)
    diffs = diff_formulas(spec_formulas, code_calcs)

    if args.json:
        print(json.dumps({
            "spec_formulas": len(spec_formulas),
            "code_calcs": len(code_calcs),
            "diffs": diffs,
        }, indent=2, ensure_ascii=False))
    else:
        print(f"SPEC §3 公式: {len(spec_formulas)} 个")
        print(f"factor.py calc: {len(code_calcs)} 个")
        print(f"不一致项: {len(diffs)} 个")
        for d in diffs:
            print(f"  [{d['status']}] {d['factor_code']}: {d['message']}")

    sys.exit(2 if diffs else 0)


if __name__ == "__main__":
    main()
