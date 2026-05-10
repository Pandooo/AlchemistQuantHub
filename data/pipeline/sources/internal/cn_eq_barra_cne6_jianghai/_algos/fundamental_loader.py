"""
BARRA CNE6 基本面数据加载与 PIT 对齐 (gild_wind 数据源)。

数据源:
  - 财务三表 (BS/IS/CF): gild/cn_eq_stock_fininfo_wind (wind schema 视图)
  - 分红: gild/cn_eq_stock_dividinfo (gild raw, 不在 wind 视图范围)

字段命名: 全量使用 wind schema 字段名 (小写下划线), 与归档版 (使用 gild
原生字段名) 不同, 但同源数据 → 数值一致 (>99.9%)。

依赖 qlib 共享组件:
  - qlib.io.gild_panel.load_gild_fundamental(..., source="wind")
  - qlib.factors.fundamental.align_fundamental_to_dates
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from qlib.io.gild_panel import load_gild_fundamental
from qlib.factors.fundamental import align_fundamental_to_dates


# ── 字段定义 (wind schema, 与 mapping.yaml 一致) ────────

# BS/MRQ 字段
BS_FIELDS = [
    "tot_assets",                       # 总资产
    "tot_shrhldr_eqy_incl_min_int",     # 净资产 (含少数股东)
    "tot_liab",                         # 总负债
    "tot_non_cur_liab",                 # 非流动负债 → 长期负债代理
    "monetary_cap",                     # 货币资金
    "tot_cur_liab",                     # 流动负债
]

# IS/TTM 字段
IS_TTM_FIELDS = [
    "net_profit_incl_min_int_inc",      # 净利润 (含少数股东)
    "oper_rev",                         # 营业收入
    "less_oper_cost",                   # 营业成本 (COGS)
    "oper_profit",                      # 营业利润
    "less_fin_exp",                     # 财务费用
]

# IS/MRQ 字段 (用于年报和 5 年增长/变异)
IS_ANNUAL_FIELDS = [
    "net_profit_incl_min_int_inc",
    "oper_rev",
    "less_oper_cost",
    "oper_profit",
    "less_fin_exp",
    "s_fa_eps_basic",                   # 基本每股收益
]

# CF/TTM 字段
CF_TTM_FIELDS = [
    "net_cash_flows_oper_act",          # 经营活动现金流净额
    "net_cash_flows_inv_act",           # 投资活动现金流净额
    "cash_pay_acq_const_fiolta",        # 购建固定资产等 (CAPEX)
]

# CF/Annual 折旧摊销字段 (从 MRQ 提取 month==12)
# 折旧/摊销属于 flow_semi (仅半年报/年报披露), 不参与 TTM 计算, 只能取年报
_DA_ANNUAL_FIELDS = [
    "depr_fa_coga_dpba",                # 固定资产折旧
    "amort_intang_assets",              # 无形资产摊销
]

# CF/MRQ 字段 (5 年增长用)
CF_ANNUAL_FIELDS = [
    "net_cash_flows_oper_act",
    "cash_pay_acq_const_fiolta",
]


# 货币量纲字段 (元 → 万元), EPS 不做单位转换
_MONETARY_FIELDS = {
    # BS
    "tot_assets", "tot_shrhldr_eqy_incl_min_int", "tot_liab",
    "tot_non_cur_liab", "monetary_cap", "tot_cur_liab",
    # IS
    "net_profit_incl_min_int_inc", "oper_rev", "less_oper_cost",
    "oper_profit", "less_fin_exp",
    # CF
    "net_cash_flows_oper_act", "net_cash_flows_inv_act",
    "cash_pay_acq_const_fiolta",
    "depr_fa_coga_dpba", "amort_intang_assets",
    "net_incr_cash_cash_equ",   # 📖江海 VFLO: 现金及现金等价物净增加额
}


def _align_single(raw_df: pd.DataFrame, trade_dates: pd.DatetimeIndex,
                  field: str) -> pd.DataFrame:
    """PIT 对齐单个字段到交易日。货币量纲字段自动从元转万元。"""
    if field not in raw_df.columns:
        return pd.DataFrame(np.nan, index=trade_dates, columns=[])
    panel = align_fundamental_to_dates(
        raw_df, trade_dates, value_col=field, date_col="f_ann_date")
    if field in _MONETARY_FIELDS:
        panel = panel / 10000.0
    return panel


def _load_annual_from_mrq(statement: str, fields: list[str],
                          start_year: int, end_year: int) -> pd.DataFrame:
    """从 MRQ 数据中提取年报记录 (enddate month=12)。"""
    raw = load_gild_fundamental(statement, "MRQ", fields,
                                start_year=start_year, end_year=end_year,
                                source="wind")
    raw["end_month"] = raw["end_date"].dt.month
    annual = raw[raw["end_month"] == 12].drop(columns=["end_month"]).copy()
    return annual


def load_fundamental_panels(
    trade_dates: pd.DatetimeIndex,
    start_year: int = 2005,
    end_year: int = 2026,
) -> dict[str, pd.DataFrame]:
    """加载并 PIT 对齐所有基本面描述变量所需的面板 (gild_wind 数据源)。

    输出 key 命名: `{statement}_{period}_{wind_field}`,
    例如 `bs_mrq_tot_assets`, `is_ttm_net_profit_incl_min_int_inc`。

    Returns:
        dict[str, pd.DataFrame], key 为面板名称, value 为 (date × stock)
    """
    panels = {}

    # ── BS/MRQ ──────────────────────────────────────
    print("    BS/MRQ (gild_wind)...", end=" ", flush=True)
    bs_raw = load_gild_fundamental("bs", "MRQ", BS_FIELDS,
                                   start_year=start_year, end_year=end_year,
                                   source="wind")
    for field in BS_FIELDS:
        key = f"bs_mrq_{field}"
        panels[key] = _align_single(bs_raw, trade_dates, field)
    print(f"{len(bs_raw)} records")

    # ── BS/Annual (LFY, 从 MRQ 提取年报) ─────────────
    # 📖原文附录p40: MLEV/BLEV/DTOA 等要求"上一财年(LFY)"
    print("    BS/Annual (LFY, gild_wind, from MRQ)...", end=" ", flush=True)
    bs_annual_raw = _load_annual_from_mrq("bs", BS_FIELDS,
                                          start_year=start_year, end_year=end_year)
    for field in BS_FIELDS:
        key = f"bs_annual_{field}"
        panels[key] = _align_single(bs_annual_raw, trade_dates, field)
    print(f"{len(bs_annual_raw)} records")

    # ── IS/TTM ──────────────────────────────────────
    print("    IS/TTM (gild_wind)...", end=" ", flush=True)
    is_ttm_raw = load_gild_fundamental("is", "TTM", IS_TTM_FIELDS,
                                       start_year=start_year, end_year=end_year,
                                       source="wind")
    for field in IS_TTM_FIELDS:
        key = f"is_ttm_{field}"
        panels[key] = _align_single(is_ttm_raw, trade_dates, field)
    print(f"{len(is_ttm_raw)} records")

    # ── IS/Annual (从 MRQ 提取年报) ──────────────────
    print("    IS/Annual (gild_wind, from MRQ)...", end=" ", flush=True)
    is_annual_raw = _load_annual_from_mrq("is", IS_ANNUAL_FIELDS,
                                          start_year=start_year, end_year=end_year)
    for field in IS_ANNUAL_FIELDS:
        key = f"is_annual_{field}"
        panels[key] = _align_single(is_annual_raw, trade_dates, field)
    print(f"{len(is_annual_raw)} records")

    # ── CF/TTM ──────────────────────────────────────
    print("    CF/TTM (gild_wind)...", end=" ", flush=True)
    cf_ttm_raw = load_gild_fundamental("cf", "TTM", CF_TTM_FIELDS,
                                       start_year=start_year, end_year=end_year,
                                       source="wind")
    for field in CF_TTM_FIELDS:
        key = f"cf_ttm_{field}"
        panels[key] = _align_single(cf_ttm_raw, trade_dates, field)
    print(f"{len(cf_ttm_raw)} records")

    # ── CF/Annual (从 MRQ 提取) ─────────────────────
    print("    CF/Annual (gild_wind, from MRQ)...", end=" ", flush=True)
    cf_annual_raw = _load_annual_from_mrq("cf",
                                          CF_ANNUAL_FIELDS + _DA_ANNUAL_FIELDS,
                                          start_year=start_year, end_year=end_year)
    for field in CF_ANNUAL_FIELDS + _DA_ANNUAL_FIELDS:
        key = f"cf_annual_{field}"
        panels[key] = _align_single(cf_annual_raw, trade_dates, field)
    print(f"{len(cf_annual_raw)} records")

    return panels


def build_yearly_panels(
    statement: str,
    period: str,
    field: str,
    trade_dates: pd.DatetimeIndex,
    n_years: int = 5,
    start_year: int = 2005,
    end_year: int = 2026,
) -> list[pd.DataFrame]:
    """构建过去 N 个财年的年度面板列表 (从远到近)。

    用于 calc_variability 和 calc_growth_slope。
    对每个交易日 t, 取 f_ann_date <= t 的最近 n_years 个年报。
    """
    if period == "MRQ":
        raw = _load_annual_from_mrq(statement, [field], start_year, end_year)
    else:
        raw = load_gild_fundamental(statement, period, [field],
                                    start_year=start_year, end_year=end_year,
                                    source="wind")

    if field not in raw.columns:
        return [pd.DataFrame(np.nan, index=trade_dates, columns=[])
                for _ in range(n_years)]

    raw = raw.sort_values(["ts_code", "f_ann_date", "end_date"]).drop_duplicates(
        subset=["ts_code", "f_ann_date"], keep="last")
    raw = raw.sort_values(["ts_code", "f_ann_date"])
    raw["rank"] = raw.groupby("ts_code").cumcount()

    panels = [None] * n_years
    for k in range(n_years):
        shift_n = n_years - 1 - k
        if shift_n == 0:
            panel = align_fundamental_to_dates(
                raw, trade_dates, value_col=field, date_col="f_ann_date")
        else:
            shifted_parts = []
            for code, grp in raw.groupby("ts_code"):
                if len(grp) > shift_n:
                    shifted_parts.append(grp.iloc[:-shift_n])
            if shifted_parts:
                shifted = pd.concat(shifted_parts, ignore_index=True)
                panel = align_fundamental_to_dates(
                    shifted, trade_dates, value_col=field, date_col="f_ann_date")
            else:
                panel = pd.DataFrame(np.nan, index=trade_dates, columns=[])

        if field in _MONETARY_FIELDS:
            panel = panel / 10000.0
        panels[k] = panel

    return panels


def load_dividend_panels(
    trade_dates: pd.DatetimeIndex,
    start_year: int = 2005,
    end_year: int = 2026,
) -> pd.DataFrame:
    """加载并 PIT 对齐每股股息 (DPS_LFY)。

    分红数据走 gild raw (cn_eq_stock_dividinfo), 不在 gild_wind 视图范围。
    """
    from .algo_config import CACHE

    p = CACHE / "gild" / "cn_eq_stock_dividinfo" / "all.parquet"
    div_df = pd.read_parquet(p)

    # 过滤已实施 (eventprocedure=3131)
    div_df = div_df[div_df["eventprocedure"] == 3131].copy()

    div_df["end_date"] = pd.to_datetime(div_df["enddate"])
    # PIT 日期: 优先用预案公告日, 回退到股东大会决议日
    div_df["f_ann_date"] = pd.to_datetime(div_df["advancedate"])
    fallback = pd.to_datetime(div_df["smdecipubldate"])
    div_df["f_ann_date"] = div_df["f_ann_date"].fillna(fallback)

    # 仅保留年报 (end_date month = 12)
    div_df = div_df[div_df["end_date"].dt.month == 12].copy()

    # 每股现金分红: cashdivirmb 为"每10股派X元"
    div_df["dps"] = div_df["cashdivirmb"] / 10.0
    div_df["ts_code"] = div_df["secucode"] + "." + div_df["exchange"]

    # 每个 (ts_code, end_date) 汇总
    annual_div = (div_df.groupby(["ts_code", "end_date"])
                  .agg(dps=("dps", "sum"),
                       f_ann_date=("f_ann_date", "max"))
                  .reset_index())

    return align_fundamental_to_dates(
        annual_div, trade_dates, value_col="dps", date_col="f_ann_date")
