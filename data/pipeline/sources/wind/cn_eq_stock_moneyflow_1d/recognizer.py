"""Wind cn_eq_stock_moneyflow_1d — Recognizer.

职责: 读取 wind_import.py 导入后的原始年度 parquet,
      验证 schema 与 AShareMoneyFlow DDL 对齐,
      返回基本统计信息供 CLI 展示和 structurer 前置校验。

期望原始列 (Wind 导出后经 _post_process 小写化, s_info_windcode → wind_code):
    wind_code, trade_dt,
    buy_value_exlarge_order, sell_value_exlarge_order,
    buy_value_large_order,  sell_value_large_order,
    buy_value_med_order,    sell_value_med_order,
    buy_value_small_order,  sell_value_small_order,
    buy_volume_exlarge_order, sell_volume_exlarge_order,
    buy_volume_large_order,   sell_volume_large_order,
    buy_volume_med_order,     sell_volume_med_order,
    buy_volume_small_order,   sell_volume_small_order,
    trades_count,
    buy_trades_exlarge_order, sell_trades_exlarge_order,
    buy_trades_large_order,   sell_trades_large_order,
    buy_trades_med_order,     sell_trades_med_order,
    buy_trades_small_order,   sell_trades_small_order,
    volume_diff_small_trader, volume_diff_small_trader_act,
    volume_diff_med_trader,   volume_diff_med_trader_act,
    volume_diff_large_trader, volume_diff_large_trader_act,
    volume_diff_institute,    volume_diff_institute_act,
    value_diff_small_trader,  value_diff_small_trader_act,
    value_diff_med_trader,    value_diff_med_trader_act,
    value_diff_large_trader,  value_diff_large_trader_act,
    value_diff_institute,     value_diff_institute_act,
    s_mfd_inflowvolume, net_inflow_rate_volume,
    s_mfd_inflow_openvolume, open_net_inflow_rate_volume,
    s_mfd_inflow_closevolume, close_net_inflow_rate_volume,
    s_mfd_inflow, net_inflow_rate_value,
    s_mfd_inflow_open, open_net_inflow_rate_value,
    s_mfd_inflow_close, close_net_inflow_rate_value,
    tot_volume_bid, tot_volume_ask,
    moneyflow_pct_volume, open_moneyflow_pct_volume, close_moneyflow_pct_volume,
    moneyflow_pct_value, open_moneyflow_pct_value, close_moneyflow_pct_value,
    s_mfd_inflowvolume_large_order, net_inflow_rate_volume_l, s_mfd_inflow_large_order,
    net_inflow_rate_value_l, moneyflow_pct_volume_l, moneyflow_pct_value_l,
    s_mfd_inflow_openvolume_l, open_net_inflow_rate_volume_l, s_mfd_inflow_open_large_order,
    open_net_inflow_rate_value_l, open_moneyflow_pct_volume_l, open_moneyflow_pct_value_l,
    s_mfd_inflow_closevolume_l, close_net_inflow_rate_volume_l, s_mfd_inflow_close_large_order,
    close_net_inflow_rate_valu_l, close_moneyflow_pct_volume_l, close_moneyflow_pct_value_l,
    -- 主动买卖 8 档 (口径 C 核心字段) --
    buy_value_exlarge_order_act,  sell_value_exlarge_order_act,
    buy_value_large_order_act,    sell_value_large_order_act,
    buy_value_med_order_act,      sell_value_med_order_act,
    buy_value_small_order_act,    sell_value_small_order_act,
    buy_volume_exlarge_order_act, sell_volume_exlarge_order_act,
    buy_volume_large_order_act,   sell_volume_large_order_act,
    buy_volume_med_order_act,     sell_volume_med_order_act,
    buy_volume_small_order_act,   sell_volume_small_order_act

注意:
- OBJECT_ID / OPDATE / OPMODE / SEC_ID 已在 wind_export.py 的 _post_process 中剔除
- trade_dt 由 wind_export.py _convert_dates 自动转为 datetime (YYYYMMDD → datetime64)
- *_ACT 字段有值率约 95% (Wind 字典标注), 早期年份可能全空
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

# 核心必需列 (主键 + 基础 8 档 + 主动 8 档)
CORE_COLS = {
    "wind_code",
    "trade_dt",
    # 基础买卖金额 (万元)
    "buy_value_exlarge_order",
    "sell_value_exlarge_order",
    "buy_value_large_order",
    "sell_value_large_order",
    "buy_value_med_order",
    "sell_value_med_order",
    "buy_value_small_order",
    "sell_value_small_order",
    # 主动买卖金额 (万元) — 口径 C 核心
    "buy_value_exlarge_order_act",
    "sell_value_exlarge_order_act",
    "buy_value_large_order_act",
    "sell_value_large_order_act",
    "buy_value_med_order_act",
    "sell_value_med_order_act",
    "buy_value_small_order_act",
    "sell_value_small_order_act",
    # 主动买卖成交量 (万股)
    "buy_volume_exlarge_order_act",
    "sell_volume_exlarge_order_act",
    "buy_volume_large_order_act",
    "sell_volume_large_order_act",
}


def recognize(path: Path) -> dict:
    """读取 parquet, 校验 schema, 返回统计摘要。

    Returns:
        dict with keys:
            row_count, col_count, schema, trade_dt_min, trade_dt_max,
            wind_code_count, missing_core_cols, extra_cols,
            act_null_pct (主动字段空值率)
    """
    df = pd.read_parquet(path)

    actual_cols = set(df.columns.tolist())
    missing_core = CORE_COLS - actual_cols
    extra_cols = actual_cols - CORE_COLS

    # trade_dt 范围
    trade_dt_min = trade_dt_max = None
    if "trade_dt" in df.columns:
        valid = df["trade_dt"].dropna()
        if not valid.empty:
            trade_dt_min = str(valid.min())
            trade_dt_max = str(valid.max())

    # 股票覆盖数
    wind_code_count = 0
    if "wind_code" in df.columns:
        wind_code_count = df["wind_code"].nunique()

    # 主动字段空值率 (口径 C 关键检查)
    act_cols = [c for c in df.columns if c.endswith("_act")]
    act_null_pct: dict[str, float] = {}
    for col in sorted(act_cols):
        if col in df.columns:
            act_null_pct[col] = round(df[col].isnull().mean() * 100, 2)

    result = {
        "row_count": len(df),
        "col_count": len(df.columns),
        "schema": {col: str(df[col].dtype) for col in df.columns},
        "trade_dt_min": trade_dt_min,
        "trade_dt_max": trade_dt_max,
        "wind_code_count": wind_code_count,
        "missing_core_cols": sorted(missing_core),
        "extra_cols": sorted(extra_cols),
        "act_null_pct": act_null_pct,
    }

    if missing_core:
        import warnings
        warnings.warn(
            f"[recognizer] 缺少核心列: {sorted(missing_core)}. "
            "可能是导出脚本未包含全字段或 _post_process 列名映射差异。",
            UserWarning,
            stacklevel=2,
        )

    return result
