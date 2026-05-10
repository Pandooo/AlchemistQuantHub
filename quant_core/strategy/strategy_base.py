"""StrategyBase — RQAlphaPlus 风格 init + handle_bar 基类。

风格:
    class MyStrategy(StrategyBase):
        strategy_code = "MY_STRAT_V1"
        tags = {"category": "rotation", "horizon": "month"}
        def init(self, context): ...
        def handle_bar(self, context, bar_dict): ...

提供默认 to_weight_frame: 用 init/handle_bar 跑 vectorized loop, 累积 WeightFrame。
"""

from __future__ import annotations

from typing import Any

import pandas as pd

from quant_core.strategy.weight_frame import WeightFrame


class StrategyContext:
    """轻量 context: 持仓 / 当前日期 / universe / 策略状态。"""

    def __init__(self) -> None:
        self.positions: dict[str, float] = {}
        self.universe: list[str] = []
        self.current_date: pd.Timestamp | None = None
        self.user_data: dict[str, Any] = {}


class StrategyBase:
    strategy_code: str = ""
    tags: dict[str, Any] = {}

    def init(self, context: StrategyContext) -> None:
        """初始化 (一次性); 子类可覆盖。"""

    def handle_bar(self, context: StrategyContext, bar_dict: dict[str, Any]) -> None:
        """逐 bar 决策; 子类必须覆盖。"""
        raise NotImplementedError(
            f"{self.__class__.__name__} 必须实现 handle_bar(self, context, bar_dict)"
        )

    def before_trading(self, context: StrategyContext) -> None:
        """每日开盘前 (可选)。"""

    def after_trading(self, context: StrategyContext) -> None:
        """每日收盘后 (可选)。"""

    def to_weight_frame(
        self,
        prices: pd.DataFrame,
        *,
        start: str | None = None,
        end: str | None = None,
        universe: list[str] | None = None,
    ) -> WeightFrame:
        """跑 init + handle_bar 链路, 累积 WeightFrame。"""
        df = prices.copy()
        if start:
            df = df.loc[df.index >= start]
        if end:
            df = df.loc[df.index <= end]
        if universe:
            df = df.reindex(columns=universe)
        ctx = StrategyContext()
        ctx.universe = list(df.columns)
        self.init(ctx)
        weights_history: list[dict[str, float]] = []
        for date, row in df.iterrows():
            ctx.current_date = pd.Timestamp(date)
            self.before_trading(ctx)
            bar_dict = {sym: {"close": row[sym]} for sym in df.columns if pd.notna(row[sym])}
            self.handle_bar(ctx, bar_dict)
            self.after_trading(ctx)
            weights_history.append(dict(ctx.positions))
        weights_df = (
            pd.DataFrame(weights_history, index=df.index).reindex(columns=df.columns).fillna(0.0)
        )
        return WeightFrame(weights=weights_df, allow_short=False)
