"""golden_cross — 双均线择时示例 (验证 MatrixDataSource.history_bars).

逻辑: 20 日均线上穿 120 日均线满仓, 下穿清仓 (经典 rqalpha 入门示例).

跑法:
    .venv/bin/python3 -m quant_core.strategy.examples.golden_cross
"""

from __future__ import annotations

from rqalpha.apis import history_bars, order_target_percent

from quant_core.strategy import RQAlphaPlusRunner, StrategyBase


class GoldenCross(StrategyBase):
    strategy_code = "GOLDEN_CROSS_V1"
    tags = {"category": "timing", "horizon": "month", "asset": "stock", "turnover": "low"}

    def init(self, context):
        context.s1 = "000001.XSHE"
        context.short = 20
        context.long = 120

    def handle_bar(self, context, bar_dict):
        prices = history_bars(context.s1, context.long + 1, "1d", "close")
        if prices is None or len(prices) < context.long + 1:
            return
        short_avg_now = prices[-context.short :].mean()
        short_avg_prev = prices[-context.short - 1 : -1].mean()
        long_avg_now = prices[-context.long :].mean()
        long_avg_prev = prices[-context.long - 1 : -1].mean()

        if short_avg_now > long_avg_now and short_avg_prev <= long_avg_prev:
            order_target_percent(context.s1, 1.0)
        elif short_avg_now < long_avg_now and short_avg_prev >= long_avg_prev:
            order_target_percent(context.s1, 0.0)


def main():
    result = GoldenCross().run(
        start_date="2020-01-01",
        end_date="2023-12-31",
        initial_cash=1_000_000.0,
        benchmark="000300.XSHG",
        universe=["000001.XSHE", "000300.XSHG"],
        log_level="error",
    )
    keys = ("total_returns", "annualized_returns", "sharpe", "max_drawdown",
            "benchmark_total_returns", "turnover")
    print("=== GoldenCross Summary ===")
    for k in keys:
        v = result.summary.get(k)
        print(f"  {k}: {v}")
    print(f"\nNavFrame: cum={result.nav.cum_return:.4f}  sharpe={result.nav.sharpe:.3f}  "
          f"maxdd={result.nav.max_drawdown:.4f}  trades={len(result.trades)}")


if __name__ == "__main__":
    main()
