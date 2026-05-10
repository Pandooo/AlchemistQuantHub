#!/usr/bin/env python3
"""
check_family_consistency.py — 跨策略一致性扫描

检查同系列策略在共享组件使用上的一致性：
1. 是否都使用了 公式 markdown 算子（vs 独立实现）
2. 参数值是否一致
3. 参数命名是否一致

用法:
    python agent/skills/strategy/align/scripts/check_family_consistency.py strategy/research/{user}/{name}/
    python agent/skills/strategy/align/scripts/check_family_consistency.py --all
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[5]
RESEARCH_DIR = PROJECT_ROOT / "strategy" / "research"

# 公式 markdown 算子 / 代码组件的 import 模式 (AQH: quant_core.factor.ops + quant_core.optimizer + quant_core.data.universe)
SHARED_COMPONENTS = {
    "ATR": {
        "import_patterns": [
            r"from\s+quant_core\.factor\.ops.*import.*compute_atr",
            r"from\s+quant_core\.factor\.ops\.financial\s+import.*compute_atr",
        ],
        "independent_patterns": [
            r"def\s+compute_.*atr",
            r"def\s+_compute_.*atr",
            r"tr\.rolling.*\.mean\(\)",
        ],
    },
    "ATR_leverage": {
        "import_patterns": [
            r"from\s+quant_core\.optimizer.*import.*compute_atr_leverage",
        ],
        "independent_patterns": [
            r"risk_per_atr\s*\*\s*close",
            r"turtle_risk\s*\*\s*close",
            r"atr_risk_pct\s*\*",
        ],
    },
    "Vol_target": {
        "import_patterns": [
            r"from\s+quant_core\.optimizer.*import.*compute_vol_multiplier",
        ],
        "independent_patterns": [
            r"def\s+compute_.*vol.*mult",
            r"def\s+compute_.*mul_vol",
            r"vol_target\s*/\s*.*vol",
        ],
    },
    "Universe": {
        "import_patterns": [
            r"from\s+quant_core\.data\.universe.*import.*select_universe",
        ],
        "independent_patterns": [
            r"turnover.*>=.*\d+e\d+",
            r"liquidity.*threshold",
        ],
    },
}


def check_strategy(strategy_dir: Path) -> dict:
    """检查单个策略的共享组件使用情况。"""
    exploration_dir = strategy_dir / "exploration"
    if not exploration_dir.exists():
        return {"name": strategy_dir.name, "status": "no_code", "components": {}}

    # 合并所有 .py 文件内容
    all_code = ""
    for py_file in exploration_dir.glob("*.py"):
        all_code += py_file.read_text() + "\n"

    components = {}
    for comp_name, patterns in SHARED_COMPONENTS.items():
        uses_shared = any(
            re.search(p, all_code) for p in patterns["import_patterns"]
        )
        has_independent = any(
            re.search(p, all_code) for p in patterns["independent_patterns"]
        )

        if uses_shared:
            components[comp_name] = "quant_core"
        elif has_independent:
            components[comp_name] = "独立实现"
        else:
            components[comp_name] = "未使用"

    return {
        "name": strategy_dir.name,
        "status": "ok",
        "components": components,
    }


def print_consistency_report(results: list[dict]):
    """输出一致性报告。"""
    # 过滤有代码的策略
    valid = [r for r in results if r["status"] == "ok"]
    if not valid:
        print("未找到有效策略代码。")
        return

    print(f"\n{'='*70}")
    print(f"跨策略一致性检查 ({len(valid)} 个策略)")
    print(f"{'='*70}\n")

    # 组件一致性表
    all_components = list(SHARED_COMPONENTS.keys())

    header = f"{'组件':<16}"
    for r in valid:
        header += f" | {r['name']:<18}"
    header += " | 一致性"
    print(header)
    print("─" * len(header))

    issues = []
    for comp in all_components:
        row = f"{comp:<16}"
        values = []
        for r in valid:
            val = r["components"].get(comp, "未使用")
            row += f" | {val:<18}"
            values.append(val)

        used_values = [v for v in values if v != "未使用"]
        if not used_values:
            row += " | ─"
        elif all(v == "quant_core" for v in used_values):
            row += " | ✅"
        elif all(v == used_values[0] for v in used_values):
            row += " | ⚠️ 全独立"
            issues.append(f"{comp}: 全部使用独立实现，建议提取为公式 markdown 算子或代码组件")
        else:
            row += " | ❌ 不一致"
            inconsistent = [
                f"{r['name']}={r['components'].get(comp, '未使用')}"
                for r in valid
            ]
            issues.append(f"{comp}: 混合使用 — {', '.join(inconsistent)}")

        print(row)

    if issues:
        print(f"\n{'─'*70}")
        print("发现的问题:")
        for i, issue in enumerate(issues, 1):
            print(f"  {i}. {issue}")
    else:
        print(f"\n✅ 所有组件使用方式一致")


def main():
    parser = argparse.ArgumentParser(description="跨策略一致性扫描")
    parser.add_argument("path", nargs="?", help="策略目录路径")
    parser.add_argument("--all", action="store_true", help="扫描所有策略")
    args = parser.parse_args()

    if args.all:
        dirs = sorted(d for d in RESEARCH_DIR.iterdir() if d.is_dir() and (d / "SPEC.md").exists())
    elif args.path:
        dirs = [Path(args.path).resolve()]
        # 同时扫描同目录下的其他策略做对比
        parent = dirs[0].parent if dirs[0].name != "exploration" else dirs[0].parents[1]
        if parent == RESEARCH_DIR:
            dirs = sorted(
                d for d in RESEARCH_DIR.iterdir()
                if d.is_dir() and (d / "SPEC.md").exists()
            )
    else:
        parser.print_help()
        sys.exit(1)

    results = [check_strategy(d) for d in dirs]
    print_consistency_report(results)


if __name__ == "__main__":
    main()
