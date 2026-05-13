#!/usr/bin/env python3
"""scaffold_strategy.py — 从 SPEC 配套策略声明渲染 rounds/r{N}/strategy.py 骨架

★ 触发条件 (construct §4.3): SPEC §0 来源章节 / §3 信号定义中明确描述了"基于因子的交易策略"
  (e.g. 多空组合 / Top-K 等权 / 行业内对冲 / 月末调仓规则). 单纯因子值评估**不**调用本脚本.

骨架走 quant_core.strategy.StrategyBase, 实现 init + handle_bar. 多策略 → 单文件多 class.
tags 必须含 is_temporary: True (本文件仅本轮 backtest Phase B 使用, 不入 strategy/standard/).

用法:
    # 单策略
    .venv/bin/python3 agent/skills/factor/construct/scripts/scaffold_strategy.py \\
        factor/research/{user}/{name} --round r1 \\
        --strategies "TopK_Equal:30:M"
    # ↑ 格式: <ClassNameSuffix>:<param1>:<param2>  (param 含义由 agent 据 SPEC 决定)

    # 多策略 (逗号分隔)
    ... --strategies "TopK_Equal:30:M,Q5_Q1:5:M"

退出码: 0=PASS / 1=因子目录不存在 / 2=r{N} 不存在 / 3=strategy.py 已存在 (拒绝覆盖)
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(ROOT))


HEADER = '''"""
Strategy: 因子 {factor_name} 的配套策略复现 (源自 SPEC §0 原报告)
仅本轮回测使用, 不入 strategy/standard/.

