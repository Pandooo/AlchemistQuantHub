"""buy_and_hold — RQAlphaPlusRunner 最小可跑示例.

跑法:
    cd ~/Projects/AlchemistQuantHub
    .venv/bin/python3 -m quant_core.strategy.examples.buy_and_hold
"""

from __future__ import annotations

from rqalpha.apis import order_percent

from quant_core.strategy import RQAlphaPlusRunner, StrategyBase


class BuyAndHold(StrategyBase):
    """开盘买入 000001.XSHE 满仓持有."""

    strategy_code = "BUY_AND_HOLD_V1"
    tags = {"category": "active", "horizon": "long", "asset": "stock", "turnover": "low"}

    def init(self, context):
        context.s1 = "000001.XSHE"
        context.fired = False

    def handle_bar(self, context, bar_dict):
        if not context.fired:
            order_percent(context.s1, 1)
            context.fired = True


def main():
    strategy = BuyAndHold()
    runner = RQAlphaPlusRunner()
    result = runner.run(
        strategy,
        start_date="2023-01-01",
        end_date="2023-06-30",
        initial_cash=1_000_000.0,
        benchmark="000300.XSHG",
        universe=["000001.XSHE", "000300.XSHG"],
        log_level="error",
    )
    print("=== Summary ===")
    for k, v in result.summary.items():
        print(f"  {k}: {v}")
    print(f"\nNavFrame: cum_return={result.nav.cum_return:.4f}  sharpe={result.nav.sharpe:.3f}  "
          f"maxdd={result.nav.max_drawdown:.4f}")
    print(f"Portfolio rows: {len(result.portfolio)}")


if __name__ == "__main__":
    main()
