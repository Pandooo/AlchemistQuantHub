"""constraints_demo — 同一策略 + 三档约束的对照回测.

展示:
- optimistic (默认): 全关, 当前 M2 行为
- realistic: derived 模式 + volume_limit 5% + slippage 2bps
- strict: 用户传入 matrix 字段 (示例没新数据时跟 optimistic 等价)

跑法:
    .venv/bin/python3 -m quant_core.strategy.examples.constraints_demo
"""

from __future__ import annotations

from rqalpha.apis import order_target_percent

from quant_core.data.rqalpha_bridge import (
    BacktestConstraints,
    PriceLimitConfig,
    SuspensionConfig,
)
from quant_core.strategy import RQAlphaPlusRunner, StrategyBase


class WeeklyRebalance(StrategyBase):
    """每周一调仓: 持仓平安银行 + 招商银行各 50%."""

    strategy_code = "WEEKLY_REBAL_DEMO"
    tags = {"category": "rotation", "horizon": "week", "asset": "stock", "turnover": "high"}

    def init(self, context):
        context.targets = {"000001.XSHE": 0.5, "600036.XSHG": 0.5}
        context.last_rebal_week = None

    def handle_bar(self, context, bar_dict):
        # 每周一调仓 (用 context.now 自己判断, 不依赖 scheduler)
        wk = (context.now.isocalendar().year, context.now.isocalendar().week)
        if wk == context.last_rebal_week:
            return
        context.last_rebal_week = wk
        for obid, w in context.targets.items():
            order_target_percent(obid, w)


def _run(label: str, constraints, runner: RQAlphaPlusRunner) -> dict:
    strat = WeeklyRebalance()
    res = runner.run(
        strat,
        start_date="2023-01-01", end_date="2023-12-31",
        initial_cash=10_000_000,
        benchmark="000300.XSHG",
        universe=["000001.XSHE", "600036.XSHG", "000300.XSHG"],
        constraints=constraints,
        log_level="error",
    )
    return {
        "label": label,
        "total_return": res.summary.get("total_returns"),
        "sharpe": res.nav.sharpe,
        "maxdd": res.nav.max_drawdown,
        "turnover": res.summary.get("turnover"),
        "trades": len(res.trades),
    }


def main():
    runner = RQAlphaPlusRunner()
    rows = []

    # 1. 乐观 (默认): 全关, 跟 M2 当前一致
    rows.append(_run("optimistic (default)", None, runner))

    # 2. 实战: derived 涨跌停 + zero-volume 停牌 + volume 5% + slippage 2bps
    rows.append(_run("realistic", BacktestConstraints.realistic(), runner))

    # 3. 部分自定义: 只开 derived 涨跌停, 用银行股 (主板, ±10%) 限价
    rows.append(_run(
        "price_limit only (derived)",
        BacktestConstraints(price_limit=PriceLimitConfig(mode="derived")),
        runner,
    ))

    # 4. volume_limit 单独打开: 测试大资金扫量限制 (此例 1kw 不会触发)
    rows.append(_run(
        "volume_limit only (5%)",
        BacktestConstraints(volume_limit_pct=0.05),
        runner,
    ))

    print(f"\n{'config':32s}  {'total_ret':>10s}  {'sharpe':>7s}  {'maxdd':>8s}  {'turnover':>9s}  trades")
    print("-" * 90)
    for r in rows:
        tr = f"{r['total_return']:.4f}" if r["total_return"] is not None else "n/a"
        tov = f"{r['turnover']:.2f}" if r["turnover"] is not None else "n/a"
        print(f"{r['label']:32s}  {tr:>10s}  {r['sharpe']:>7.3f}  {r['maxdd']:>8.4f}  {tov:>9s}  {r['trades']}")


if __name__ == "__main__":
    main()