★ 触发: rounds/{round}/strategy.py — backtest Phase B 才执行
★ 多策略: 本文件含 {n_strategies} 个 StrategyBase 子类
"""
from __future__ import annotations

import pandas as pd

from quant_core.strategy import StrategyBase

'''


CLASS_TEMPLATE = '''
class {class_name}(StrategyBase):
    """{description}

    来源: SPEC §0 原报告 — 复现口径, 与原文锚点对比.
    """
    strategy_code = "FACTOR_BT_{factor_code_lower}_{suffix_lower}"
    tags = {{
        "category": "factor_replication",
        "based_on_factor": "{factor_code}",
        "is_temporary": True,           # ★ 不入 strategy/standard/
    }}

    def __init__(self{init_params}):
{init_assignments}
        self._factor_cache = None       # 由 pre_backtest 注入 (Phase B 初始化)

    def init(self, context):
        # TODO[agent]: 按 SPEC §0 原报告口径设置
        # - context.universe = ...
        # - 调仓日历 (rebalance="{rebalance}")
        # - 从 rounds/{round}/factors/{{FACTOR_CODE}}/score.parquet 读因子值
        raise NotImplementedError("agent 按 SPEC §0 原报告口径补全 init()")

    def handle_bar(self, context, bar_dict):
        # TODO[agent]: 每个交易日按调仓规则生成目标权重
        # 例: 月末取因子 Top-{top_k} → 等权 → context.positions[sym] = weight
        raise NotImplementedError("agent 按 SPEC §0 原报告口径补全 handle_bar()")
'''


def parse_strategies(spec_str: str) -> list[dict]:
    """解析 --strategies 参数为 list of dict.

    格式: "TopK_Equal:30:M,Q5_Q1:5:M"
    → [{suffix: "TopK_Equal", param1: "30", param2: "M"}, ...]
    """
    out = []
    for raw in spec_str.split(","):
        raw = raw.strip()
        if not raw:
            continue
        parts = raw.split(":")
        suffix = parts[0].strip()
        param1 = parts[1].strip() if len(parts) > 1 else ""
        param2 = parts[2].strip() if len(parts) > 2 else "M"
        out.append({"suffix": suffix, "param1": param1, "param2": param2})
    return out


def render_class(strategy: dict, factor_code: str, round_name: str) -> str:
    """单 class 渲染."""
    suffix = strategy["suffix"]
    p1, p2 = strategy["param1"], strategy["param2"]

    # 简单的 param 推断: 数字 → top_k; 字母 → rebalance
    init_params = ""
    init_assigns = []
    top_k = "30"
    rebalance = p2 if re.match(r"^[A-Z]$", p2) else "M"
    if p1 and p1.isdigit():
        top_k = p1
        init_params += f", top_k: int = {p1}"
        init_assigns.append("        self.top_k = top_k")
    init_params += f", rebalance: str = '{rebalance}'"
    init_assigns.append("        self.rebalance = rebalance")

    return CLASS_TEMPLATE.format(
        class_name=f"{suffix.replace('_', '')}Strategy",
        description=f"策略 {suffix} (param1={p1}, rebalance={rebalance})",
        factor_code=factor_code,
        factor_code_lower=factor_code.lower(),
        suffix_lower=suffix.lower(),
        init_params=init_params,
        init_assignments="\n".join(init_assigns) if init_assigns else "        pass",
        top_k=top_k,
        rebalance=rebalance,
        round=round_name,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="渲染 rounds/r{N}/strategy.py 骨架")
    parser.add_argument("factor_dir", help="因子目录路径 (含 SPEC.md)")
    parser.add_argument("--round", required=True, help="轮次名 (e.g. r1)")
    parser.add_argument(
        "--strategies", required=True,
        help='策略清单, 逗号分隔. 格式 "<Suffix>:<param1>:<param2>". e.g. "TopK_Equal:30:M,Q5_Q1:5:M"',
    )
    parser.add_argument("--factor-code", default=None,
                        help="主因子 code (默认从 SPEC §2.1 header 提取)")
    parser.add_argument("--force", action="store_true", help="覆盖已存在的 strategy.py")
    args = parser.parse_args()

    factor_dir = Path(args.factor_dir)
    if not factor_dir.is_absolute():
        factor_dir = ROOT / factor_dir
    if not factor_dir.exists():
        print(f"❌ 因子目录不存在: {factor_dir}", file=sys.stderr)
        sys.exit(1)

    round_dir = factor_dir / "rounds" / args.round
    if not round_dir.exists():
        print(f"❌ 轮次目录不存在 (应由 construct §4.2 创建): {round_dir}", file=sys.stderr)
        sys.exit(2)

    out_path = round_dir / "strategy.py"
    if out_path.exists() and not args.force:
        print(f"❌ strategy.py 已存在 (用 --force 覆盖): {out_path}", file=sys.stderr)
        sys.exit(3)

    # 提取 factor_code (SPEC §2.1 header)
    factor_code = args.factor_code
    factor_name = factor_dir.name
    if not factor_code:
        spec_path = factor_dir / "SPEC.md"
        if spec_path.exists():
            txt = spec_path.read_text(encoding="utf-8")
            m = re.search(r"factor_code\*\*\s*:\s*`?([A-Z_][A-Z0-9_]+)`?", txt)
            if m:
                factor_code = m.group(1)
                m2 = re.search(r"factor_name\*\*\s*:\s*`?([^`\n]+)`?", txt)
                if m2:
                    factor_name = m2.group(1).strip().strip("`")
    factor_code = factor_code or factor_dir.name.upper()

    strategies = parse_strategies(args.strategies)
    if not strategies:
        print(f"❌ --strategies 解析为空: {args.strategies}", file=sys.stderr)
        sys.exit(2)

    body = HEADER.format(
        factor_name=factor_name,
        round=args.round,
        n_strategies=len(strategies),
    )
    for strat in strategies:
        body += render_class(strat, factor_code, args.round)

    out_path.write_text(body, encoding="utf-8")
    print(f"✅ 已写入 {out_path}")
    print(f"   含 {len(strategies)} 个 StrategyBase 子类: {[s['suffix'] for s in strategies]}")
    print(f"   ★ agent 需在 backtest Phase B 之前手工补全各 class 的 init() / handle_bar()")


if __name__ == "__main__":
    main()
