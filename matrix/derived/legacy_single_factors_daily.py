"""legacy_single_factors_daily factor-derived ROE/ROA/ROIC 6 matrix (owner: legacy_single_factors_daily)。

考证源 (逻辑真搬, 不 import 原脚本):
``factor/panyue/legacy_single_factors_daily/exploration/build_temp_matrices.py``
(2026-07-02 源脚本回归磁盘后按原配方迁入; TTM-from-YTD + rolling_4q 财务口径
逐字节复现, 不臆造)。

产出 (matrix_class=factor, MultiIndex(ann_date, biz_date) 稀疏面板 float64):
- ricequant_cn_eq_stock_profit_1d_roe_ttm   = TTM(扣非归母净利) / rolling_4q_mean(归母权益>0)
- ricequant_cn_eq_stock_profit_1d_roe_q     = Q(归母净利 − 非经常损益) / 归母权益(>0)
- ricequant_cn_eq_stock_profit_1d_roa_q     = Q(归母净利 − 非经常损益) / 总资产(≠0)
- ricequant_cn_eq_stock_profit_1d_roa_ttm   = TTM(归母净利 − 非经常损益) / rolling_4q_mean(总资产)(≠0)
- ricequant_cn_eq_stock_profit_1d_roic_q    = Q(营业利润 − 所得税 + 财务费用) / (总资产 − 总负债 + DEBT)(≠0)
- ricequant_cn_eq_stock_profit_1d_roic_ttm  = TTM 同式 / rolling_4q_mean 同式

原脚本口径要点原样保留:
- 上游 RQ PIT 财务累计 matrix 先 ``_pit_resolve_by_biz`` 取 last-revision
  (同 biz_date 取最新 ann_date 修订) 得 biz_date × stock 截面;
- TTM(Q) = YTD(Q) + Annual(prev_year) − YTD(same_Q_prev_year), Q4 直取年报;
- 单季 Q1 = YTD(Q1), Qn = YTD(Qn) − YTD(Qn−1);
- 扣非组合口径: NP_parent − NONREC (NONREC 缺失按 0);
- DEBT = 8 项带息负债逐项 fillna(0) 累加 (短借/交易性金融负债/一年内到期非流动/
  短期应付债券/长借/应付债券/长期应付款/持有待售负债);
- 多上游 ann_date 合并取 max (PIT 安全: 全部上游可见才可见);
- 末段列名 normalize_symbol 归一 (对已 Wind 化的上游幂等; 复刻原脚本尾步,
  列 Index name 因此为 None — 与现存产物一致)。

与原脚本的一处非数值差异 (输出逐字节一致, 2026-07-02 双 scratch parity 验证):
``_build_pit_multiindex`` 由逐 (biz, stock) 单元格循环改为 stack + 矢量 ann 映射 +
同一 pivot_table (matrix 层禁逐行循环铁律); ann map 的 dict 归并改为等价的
concat + groupby max。
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from quant_core.matrix import BaseMatrix, MatrixDependency
from quant_core.matrix.symbol_normalize import normalize_symbol

_M_NP_DEDUCT = "ricequant_cn_eq_stock_fin_is_all_net_profit_deduct_non_recurring_pnl"
_M_EQUITY_PARENT = "ricequant_cn_eq_stock_fin_bs_all_equity_parent_company"
_M_NP_PARENT = "ricequant_cn_eq_stock_fin_is_all_net_profit_parent_company"
_M_NONREC_PNL = "ricequant_cn_eq_stock_fin_is_all_non_recurring_pnl"
_M_TOTAL_ASSETS = "ricequant_cn_eq_stock_fin_bs_all_total_assets"
_M_TOTAL_LIABILITIES = "ricequant_cn_eq_stock_fin_bs_all_total_liabilities"
_M_OPPROFIT = "ricequant_cn_eq_stock_fin_is_all_profit_from_operation"
_M_INCOME_TAX = "ricequant_cn_eq_stock_fin_is_all_income_tax"
_M_FIN_EXPENSE = "ricequant_cn_eq_stock_fin_is_all_financing_expense"
_M_SHORT_TERM_LOANS = "ricequant_cn_eq_stock_fin_bs_all_short_term_loans"
_M_FIN_LIABILITIES = "ricequant_cn_eq_stock_fin_bs_all_financial_liabilities"
_M_NON_CURRENT_DUE_1Y = "ricequant_cn_eq_stock_fin_bs_all_non_current_liability_due_one_year"
_M_SHORT_TERM_DEBT = "ricequant_cn_eq_stock_fin_bs_all_short_term_debt"
_M_LONG_TERM_LOANS = "ricequant_cn_eq_stock_fin_bs_all_long_term_loans"
_M_BOND_PAYABLE = "ricequant_cn_eq_stock_fin_bs_all_bond_payable"
_M_LONG_TERM_PAYABLE = "ricequant_cn_eq_stock_fin_bs_all_long_term_payable"
_M_LIABILITIES_FOR_SALE = "ricequant_cn_eq_stock_fin_bs_all_liabilities_hold_for_sale"

_QUARTER_END_MMDD = {"0331", "0630", "0930", "1231"}

_ROIC_UPSTREAM_DEBT = (
    _M_SHORT_TERM_LOANS,
    _M_FIN_LIABILITIES,
    _M_NON_CURRENT_DUE_1Y,
    _M_SHORT_TERM_DEBT,
    _M_LONG_TERM_LOANS,
    _M_BOND_PAYABLE,
    _M_LONG_TERM_PAYABLE,
    _M_LIABILITIES_FOR_SALE,
)
_ROIC_ALL_UPSTREAM = (
    _M_OPPROFIT,
    _M_INCOME_TAX,
    _M_FIN_EXPENSE,
    _M_TOTAL_ASSETS,
    _M_TOTAL_LIABILITIES,
    *_ROIC_UPSTREAM_DEBT,
)


# ── PIT helpers (原 build_temp_matrices.py 原样搬运) ──────────────────────

def _pit_resolve_by_biz(df: pd.DataFrame) -> pd.DataFrame:
    """MultiIndex(ann_date, biz_date) → biz_date × stock, last revision per biz_date."""
    if not isinstance(df.index, pd.MultiIndex) or df.index.nlevels != 2:
        return df
    ann_name, biz_name = df.index.names[:2]
    biz_values = pd.DatetimeIndex(pd.to_datetime(df.index.get_level_values(biz_name)))
    ann_values = pd.DatetimeIndex(pd.to_datetime(df.index.get_level_values(ann_name)))
    quarter_mask = biz_values.strftime("%m%d").isin(_QUARTER_END_MMDD)
    if not bool(np.any(quarter_mask)):
        return pd.DataFrame(dtype=float)
    positions = np.flatnonzero(quarter_mask)
    order = np.lexsort((ann_values.asi8[positions], biz_values.asi8[positions]))
    ordered = df.iloc[positions[order]]
    ordered_biz = pd.DatetimeIndex(biz_values[positions][order], name="biz_date")
    out = ordered.groupby(ordered_biz, sort=True).last()
    out.columns.name = df.columns.name
    return out.reindex(columns=df.columns)


def _report_period_lag_label(label, quarters: int):
    dt = pd.Timestamp(label)
    quarter_ends = ("0331", "0630", "0930", "1231")
    mmdd = dt.strftime("%m%d")
    if mmdd not in quarter_ends:
        return pd.NaT
    absolute_quarter = int(dt.year) * 4 + quarter_ends.index(mmdd)
    lagged = absolute_quarter - int(quarters)
    year = lagged // 4
    mmdd_out = quarter_ends[lagged % 4]
    return pd.Timestamp(f"{year}{mmdd_out}")


def _report_period_lag_frame(values: pd.DataFrame, quarters: int) -> pd.DataFrame:
    if values.empty:
        return values
    source = values.copy()
    source.index = pd.DatetimeIndex(pd.to_datetime(source.index), name=values.index.name)
    if source.index.has_duplicates:
        source = source.groupby(level=0, sort=True).last()
    lag_index = pd.DatetimeIndex(
        [_report_period_lag_label(x, quarters) for x in pd.DatetimeIndex(pd.to_datetime(values.index))],
        name=values.index.name,
    )
    out = source.reindex(lag_index)
    out.index = values.index
    return out.reindex(columns=values.columns)


def _ttm_from_ytd(ytd: pd.DataFrame) -> pd.DataFrame:
    """YTD 累计 → 各报告期 TTM: TTM(Q) = YTD(Q) + Annual(prev) − YTD(same_Q_prev)。"""
    if ytd.empty:
        return ytd
    source = ytd.copy()
    source.index = pd.DatetimeIndex(pd.to_datetime(source.index), name=ytd.index.name)
    source = source.sort_index()
    if source.index.has_duplicates:
        source = source.groupby(level=0, sort=True).last()

    lag_1q = _report_period_lag_frame(source, 1)
    lag_2q = _report_period_lag_frame(source, 2)
    lag_3q = _report_period_lag_frame(source, 3)
    lag_4q = _report_period_lag_frame(source, 4)

    out = pd.DataFrame(np.nan, index=source.index, columns=source.columns, dtype=float)
    mmdd = source.index.strftime("%m%d")
    out.loc[mmdd == "1231"] = source.loc[mmdd == "1231"]
    out.loc[mmdd == "0930"] = source.loc[mmdd == "0930"] + lag_3q.loc[mmdd == "0930"] - lag_4q.loc[mmdd == "0930"]
    out.loc[mmdd == "0630"] = source.loc[mmdd == "0630"] + lag_2q.loc[mmdd == "0630"] - lag_4q.loc[mmdd == "0630"]
    out.loc[mmdd == "0331"] = source.loc[mmdd == "0331"] + lag_1q.loc[mmdd == "0331"] - lag_4q.loc[mmdd == "0331"]
    out.columns.name = source.columns.name
    return out.reindex(index=ytd.index, columns=ytd.columns)


def _quarter_from_ytd(ytd: pd.DataFrame) -> pd.DataFrame:
    """YTD 累计 → 单季: Q1 = YTD_Q1; Qn = YTD_Qn − YTD_{Qn−1}。"""
    if ytd.empty:
        return ytd
    source = ytd.copy()
    source.index = pd.DatetimeIndex(pd.to_datetime(source.index), name=ytd.index.name)
    source = source.sort_index()
    if source.index.has_duplicates:
        source = source.groupby(level=0, sort=True).last()

    lag_1q = _report_period_lag_frame(source, 1)
    out = pd.DataFrame(np.nan, index=source.index, columns=source.columns, dtype=float)
    mmdd = source.index.strftime("%m%d")
    out.loc[mmdd == "0331"] = source.loc[mmdd == "0331"]
    for qe in ("0630", "0930", "1231"):
        mask = mmdd == qe
        out.loc[mask] = source.loc[mask].values - lag_1q.loc[mask].values
    out.columns.name = source.columns.name
    return out.reindex(index=ytd.index, columns=ytd.columns)


def _rolling_non_nan_mean(df: pd.DataFrame, window: int) -> pd.DataFrame:
    if df.empty:
        return df
    numeric = df.apply(pd.to_numeric, errors="coerce")
    result = numeric.rolling(int(window), min_periods=1).mean()
    result.columns.name = df.columns.name
    return result


def _recover_ann_dates(source_matrix: pd.DataFrame) -> pd.Series:
    """(biz_date, stock) → min ann_date (首次可见日) — 原 dict 版的 Series 等价形。

    取 MIN: 每个 biz_date 的数据先在自身季度报告出现, 后续报告中再以对比数据复现;
    PIT 可见性从首次出现起算。
    """
    if not isinstance(source_matrix.index, pd.MultiIndex):
        return pd.Series(dtype="datetime64[ns]")
    biz_vals = pd.DatetimeIndex(pd.to_datetime(source_matrix.index.get_level_values(1)))
    quarter_mask = biz_vals.strftime("%m%d").isin(_QUARTER_END_MMDD)
    subset = source_matrix.loc[quarter_mask]
    if subset.empty:
        return pd.Series(dtype="datetime64[ns]")
    long = subset.stack(future_stack=True).reset_index()
    long.columns = ["ann_date", "biz_date", "stock", "value"]
    long = long.dropna(subset=["value"])
    long["ann_date"] = pd.to_datetime(long["ann_date"])
    long["biz_date"] = pd.to_datetime(long["biz_date"])
    return long.groupby(["biz_date", "stock"])["ann_date"].min()


def _merge_ann_maps(*raw_dfs: pd.DataFrame) -> pd.Series:
    """多上游 ann map 合并 — 同键取 max (PIT 安全: 全部上游可见才可见)。"""
    maps = [m for m in (_recover_ann_dates(df) for df in raw_dfs) if len(m)]
    if not maps:
        return pd.Series(dtype="datetime64[ns]")
    if len(maps) == 1:
        return maps[0]
    return pd.concat(maps).groupby(level=[0, 1]).max()


def _build_pit_multiindex(ratio: pd.DataFrame, ann_map: pd.Series) -> pd.DataFrame:
    """biz_date × stock → MultiIndex(ann_date, biz_date) × stock 稀疏面板 (矢量化)。"""
    stacked = ratio.stack(future_stack=True).dropna()
    if stacked.empty:
        return pd.DataFrame(dtype=float)
    biz = pd.DatetimeIndex(pd.to_datetime(stacked.index.get_level_values(0)))
    symbols = pd.Index(stacked.index.get_level_values(1).astype(str))
    if len(ann_map):
        keys = pd.MultiIndex.from_arrays([biz, symbols])
        ann = pd.Series(ann_map.reindex(keys).to_numpy())
    else:
        ann = pd.Series(pd.NaT, index=range(len(stacked)), dtype="datetime64[ns]")
    fallback = pd.Series(biz) + pd.DateOffset(months=4)
    ann = ann.fillna(fallback)
    long = pd.DataFrame(
        {
            "ann_date": ann.to_numpy(),
            "biz_date": biz,
            "symbol": symbols.to_numpy(),
            "value": stacked.to_numpy(),
        }
    )
    pivot = long.pivot_table(
        index=["ann_date", "biz_date"], columns="symbol", values="value", aggfunc="last",
    )
    pivot.index.names = ["ann_date", "biz_date"]
    return pivot


def _finalize_pit_panel(ratio: pd.DataFrame, ann_map: pd.Series, matrix_name: str) -> pd.DataFrame:
    """PIT 面板成形 + 列名归一 (复刻原 _finalize_factor_matrix 的 frame 段)。"""
    pit_panel = _build_pit_multiindex(ratio, ann_map)
    if pit_panel.empty:
        raise RuntimeError(f"{matrix_name} matrix build produced no data")
    # 原脚本尾步: 列表推导逐列 normalize (标签级映射, 非数据行循环);
    # 列 Index name 因此为 None — 与现存产物逐字节一致
    pit_panel.columns = [normalize_symbol(c) for c in pit_panel.columns]
    return pit_panel


def _adj_np_q(np_parent_biz: pd.DataFrame, nonrec_biz: pd.DataFrame) -> pd.DataFrame:
    """单季调整净利 = Q(NP_parent) − Q(NONREC), NONREC 缺失按 0。"""
    np_q = _quarter_from_ytd(np_parent_biz)
    nonrec_q = _quarter_from_ytd(nonrec_biz)
    np_q, nonrec_q = np_q.align(nonrec_q, join="outer", axis=0)
    np_q, nonrec_q = np_q.align(nonrec_q, join="outer", axis=1)
    return np_q - nonrec_q.fillna(0)


def _adj_np_ttm(np_parent_biz: pd.DataFrame, nonrec_biz: pd.DataFrame) -> pd.DataFrame:
    """TTM 调整净利 = TTM(NP_parent) − TTM(NONREC), NONREC 缺失按 0。"""
    np_ttm = _ttm_from_ytd(np_parent_biz)
    nonrec_ttm = _ttm_from_ytd(nonrec_biz)
    np_ttm, nonrec_ttm = np_ttm.align(nonrec_ttm, join="outer", axis=0)
    np_ttm, nonrec_ttm = np_ttm.align(nonrec_ttm, join="outer", axis=1)
    return np_ttm - nonrec_ttm.fillna(0)


def _compute_debt(bs_matrices: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """DEBT = 8 项带息负债累加, 逐项 fillna(0) (固定 8 项, 非数据行循环)。"""
    result = None
    for name in _ROIC_UPSTREAM_DEBT:
        item = bs_matrices[name]
        if result is None:
            result = item.fillna(0)
        else:
            result, item = result.align(item.fillna(0), join="outer", axis=0)
            result, item = result.align(item, join="outer", axis=1)
            result = result.fillna(0) + item.fillna(0)
    return result


def _load_biz(ctx, matrix_name: str) -> pd.DataFrame:
    """上游 PIT matrix → last-revision biz_date × stock 数值截面。"""
    raw = ctx.load_matrix(matrix_name, keep_ann=True)
    return _pit_resolve_by_biz(raw).apply(pd.to_numeric, errors="coerce")


class _LegacySingleFactorBase(BaseMatrix):
    """legacy_single ROE/ROA/ROIC 基类 (下划线开头 → 不被 registry 发现)。"""

    matrix_class = "factor"
    source = "ricequant"
    author = "panyue"
    owner_code = "legacy_single_factors_daily"
    matrix_source = "ricequant financial statements"
    scope = "A 股全市场"
    adjusted = "不复权"
    frequency = "event"
    known_limitations = (
        "last-revision 口径 (同 biz_date 取最新 ann_date 修订)",
        "TTM 计算在缺失前期季报时输出 NaN (不做外推填充)",
        "ann_date 取全部上游 PIT 首次可见日的 max; 缺失键回退 biz_date + 4 个月",
    )

    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__(**kwargs)
        if cls.__name__.startswith("_") or not cls.matrix_name:
            return
        cls.rebuild_hint = f".venv/bin/python3 -m quant_core.matrix build {cls.matrix_name}"


class RoeTtmMatrix(_LegacySingleFactorBase):
    """ROE_TTM = TTM 扣非归母净利润 / 最近四季滚动均值归母权益 (仅正值)。"""

    matrix_name = "ricequant_cn_eq_stock_profit_1d_roe_ttm"
    transform_desc = (
        "ROE_TTM = TTM扣非归母净利润 / 最近四季滚动均值股东权益. "
        "numerator: _ttm_from_ytd(ricequant IS net_profit_deduct_non_recurring_pnl); "
        "denominator: rolling_4q_mean(ricequant BS equity_parent_company); "
        "denominator_positive filter applied."
    )
    derivation = "ROE_TTM = TTM(net_profit_deduct) / rolling_4q_mean(equity_parent) [positive only]"
    matrix_source = "ricequant IS (net_profit_deduct) + BS (equity_parent)"
    dependencies = (
        MatrixDependency(ref=_M_NP_DEDUCT, ref_type="matrix"),
        MatrixDependency(ref=_M_EQUITY_PARENT, ref_type="matrix"),
    )

    def build(self, ctx):
        np_raw = ctx.load_matrix(_M_NP_DEDUCT, keep_ann=True)
        eq_raw = ctx.load_matrix(_M_EQUITY_PARENT, keep_ann=True)

        np_biz = _pit_resolve_by_biz(np_raw).apply(pd.to_numeric, errors="coerce")
        eq_biz = _pit_resolve_by_biz(eq_raw).apply(pd.to_numeric, errors="coerce")

        np_ttm = _ttm_from_ytd(np_biz)
        eq_avg = _rolling_non_nan_mean(eq_biz, 4)

        np_ttm, eq_avg = np_ttm.align(eq_avg, join="outer", axis=0)
        np_ttm, eq_avg = np_ttm.align(eq_avg, join="outer", axis=1)

        eq_avg_positive = eq_avg.where(eq_avg > 0)
        complete_mask = np_ttm.notna() & eq_avg_positive.notna()
        ratio = (np_ttm / eq_avg_positive).where(complete_mask)

        ann_map = _merge_ann_maps(np_raw, eq_raw)
        return _finalize_pit_panel(ratio, ann_map, self.matrix_name)


class RoeQMatrix(_LegacySingleFactorBase):
    """ROE_Q = 单季调整净利润 (NP_parent − NONREC) / 归母权益 (仅正值)。"""

    matrix_name = "ricequant_cn_eq_stock_profit_1d_roe_q"
    transform_desc = (
        "ROE_Q = 单季度调整净利润(NP_parent - NONREC) / 归母权益(正值). denominator_positive filter."
    )
    derivation = "ROE_Q = quarter(NP_parent - NONREC) / equity_parent [positive only]"
    dependencies = (
        MatrixDependency(ref=_M_NP_PARENT, ref_type="matrix"),
        MatrixDependency(ref=_M_NONREC_PNL, ref_type="matrix"),
        MatrixDependency(ref=_M_EQUITY_PARENT, ref_type="matrix"),
    )

    def build(self, ctx):
        np_raw = ctx.load_matrix(_M_NP_PARENT, keep_ann=True)
        nonrec_raw = ctx.load_matrix(_M_NONREC_PNL, keep_ann=True)
        eq_raw = ctx.load_matrix(_M_EQUITY_PARENT, keep_ann=True)

        np_biz = _pit_resolve_by_biz(np_raw).apply(pd.to_numeric, errors="coerce")
        nonrec_biz = _pit_resolve_by_biz(nonrec_raw).apply(pd.to_numeric, errors="coerce")
        eq_biz = _pit_resolve_by_biz(eq_raw).apply(pd.to_numeric, errors="coerce")

        numerator = _adj_np_q(np_biz, nonrec_biz)
        denominator = eq_biz

        numerator, denominator = numerator.align(denominator, join="outer", axis=0)
        numerator, denominator = numerator.align(denominator, join="outer", axis=1)

        denom_positive = denominator.where(denominator > 0)
        complete_mask = numerator.notna() & denom_positive.notna()
        ratio = (numerator / denom_positive).where(complete_mask)

        ann_map = _merge_ann_maps(np_raw, nonrec_raw, eq_raw)
        return _finalize_pit_panel(ratio, ann_map, self.matrix_name)


class RoaQMatrix(_LegacySingleFactorBase):
    """ROA_Q = 单季调整净利润 (NP_parent − NONREC) / 总资产 (≠0)。"""

    matrix_name = "ricequant_cn_eq_stock_profit_1d_roa_q"
    transform_desc = "ROA_Q = 单季度调整净利润(NP_parent - NONREC) / 总资产."
    derivation = "ROA_Q = quarter(NP_parent - NONREC) / total_assets"
    dependencies = (
        MatrixDependency(ref=_M_NP_PARENT, ref_type="matrix"),
        MatrixDependency(ref=_M_NONREC_PNL, ref_type="matrix"),
        MatrixDependency(ref=_M_TOTAL_ASSETS, ref_type="matrix"),
    )

    def build(self, ctx):
        np_raw = ctx.load_matrix(_M_NP_PARENT, keep_ann=True)
        nonrec_raw = ctx.load_matrix(_M_NONREC_PNL, keep_ann=True)
        ta_raw = ctx.load_matrix(_M_TOTAL_ASSETS, keep_ann=True)

        np_biz = _pit_resolve_by_biz(np_raw).apply(pd.to_numeric, errors="coerce")
        nonrec_biz = _pit_resolve_by_biz(nonrec_raw).apply(pd.to_numeric, errors="coerce")
        ta_biz = _pit_resolve_by_biz(ta_raw).apply(pd.to_numeric, errors="coerce")

        numerator = _adj_np_q(np_biz, nonrec_biz)
        denominator = ta_biz

        numerator, denominator = numerator.align(denominator, join="outer", axis=0)
        numerator, denominator = numerator.align(denominator, join="outer", axis=1)

        complete_mask = numerator.notna() & denominator.notna() & (denominator != 0)
        ratio = (numerator / denominator).where(complete_mask)

        ann_map = _merge_ann_maps(np_raw, nonrec_raw, ta_raw)
        return _finalize_pit_panel(ratio, ann_map, self.matrix_name)


class RoaTtmMatrix(_LegacySingleFactorBase):
    """ROA_TTM = TTM 调整净利润 (NP_parent − NONREC) / 四季滚动均值总资产 (≠0)。"""

    matrix_name = "ricequant_cn_eq_stock_profit_1d_roa_ttm"
    transform_desc = "ROA_TTM = TTM调整净利润(NP_parent - NONREC) / 4季滚动均值总资产."
    derivation = "ROA_TTM = TTM(NP_parent - NONREC) / rolling_4q_mean(total_assets)"
    dependencies = (
        MatrixDependency(ref=_M_NP_PARENT, ref_type="matrix"),
        MatrixDependency(ref=_M_NONREC_PNL, ref_type="matrix"),
        MatrixDependency(ref=_M_TOTAL_ASSETS, ref_type="matrix"),
    )

    def build(self, ctx):
        np_raw = ctx.load_matrix(_M_NP_PARENT, keep_ann=True)
        nonrec_raw = ctx.load_matrix(_M_NONREC_PNL, keep_ann=True)
        ta_raw = ctx.load_matrix(_M_TOTAL_ASSETS, keep_ann=True)

        np_biz = _pit_resolve_by_biz(np_raw).apply(pd.to_numeric, errors="coerce")
        nonrec_biz = _pit_resolve_by_biz(nonrec_raw).apply(pd.to_numeric, errors="coerce")
        ta_biz = _pit_resolve_by_biz(ta_raw).apply(pd.to_numeric, errors="coerce")

        numerator = _adj_np_ttm(np_biz, nonrec_biz)
        denominator = _rolling_non_nan_mean(ta_biz, 4)

        numerator, denominator = numerator.align(denominator, join="outer", axis=0)
        numerator, denominator = numerator.align(denominator, join="outer", axis=1)

        complete_mask = numerator.notna() & denominator.notna() & (denominator != 0)
        ratio = (numerator / denominator).where(complete_mask)

        ann_map = _merge_ann_maps(np_raw, nonrec_raw, ta_raw)
        return _finalize_pit_panel(ratio, ann_map, self.matrix_name)


class RoicQMatrix(_LegacySingleFactorBase):
    """ROIC_Q = 单季 NOPAT (OP − TAX + FIN_EXP) / 投入资本 (TA − TL + DEBT, ≠0)。"""

    matrix_name = "ricequant_cn_eq_stock_profit_1d_roic_q"
    transform_desc = "ROIC_Q = 单季度NOPAT(OP-TAX+FIN_EXP) / 投入资本(TA-TL+DEBT)."
    derivation = "ROIC_Q = quarter(OP - TAX + FIN_EXP) / (TA - TL + DEBT_Q)"
    dependencies = tuple(MatrixDependency(ref=m, ref_type="matrix") for m in _ROIC_ALL_UPSTREAM)

    def build(self, ctx):
        raw_dfs = {m: ctx.load_matrix(m, keep_ann=True) for m in _ROIC_ALL_UPSTREAM}
        biz_dfs = {
            m: _pit_resolve_by_biz(raw_dfs[m]).apply(pd.to_numeric, errors="coerce")
            for m in _ROIC_ALL_UPSTREAM
        }

        # 分子: NOPAT_Q = OP_Q - TAX_Q + FIN_EXP_Q
        op_q = _quarter_from_ytd(biz_dfs[_M_OPPROFIT])
        tax_q = _quarter_from_ytd(biz_dfs[_M_INCOME_TAX])
        fin_exp_q = _quarter_from_ytd(biz_dfs[_M_FIN_EXPENSE])
        op_q, tax_q = op_q.align(tax_q.fillna(0), join="outer", axis=0)
        op_q, tax_q = op_q.align(tax_q, join="outer", axis=1)
        op_q, fin_exp_q = op_q.align(fin_exp_q.fillna(0), join="outer", axis=0)
        op_q, fin_exp_q = op_q.align(fin_exp_q, join="outer", axis=1)
        nopat_q = op_q - tax_q.fillna(0) + fin_exp_q.fillna(0)

        # 分母: IC_Q = TA - TL + DEBT_Q
        ta = biz_dfs[_M_TOTAL_ASSETS]
        tl = biz_dfs[_M_TOTAL_LIABILITIES]
        debt_q = _compute_debt({m: biz_dfs[m] for m in _ROIC_UPSTREAM_DEBT})
        ta, tl = ta.align(tl, join="outer", axis=0)
        ta, tl = ta.align(tl, join="outer", axis=1)
        ta, debt_q = ta.align(debt_q, join="outer", axis=0)
        ta, debt_q = ta.align(debt_q, join="outer", axis=1)
        ic_q = ta - tl.fillna(0) + debt_q.fillna(0)

        nopat_q, ic_q = nopat_q.align(ic_q, join="outer", axis=0)
        nopat_q, ic_q = nopat_q.align(ic_q, join="outer", axis=1)

        complete_mask = nopat_q.notna() & ic_q.notna() & (ic_q != 0)
        ratio = (nopat_q / ic_q).where(complete_mask)

        ann_map = _merge_ann_maps(*raw_dfs.values())
        return _finalize_pit_panel(ratio, ann_map, self.matrix_name)


class RoicTtmMatrix(_LegacySingleFactorBase):
    """ROIC_TTM = TTM NOPAT / rolling_4q_mean(TA − TL + DEBT) (≠0)。"""

    matrix_name = "ricequant_cn_eq_stock_profit_1d_roic_ttm"
    transform_desc = "ROIC_TTM = TTM NOPAT(OP-TAX+FIN_EXP) / 4季滚动均值投入资本(TA-TL+DEBT)."
    derivation = "ROIC_TTM = TTM(OP - TAX + FIN_EXP) / rolling_4q_mean(TA - TL + DEBT)"
    dependencies = tuple(MatrixDependency(ref=m, ref_type="matrix") for m in _ROIC_ALL_UPSTREAM)

    def build(self, ctx):
        raw_dfs = {m: ctx.load_matrix(m, keep_ann=True) for m in _ROIC_ALL_UPSTREAM}
        biz_dfs = {
            m: _pit_resolve_by_biz(raw_dfs[m]).apply(pd.to_numeric, errors="coerce")
            for m in _ROIC_ALL_UPSTREAM
        }

        # 分子: NOPAT_TTM = TTM(OP) - TTM(TAX) + TTM(FIN_EXP)
        op_ttm = _ttm_from_ytd(biz_dfs[_M_OPPROFIT])
        tax_ttm = _ttm_from_ytd(biz_dfs[_M_INCOME_TAX])
        fin_exp_ttm = _ttm_from_ytd(biz_dfs[_M_FIN_EXPENSE])
        op_ttm, tax_ttm = op_ttm.align(tax_ttm.fillna(0), join="outer", axis=0)
        op_ttm, tax_ttm = op_ttm.align(tax_ttm, join="outer", axis=1)
        op_ttm, fin_exp_ttm = op_ttm.align(fin_exp_ttm.fillna(0), join="outer", axis=0)
        op_ttm, fin_exp_ttm = op_ttm.align(fin_exp_ttm, join="outer", axis=1)
        nopat_ttm = op_ttm - tax_ttm.fillna(0) + fin_exp_ttm.fillna(0)

        # 分母: IC_TTM_AVG = rolling_4q_mean(TA) - rolling_4q_mean(TL) + DEBT_TTM_AVG
        ta_avg = _rolling_non_nan_mean(biz_dfs[_M_TOTAL_ASSETS], 4)
        tl_avg = _rolling_non_nan_mean(biz_dfs[_M_TOTAL_LIABILITIES], 4)
        debt_items_avg = {m: _rolling_non_nan_mean(biz_dfs[m], 4) for m in _ROIC_UPSTREAM_DEBT}
        debt_avg = _compute_debt(debt_items_avg)
        ta_avg, tl_avg = ta_avg.align(tl_avg, join="outer", axis=0)
        ta_avg, tl_avg = ta_avg.align(tl_avg, join="outer", axis=1)
        ta_avg, debt_avg = ta_avg.align(debt_avg, join="outer", axis=0)
        ta_avg, debt_avg = ta_avg.align(debt_avg, join="outer", axis=1)
        ic_ttm_avg = ta_avg - tl_avg.fillna(0) + debt_avg.fillna(0)

        nopat_ttm, ic_ttm_avg = nopat_ttm.align(ic_ttm_avg, join="outer", axis=0)
        nopat_ttm, ic_ttm_avg = nopat_ttm.align(ic_ttm_avg, join="outer", axis=1)

        complete_mask = nopat_ttm.notna() & ic_ttm_avg.notna() & (ic_ttm_avg != 0)
        ratio = (nopat_ttm / ic_ttm_avg).where(complete_mask)

        ann_map = _merge_ann_maps(*raw_dfs.values())
        return _finalize_pit_panel(ratio, ann_map, self.matrix_name)
