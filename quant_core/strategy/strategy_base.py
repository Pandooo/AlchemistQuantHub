"""StrategyBase — class-based RQAlphaPlus 策略基类.

风格 (方法签名对齐 rqalpha 约定函数):
    class MyStrategy(StrategyBase):
        strategy_code = "MY_STRAT_V1"
        tags = {"category": "rotation", "horizon": "month"}

        def init(self, context):
            context.s1 = "000001.XSHE"
            context.fired = False

        def handle_bar(self, context, bar_dict):
            if not context.fired:
                order_percent(context.s1, 1)
                context.fired = True

跑回测 (rqalpha real engine + matrix 数据):
    runner = RQAlphaPlusRunner()
    result = runner.run(MyStrategy(), start_date="2020-01-01", end_date="2024-12-31",
                       initial_cash=1_000_000, benchmark="000300.XSHG")
    print(result.summary, result.nav.sharpe)

或一行起:
    result = MyStrategy().run(start_date=..., end_date=..., initial_cash=...)

设计原则:
- **本类 0 数据耦合**: 不 import 任何数据层模块, 策略代码本身不感知 matrix / parquet
- **方法签名对齐 rqalpha**: context 是 rqalpha 注入的 StrategyContext (含 portfolio / now /
  run_info / universe / scheduler), 不是本模块定义的
- **API 全局可用**: 在 init/handle_bar 内 `from rqalpha.apis import ...` 即可使用
  order_target_percent / history_bars / get_position / scheduler 等
"""

from __future__ import annotations

from typing import Any


class StrategyBase:
    """class-based 策略基类.

    子类至少要覆盖 handle_bar; init / before_trading / after_trading / open_auction 按需.
    所有方法签名与 rqalpha 约定函数对齐.
    """

    strategy_code: str = ""
    tags: dict[str, Any] = {}

    # ---- rqalpha 约定函数 ------------------------------------------
    def init(self, context) -> None:
        """初始化, 一次性. rqalpha 跑回测前会调一次, 在这里设置 universe / 参数 / scheduler."""

    def before_trading(self, context) -> None:
        """每日开盘前 (可选)."""

    def open_auction(self, context, bar_dict) -> None:
        """集合竞价阶段 (可选, 仅 1d 默认开启时有意义)."""

    def handle_bar(self, context, bar_dict) -> None:
        """每根 K 线触发, 子类必须实现."""
        raise NotImplementedError(
            f"{self.__class__.__name__} 必须实现 handle_bar(self, context, bar_dict)"
        )

    def handle_tick(self, context, tick) -> None:
        """tick 级 (可选, 仅 tick 回测使用)."""

    def after_trading(self, context) -> None:
        """每日收盘后 (可选)."""

    # ---- 便捷入口 --------------------------------------------------
    def run(self, **kwargs):
        """一行起回测. 等价 RQAlphaPlusRunner().run(self, **kwargs)."""
        from quant_core.strategy.rqalpha_runner import RQAlphaPlusRunner

        return RQAlphaPlusRunner().run(self, **kwargs)
