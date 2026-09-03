"""
Strategy: TPM_300_TPWT (主) + TPM_300_GRP5 (子) — 时点动量因子轮动 (SPEC v0.2.0)

预计算-消费两段 (P1, SPEC §7): 信号/时点动量/共识全部在 exploration/precompute.py
离线完成 (PIT, F1/F3 纪律), 落 rounds/r1/results/panel/schedule_{tpwt,grp5}.parquet。
本文件两个 StrategyBase 子类仅做查表执行: enter 日先清退非目标再逐只设 1/30 目标权重,
exit 日全清持现金 (D9 空仓持现金)。共享逻辑放模块级函数 (registry 不支持中间基类)。
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
from rqalpha.apis import order_target_percent

from quant_core.strategy import StrategyBase

_PANEL_DIR = Path(__file__).resolve().parents[1] / "rounds" / "r1" / "results" / "panel"


def _load_schedule(filename: str) -> tuple[dict, set]:
    """预计算 schedule (research 中间产物, 非 matrix 池) → (entries, exits).

    §10 边界: 同日既有 exit (上期到期) 又有 enter (新信号) → 新信号优先, exit 作废。
    """
    sched = pd.read_parquet(_PANEL_DIR / filename)
    entries: dict[pd.Timestamp, list[tuple[str, float]]] = {}
    exits: set[pd.Timestamp] = set()
    for _, r in sched.iterrows():
        d = pd.Timestamp(r["date"])
        if r["action"] == "enter":
            entries.setdefault(d, []).append((r["obid"], float(r["weight"])))
        elif r["action"] == "exit":
            exits.add(d)
    return entries, exits - set(entries)


def _execute(strategy: StrategyBase, context, entries: dict, exits: set) -> None:
    """查表执行 (SPEC §4.5): exit 日全清; enter 日先清退非目标, 再逐只设目标权重."""
    now = pd.Timestamp(context.now.date())
    if now in exits:
        for obid in list(context.portfolio.positions.keys()):
            order_target_percent(obid, 0.0)
        return
    targets = entries.get(now)
    if not targets:
        return
    tradable = set(strategy.filter_tradable([obid for obid, _ in targets]))
    goal = {obid: w for obid, w in targets if obid in tradable}
    for obid in list(context.portfolio.positions.keys()):
        if obid not in goal:
            order_target_percent(obid, 0.0)
    for obid, w in goal.items():
        order_target_percent(obid, w)


class Strategy(StrategyBase):
    strategy_code = "TPM_300_TPWT"
    strategy_name = "时点动量加权因子轮动"
    author = "panyue"
    version = "0.2.0"
    category = "rotation"
    market = "CN_STOCK"
    frequency = "D"
    description = "时点信号日复合动量加权共识选hs300 top30, T+1 close建仓持有20交易日"
    origin = "research_replication"
    tags = {"horizon": "M", "asset": "stock", "turnover": "mid"}
    benchmark_code = "000300.SH"
    benchmark_field = "ricequant_cn_eq_index_quote_1d_close"
    benchmark_name = "沪深300"

    def prepare(self, context: dict) -> None:
        self._entries, self._exits = _load_schedule("schedule_tpwt.parquet")

    def init(self, context):
        pass

    def handle_bar(self, context, bar_dict):
        _execute(self, context, self._entries, self._exits)


class StrategyGrp5(StrategyBase):
    strategy_code = "TPM_300_GRP5"
    strategy_name = "时点动量Group5分组轮动"
    author = "panyue"
    version = "0.2.0"
    category = "rotation"
    market = "CN_STOCK"
    frequency = "D"
    description = "时点信号日复合动量Group5最强组等权共识选hs300 top30, 持有20交易日"
    origin = "research_replication"
    tags = {"horizon": "M", "asset": "stock", "turnover": "mid"}
    benchmark_code = "000300.SH"
    benchmark_field = "ricequant_cn_eq_index_quote_1d_close"
    benchmark_name = "沪深300"

    def prepare(self, context: dict) -> None:
        self._entries, self._exits = _load_schedule("schedule_grp5.parquet")

    def init(self, context):
        pass

    def handle_bar(self, context, bar_dict):
        _execute(self, context, self._entries, self._exits)
