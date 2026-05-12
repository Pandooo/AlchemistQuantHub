#!/usr/bin/env python3
"""scaffold.py — 从 SPEC.md 渲染 strategy.py + run.py 双骨架.

输入: strategy/research/{user}/{category}/{name}/SPEC.md
输出:
    strategy/research/{user}/{category}/{name}/exploration/strategy.py
    strategy/research/{user}/{category}/{name}/exploration/run.py

提取来源 (从 SPEC):
- header: strategy_code / strategy_name / author / version / category / horizon / asset / turnover / description
- §4 回测预期: start_date / end_date / initial_cash / benchmark (regex 提取)
- §5 数据合约: universe obid 候选 (留占位让 agent 补)
- §6 回测约束: 目标模式 (realistic / optimistic / strict) → BacktestConstraints 工厂

用法:
    .venv/bin/python3 agent/plugins/auto-strategy/skills/construct/scripts/scaffold.py \\
        strategy/research/{user}/{category}/{name}/SPEC.md \\
        [--force]   # 已存在文件时覆盖

退出码: 0=成功 / 1=路径错 / 2=SPEC 解析失败 / 3=输出已存在 (用 --force 覆盖)
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[5]


HEADER_FIELDS = [
    "strategy_code", "strategy_name", "author", "version",
    "category", "horizon", "asset", "turnover", "description",
]


def extract_header(spec_md: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for f in HEADER_FIELDS + ["来源类型", "来源报告", "文献ID", "策略族"]:
        m = re.search(rf"\*\*{re.escape(f)}\*\*\s*[:：]\s*`?([^`\n]+?)`?(?:\s|$)", spec_md)
        if not m:
            continue
        v = m.group(1).strip().rstrip("。.,，").strip()
        for sep in ["←", "  #", "(", "（"]:
            if sep in v:
                v = v.split(sep)[0].strip()
        out[f] = v
    return out


def extract_backtest_window(spec_md: str) -> dict[str, str]:
    out = {"start_date": "2020-01-01", "end_date": "2024-12-31",
           "initial_cash": "1_000_000", "benchmark": "None"}
    sec_m = re.search(r"^#{1,3}\s*(§\s*)?4\s*[\.、]?\s*回测", spec_md, re.MULTILINE)
    if not sec_m:
        return out
    rest = spec_md[sec_m.end():]
    next_m = re.search(r"^#{1,3}\s*(§\s*)?5", rest, re.MULTILINE)
    sec = rest[:next_m.start()] if next_m else rest

    m = re.search(r"起止时间[:：\s]*(\d{4}-\d{2}-\d{2})\s*[~～到\-]+\s*(\d{4}-\d{2}-\d{2})", sec)
    if m:
        out["start_date"] = m.group(1)
        out["end_date"] = m.group(2)
    m = re.search(r"初始资金[:：\s]*([\d_]+)", sec)
    if m:
        out["initial_cash"] = m.group(1)
    m = re.search(r"benchmark[:：\s]*`?(\S+?)`?(?:\s|$|\n)", sec, re.IGNORECASE)
    if m and m.group(1) != "None":
        out["benchmark"] = f'"{m.group(1)}"'
    return out


def extract_universe(spec_md: str) -> tuple[str, str]:
    """从 §5 提取 universe 表达式. 返回 (expr, todo_note); expr 必须是合法 Python 表达式."""
    sec_m = re.search(r"^#{1,3}\s*(§\s*)?5\s*[\.、]?\s*数据合约", spec_md, re.MULTILINE)
    if not sec_m:
        return "[]", "SPEC §5 缺失, 请手工补 universe"
    rest = spec_md[sec_m.end():]
    next_m = re.search(r"^#{1,3}\s*(§\s*)?6", rest, re.MULTILINE)
    sec = rest[:next_m.start()] if next_m else rest
    obids = re.findall(r"(\d{6}\.[XB][SH][HEG])", sec)
    if obids:
        unique = sorted(set(obids))
        if len(unique) <= 8:
            return "[" + ", ".join(f'"{o}"' for o in unique) + "]", ""
        first5 = ", ".join(repr(o) for o in unique[:5])
        return f"[{first5}]", f"TODO: SPEC §5 实际有 {len(unique)} 个 obid, 此处仅前 5; 完整列表手工补"
    return "[]", "TODO: SPEC §5 未声明 obid 列表, 手工补"


def extract_constraints_mode(spec_md: str) -> str:
    sec_m = re.search(r"^#{1,3}\s*(§\s*)?6\s*[\.、]?\s*回测约束", spec_md, re.MULTILINE)
    if not sec_m:
        return "BacktestConstraints.optimistic()"
    rest = spec_md[sec_m.end():]
    next_m = re.search(r"^#{1,3}\s*(§\s*)?7", rest, re.MULTILINE)
    sec = rest[:next_m.start()] if next_m else rest
    m = re.search(r"目标模式[:：\s`]*([a-z]+)", sec)
    mode = m.group(1) if m else "optimistic"
    if mode in ("realistic", "optimistic", "strict"):
        return f"BacktestConstraints.{mode}()"
    return "BacktestConstraints.optimistic()"


# ---- 模板渲染 ------------------------------------------------------

STRATEGY_TEMPLATE = '''"""
Strategy: {strategy_code}
SPEC: {spec_path} (v{version})
"""

from __future__ import annotations

from rqalpha.apis import history_bars, order_target_percent

from quant_core.strategy import StrategyBase


class Strategy(StrategyBase):
    strategy_code = "{strategy_code}"
    tags = {{
        "category": "{category}",
        "horizon": "{horizon}",
        "asset": "{asset}",
        "turnover": "{turnover}",
    }}

    def init(self, context):
        """一次性初始化: 注入 universe / 参数 / 状态. 实现 SPEC §7.1 init 部分."""
        {universe_todo_strategy}context.universe_obid = {universe}
        # 在此添加 SPEC §2 参数 (e.g. context.lookback = 60)
        context.last_rebal_month = None         # 调仓时点状态

    def handle_bar(self, context, bar_dict):
        """每根 bar 触发. 实现 SPEC §3 信号定义 + §3.X 代码方向 + §7 集成细节.

        P0: 只读 bar_dict / history_bars / context, 不 import 数据层模块.
        """
        # TODO: 实现 SPEC §3 信号定义
        # 模板示例 (动量轮动) — agent 按 SPEC §3 替换为实际逻辑
        if context.now.month == context.last_rebal_month:
            return
        context.last_rebal_month = context.now.month

        # for obid in context.universe_obid:
        #     prices = history_bars(obid, lookback + 1, "1d", "close")
        #     ...
        #     order_target_percent(obid, weight)
'''

RUN_TEMPLATE = '''"""
Run: {strategy_code}
SPEC §4 回测区间 + §6 约束 + §7 集成 → RQAlphaPlusRunner.run() 参数.
"""

from __future__ import annotations

from quant_core.strategy import (
    BacktestConstraints,
    BacktestResult,
    RQAlphaPlusRunner,
)

from .strategy import Strategy


def main(**overrides) -> BacktestResult:
    """跑一次回测; **overrides 透传给 RQAlphaPlusRunner.run() 覆盖默认值."""
    runner = RQAlphaPlusRunner()
    kwargs = dict(
        # SPEC §4 区间与资金
        start_date="{start_date}",
        end_date="{end_date}",
        initial_cash={initial_cash},
        # SPEC §4 基准
        benchmark={benchmark},
        # SPEC §5 universe (Strategy.init 会用; runner 这里也限定加载范围)
        {universe_todo_run}universe={universe},
        # SPEC §6 回测约束
        constraints={constraints_factory},
        # SPEC §7 集成细节 (默认值; 高级覆盖用 overrides)
        commission_multiplier=1.0,
        log_level="error",
    )
    kwargs.update(overrides)
    return runner.run(Strategy(), **kwargs)


if __name__ == "__main__":
    result = main()
    print(f"strategy_code  : {{Strategy.strategy_code}}")
    print(f"total_returns  : {{result.summary.get('total_returns')}}")
    print(f"sharpe (NavFr) : {{result.nav.sharpe:.3f}}")
    print(f"maxdd          : {{result.nav.max_drawdown:.4f}}")
    print(f"trades         : {{len(result.trades)}}")
    print(f"portfolio rows : {{len(result.portfolio)}}")
'''


def render_strategy(header: dict, universe_expr: str, universe_note: str, spec_path: str) -> str:
    todo_line = f"# {universe_note}\n        " if universe_note else ""
    return STRATEGY_TEMPLATE.format(
        strategy_code=header.get("strategy_code", "STRATEGY_V1"),
        category=header.get("category", "active"),
        horizon=header.get("horizon", "D"),
        asset=header.get("asset", "stock"),
        turnover=header.get("turnover", "mid"),
        version=header.get("version", "0.1.0"),
        universe=universe_expr,
        universe_todo_strategy=todo_line,
        spec_path=spec_path,
    )


def render_run(header: dict, win: dict, universe_expr: str, universe_note: str, constraints_factory: str) -> str:
    todo_line = f"# {universe_note}\n        " if universe_note else ""
    return RUN_TEMPLATE.format(
        strategy_code=header.get("strategy_code", "STRATEGY_V1"),
        start_date=win["start_date"],
        end_date=win["end_date"],
        initial_cash=win["initial_cash"],
        benchmark=win["benchmark"],
        universe=universe_expr,
        universe_todo_run=todo_line,
        constraints_factory=constraints_factory,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="从 SPEC.md 渲染 strategy.py + run.py")
    parser.add_argument("spec", help="SPEC.md 路径")
    parser.add_argument("--force", action="store_true", help="已存在文件覆盖")
    args = parser.parse_args()

    spec_path = Path(args.spec)
    if not spec_path.is_absolute():
        spec_path = ROOT / spec_path
    if not spec_path.exists():
        print(f"SPEC 不存在: {spec_path}", file=sys.stderr)
        return 1

    spec_md = spec_path.read_text(encoding="utf-8")
    header = extract_header(spec_md)
    if "strategy_code" not in header:
        print("SPEC header 缺 strategy_code, 无法 scaffold", file=sys.stderr)
        return 2
    win = extract_backtest_window(spec_md)
    universe_expr, universe_note = extract_universe(spec_md)
    constraints_factory = extract_constraints_mode(spec_md)

    exploration = spec_path.parent / "exploration"
    exploration.mkdir(parents=True, exist_ok=True)
    strategy_py = exploration / "strategy.py"
    run_py = exploration / "run.py"

    if not args.force:
        for p in (strategy_py, run_py):
            if p.exists():
                print(f"已存在 (用 --force 覆盖): {p}", file=sys.stderr)
                return 3

    rel_spec = spec_path.relative_to(ROOT) if spec_path.is_relative_to(ROOT) else spec_path
    strategy_py.write_text(
        render_strategy(header, universe_expr, universe_note, str(rel_spec)),
        encoding="utf-8",
    )
    run_py.write_text(
        render_run(header, win, universe_expr, universe_note, constraints_factory),
        encoding="utf-8",
    )

    init_py = exploration / "__init__.py"
    if not init_py.exists():
        init_py.write_text("", encoding="utf-8")

    def _rel(p: Path) -> str:
        try:
            return str(p.relative_to(ROOT))
        except ValueError:
            return str(p)

    print(f"✓ {_rel(strategy_py)}")
    print(f"✓ {_rel(run_py)}")
    print(f"strategy_code  : {header.get('strategy_code')}")
    print(f"start_date     : {win['start_date']}")
    print(f"end_date       : {win['end_date']}")
    print(f"benchmark      : {win['benchmark']}")
    print(f"constraints    : {constraints_factory}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
