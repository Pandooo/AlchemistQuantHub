"""策略主代码模板 — RQAlphaPlus 风格 (init / handle_bar / before_trading / after_trading 全套)

AQH 策略层与因子层的关键差异:
- 因子层: factor.py 用 Factor.calc(data) 逐 bar 模式 + 临时 strategy_for_factor.py adapter (factor backtest 专用)
- 策略层: strategy.py 完整 RQAlphaPlus 风格类 (init/handle_bar/before_trading/after_trading), 不走 adapter

由 /auto-strategy:construct 从 SPEC.md 生成. P0 铁律:
- 只用 quant_core.* / matrix / standard 因子 cache, 不引用项目外
- 仓位/调仓逻辑写在 handle_bar 内, 不引未来数据
- before_trading 用于日频准备 (load 因子值 / 调仓决策); after_trading 用于状态更新

模板字段 ({...}) 由 scaffold.py 从 SPEC.md 自动填.
"""
from __future__ import annotations

import os
from pathlib import Path

import numpy as np
import pandas as pd

from quant_core.strategy.strategy_base import StrategyBase
from quant_core.strategy.weight_frame import WeightFrame
from quant_core.data.adapter import MatrixAdapter, CacheWriter
from quant_core.data.universe import Universe
from quant_core.runtime import RunRecord, TaskState

# ── SPEC §4 默认 + 环境变量覆盖 (data_pipeline 增量扩展使用) ──
START_YEAR = int(os.environ.get("AQH_STRATEGY_START_YEAR", "2014"))
END_YEAR = int(os.environ.get("AQH_STRATEGY_END_YEAR", "2024"))
EVAL_START = os.environ.get("AQH_STRATEGY_EVAL_START", "2014-01-01")
EVAL_END = os.environ.get("AQH_STRATEGY_EVAL_END", "2024-12-31")


class Strategy(StrategyBase):
    """{strategy_name} — {category} 策略.

    SPEC: strategy/research/{user}/{name}/SPEC.md (v{N})
    """
    strategy_code = "{STRATEGY_CODE}"
    strategy_name = "{中文名}"
    author = "{user}"
    version = "0.1.0"
    category = "{timing | selection | multifactor | cta | hybrid}"
    market = "CN_STOCK"   # 或 CN_FUT / CN_BOND / HK / US
    frequency = "D"        # D / 60min / 30min / 5min / 1min / tick
    description = "{一句话描述, 与 SPEC §1 经济逻辑对齐}"

    # 直接 matrix 字段依赖 (经 MatrixAdapter)
    matrix_inputs = (
        # ("close", 21),  # field_code, window
        # ("volume", 21),
    )

    # 因子 cache 依赖 (引用 factor/standard 因子的 score/ic/groups)
    cache_inputs = (
        # CacheRef(user="lty", factor_name="MOMENTUM_1M", indicator="score"),
    )

    # 策略参数 (SPEC §3 参数表对齐)
    config = {
        "rebalance_freq": "monthly",   # daily / weekly / monthly / quarterly
        "top_k": 30,                    # 选股数 (selection 类)
        "weighting": "equal",           # equal / score / mv (与 quant_core.optimizer 接)
        "leverage": 1.0,
        "stamp_tax": 0.001,
        "commission": 0.0003,
    }

    # ════════════════════════════════════════════════════════════
    # RQAlphaPlus 生命周期 (init → before_trading → handle_bar → after_trading)
    # ════════════════════════════════════════════════════════════

    def init(self, context):
        """策略初始化 — 仅在回测启动时调用一次.

        - 设定 universe (从 quant_core.data.universe)
        - 加载 standard 因子 cache 到内存 (避免 handle_bar 反复 IO)
        - 设置内部状态 (last_rebal_date / position_target 等)
        """
        # universe 设置
        if self.config.get("market") == "CN_STOCK":
            universe = Universe.hs300()  # 或 csi500 / csi1000 / custom
        else:
            universe = Universe.custom(self.config.get("symbols", []))
        context.universe = universe.members_for_date(EVAL_END)

        # 加载因子 cache (复合策略 / 多因子组合)
        # context.factor_scores = {}
        # for cref in self.cache_inputs:
        #     context.factor_scores[cref.factor_name] = pd.read_parquet(cref.to_path())

        # 状态字段
        context.last_rebal_date = None
        context.target_weights = pd.Series(dtype=float)

    def before_trading(self, context):
        """每日开盘前 — 调仓决策计算.

        - 判断今天是否需要调仓 (按 rebalance_freq)
        - 计算目标权重 (factor scores → top-k → weights)
        - 写入 context.target_weights, handle_bar 据此下单
        """
        current = pd.Timestamp(context.current_date)
        if not self._should_rebalance(context, current):
            return

        # 取因子值 / 计算目标权重
        # scores = self._fetch_factor_scores(context, current)
        # weights = self._signal_to_weight(scores)
        # context.target_weights = weights

        context.last_rebal_date = current

    def handle_bar(self, context, bar_dict):
        """每个 bar — 执行下单.

        AQH 约定: handle_bar 仅做"按 target_weights 下单", 信号决策走 before_trading.
        """
        if context.target_weights.empty:
            return
        for sym, target_w in context.target_weights.items():
            if pd.notna(target_w) and target_w != 0:
                context.positions[sym] = float(target_w)

    def after_trading(self, context):
        """每日收盘后 — 状态更新 (可选).

        - 记录持仓 / 实现 PnL
        - 更新内部统计
        """
        pass

    # ════════════════════════════════════════════════════════════
    # 内部辅助函数 (按需添加)
    # ════════════════════════════════════════════════════════════

    def _should_rebalance(self, context, current: pd.Timestamp) -> bool:
        """根据 rebalance_freq 判断今日是否调仓."""
        freq = self.config["rebalance_freq"]
        if context.last_rebal_date is None:
            return True
        last = context.last_rebal_date
        if freq == "daily":
            return current > last
        if freq == "weekly":
            return current.isocalendar().week != last.isocalendar().week
        if freq == "monthly":
            return current.month != last.month or current.year != last.year
        if freq == "quarterly":
            return (current.quarter, current.year) != (last.quarter, last.year)
        return False


