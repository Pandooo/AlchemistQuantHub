"""wind 股份回购 (ASHARESTOCKREPO) matrix (contract_candidate 考证迁移, class-base)。

考证源 (逻辑真搬进 build(), 不 import 原脚本):
- ``data/pipeline/sources/ricequant/build_event_stream_matrices.py``
  ``build_cancel_amount_wind()`` → Wind 口径注销回购金额日度宽表
  (raw 在 wind: ``.data/raw/wind/cn_eq_stock_repo``; 原脚本因历史原因挂在
  ricequant pipeline 文件内, 与米筐/聚源口径同场对比)。

parity 结论 (2026-07-02, 同当前 raw / 上游日历 matrix):
- buyback_1d_cancel_amount: 旧脚本 == 新类 == 现存 parquet
  (symbol 归一由逐行 ``.map(normalize_symbol)`` 改为 ``normalize_symbol_series``
  unique 矢量化, 输出逐字节一致)。
"""

from __future__ import annotations

import pandas as pd

from quant_core.data.adapter.symbol_normalize import normalize_symbol_series
from quant_core.matrix import BaseMatrix, MatrixDependency

_CAL_MATRIX = "ricequant_cn_all_market_trading_calendar_1d_is_open"


class BuybackCancelAmountMatrix(BaseMatrix):
    matrix_name = "wind_cn_eq_stock_buyback_1d_cancel_amount"
    matrix_class = "source_normalized"
    source = "wind"
    author = "panyue"
    matrix_source = (
        "wind.cn_eq_stock_repo (ASHARESTOCKREPO) - 注销回购金额日度宽表 "
        "(结构化判定×完成公告时点)"
    )
    transform_desc = (
        "source_normalized 稀疏宽表: objective_code=289001000 (市值管理注销, 预案声明 "
        "PIT 干净) + status 完成态 {324004000,324004001} 每 event 首行 ann_dt 锚定 + "
        "total_share_ratio>=0.5 (百分比单位); 金额取 event 完成态 max(amt); "
        "密集化到交易日历 (非交易日事件金额归并至下一交易日)。"
        "码义经聚源列联反推 (2026-06-12)。⚠ 落地库数据止于 2025-01, 因子对比限共同区间。"
    )
    derivation = (
        "filter(status in (324004000,324004001) & objective=289001000 & "
        "total_share_ratio>=0.5 & amt>0) → groupby(event_id).agg(first(ann_dt), max(amt)) "
        "→ groupby(event_date,symbol).sum → unstack → 非交易日 bfill 归并至下一交易日 "
        "→ reindex(交易日历)"
    )
    scope = "A 股全市场"
    adjusted = "不复权 (事件金额)"
    frequency = "1d (稀疏)"
    known_limitations = (
        "★落地库同步水位 2025-01 — 此后事件缺失, W12 窗口因子 2026-01 后枯竭",
        "total_share_ratio 百分比单位 (0.5%=0.5), 区别于米筐/聚源小数单位",
        "objective=289001000 纯市值管理口径; 289005000 (维护股东权益型, 部分注销) 未含 — 偏保守",
    )
    same_type_diff_source = (
        {
            "path": "matrix/gild_cn_eq_stock_buyback_1d_cancel_amount",
            "diff_desc": "聚源权威口径 (注销公告书锚定, 时点晚 1-3 月但数据到 2026-06)",
        },
    )
    dependencies = (
        MatrixDependency(
            ref=".data/raw/wind/cn_eq_stock_repo",
            ref_type="raw",
            fields=(
                "wind_code",
                "event_id",
                "ann_dt",
                "status",
                "stock_repo_objective_code",
                "amt",
                "total_share_ratio",
            ),
        ),
        MatrixDependency(ref=_CAL_MATRIX, ref_type="matrix", fields=("cn",)),
    )

    def build(self, ctx):
        dep = self.dependencies[0]
        raw = ctx.load_raw(dep, loader={"select_columns": list(dep.fields)}).copy()
        raw["d"] = pd.to_datetime(raw["ann_dt"], format="%Y%m%d", errors="coerce")
        done = raw[
            raw["status"].isin([324004000, 324004001])
            & (raw["stock_repo_objective_code"] == 289001000)
            & (raw["total_share_ratio"] >= 0.5)
            & raw["amt"].notna()
            & (raw["amt"] > 0)
            & raw["d"].notna()
        ].copy()
        # 每 event 完成态首行: 最早完成公告日 + 该 event 完成态最大金额 (累计口径)
        grp = done.sort_values("d").groupby("event_id")
        sel = grp.agg(
            event_date=("d", "first"),
            amt=("amt", "max"),
            wind_code=("wind_code", "first"),
        ).reset_index()
        sel["symbol"] = normalize_symbol_series(sel["wind_code"], "stock")
        sel["buy_back_value"] = sel["amt"].astype(float)

        wide = (
            sel.groupby(["event_date", "symbol"])["buy_back_value"]
            .sum()
            .unstack("symbol")
            .sort_index()
        )

        cal_df = ctx.load_matrix(_CAL_MATRIX, keep_ann=True)
        cal_dates = pd.DatetimeIndex(cal_df.index.get_level_values("biz_date"))
        cal = pd.DatetimeIndex(cal_dates[cal_df["cn"].to_numpy() == 1].unique()).sort_values()
        cal = cal[(cal >= wide.index.min()) & (cal <= max(wide.index.max(), cal[-1]))]
        off_cal = wide.index.difference(cal)
        if len(off_cal):
            # 非交易日公告的事件金额归并至下一交易日 (bfill 到日历)
            next_td = pd.Series(cal, index=cal).reindex(wide.index.union(cal)).bfill().reindex(off_cal)
            mapped = wide.index.to_series()
            mapped.loc[off_cal] = next_td
            wide = wide.groupby(mapped.values).sum(min_count=1)
            wide.index = pd.DatetimeIndex(wide.index)
        wide = wide.reindex(cal)
        wide.index.name = "biz_date"
        return wide