def main():
    """端到端跑一遍: 加载因子 cache → 跑回测 → 落 NavFrame + RunRecord.

    禁止: 在本函数里直接出图. 出图在 backtest skill (post_backtest.py) 完成.
    本函数仅负责执行 RQAlphaPlusRunner + 落 NavFrame.parquet 到 cache.
    """
    from quant_core.strategy import RQAlphaPlusRunner
    from quant_core.strategy.weight_frame import WeightFrame

    record = RunRecord(
        runner="strategy_construct",
        version="2.0",
        core_version="1.0.0a6",
        inputs_hash="...",   # SPEC + factor cache hash
        outputs_path=str(Path(__file__).parent),
        status=TaskState.RUNNING,
    )
    record.lineage["data_sources"] = [m[0] for m in Strategy.matrix_inputs]
    record.lineage["parent_factors"] = [c.factor_name for c in Strategy.cache_inputs]

    # 加载市场数据
    adapter = MatrixAdapter()
    prices = adapter.get_matrix("gild_cn_eq_index_quote_1d_close", start=EVAL_START, end=EVAL_END)
    benchmark = adapter.get_matrix("gild_cn_eq_index_quote_1d_close", start=EVAL_START, end=EVAL_END,
                                    universe=["000300.XSHG"])

    # 跑回测
    runner = RQAlphaPlusRunner()
    nav_frame = runner.run(
        strategy_cls=Strategy,
        prices=prices,
        benchmark=benchmark,
        start=EVAL_START,
        end=EVAL_END,
        emit_record=False,  # 由本函数 emit
    )

    # 落 cache
    cw = CacheWriter(
        user=Strategy.author,
        module="strategy",
        name=Path(__file__).parent.parent.name,
        run_record=record,
    )
    cw.write_indicator("nav", nav_frame.nav)
    cw.write_indicator("returns", nav_frame.returns)
    cw.write_indicator("positions", nav_frame.positions)

    record.status = TaskState.SUCCEEDED
    cw.finalize()
    record.write(".platform")


if __name__ == "__main__":
    main()
