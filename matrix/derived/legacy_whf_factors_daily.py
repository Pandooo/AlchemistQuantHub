"""WHF 复现管线专属口径 matrix (owner: legacy_whf_factors_daily)。

治理裁决 (2026-07-02, 双版本共存): wind_cn_eq_stock_profitnotice_pit_netprofitmin
于 2026-06-25 契约化重建后为"忠实 raw"新口径 (直取 netprofitmin, 无回填/过滤);
WHF 因子链依赖的旧口径 (NVL(min,max) 回填 + ann-biz>=-90d 过滤) 以 whf_ 前缀
另立本 matrix, 供 finnoticeexpress 组合链与 legacy WHF NoticeNPMin 因子消费。

考证源 (逻辑真搬, 不 import 原脚本):
``factor/panyue/legacy_whf_factors_daily/exploration/build_wind_pit_matrices.py``
``build_notice_matrices()`` 的 netprofitmin 段 (2026-06-09 现存组合产物的原始配方)。

── WHF factor-derived 基础财务指标 27 matrix (2026-07-02 孤儿消融迁移) ──
考证源 (逻辑真搬, 不 import 原脚本):
``factor/panyue/legacy_whf_factors_daily/exploration/build_factor_matrices.py``
(``FACTOR_MATRICES`` 全部 27 项: ttm 5 + q 5 + growth_yoy 5 + growth_q_yoy 4 +
ttm_g_zscore 4 + ratio_q 4)。原脚本口径要点原样保留:

- 上游是 RQ PIT 财务累计 matrix; 先 ``_pit_resolve_by_biz`` 取 last-revision
  (同 biz_date 取最新 ann_date 修订) 得 biz_date × stock 截面, 再做 TTM / 单季 /
  同比 / z-score / 比率派生;
- TTM(Q) = YTD(Q) + Annual(prev_year) − YTD(same_Q_prev_year), Q4 直接取年报;
  缺前期季报输出 NaN (不做外推填充);
- 单季 Q1 = YTD(Q1), Qn = YTD(Qn) − YTD(Qn−1);
- 同比 g = (X − X_lag4Q) / |X_lag4Q| (inf → NaN);
- z-score: 最近 8 期 TTM 增速窗口 (当前增速 − 均值) / std(ddof=1), 有效增速
  <4 期输出 NaN;
- ratio_q: 单季分子 / avg(分母当期, 分母上期), 分母仅取正值;
- PIT 化: (biz, stock) 的 ann_date 取上游 raw PIT 首次可见日 (min ann);
  ratio 类分母 ann_map 以 dict.update 语义覆盖分子 (原脚本行为); 缺失回退
  biz_date + 4 个月; 落盘 MultiIndex(ann_date, biz_date) 稀疏面板 float64。

与原脚本的两处非数值差异 (输出逐字节一致, 2026-07-02 双 scratch parity 验证):
- ``_build_pit_multiindex`` 由逐 (biz, stock) 单元格循环改为 stack + 矢量 ann
  映射 + 同一 pivot_table (matrix 层禁逐行循环铁律);
- ``_ttm_growth_zscore`` 删除原函数内从未消费的中间 lag frame 计算 (纯函数无副作
  用), 参与运算的 lag 组合逐项保留。
"""

from __future__ import annotations

import warnings

import numpy as np
import pandas as pd

from quant_core.matrix import BaseMatrix, MatrixDependency


def _pit_pivot(
    df: pd.DataFrame,
    ann_col: str,
    biz_col: str,
    symbol_col: str,
    value_col: str,
) -> pd.DataFrame:
    """PIT 事件 pivot (原 build_wind_pit_matrices.build_pit_matrix 原样搬运)。"""
    work = df[[ann_col, biz_col, symbol_col, value_col]].copy()
    work = work.dropna(subset=[ann_col, biz_col, symbol_col, value_col])
    work[ann_col] = pd.to_datetime(work[ann_col], format="%Y%m%d", errors="coerce")
    work[biz_col] = pd.to_datetime(work[biz_col], format="%Y%m%d", errors="coerce")
    work = work.dropna(subset=[ann_col, biz_col])
    work = work.sort_values([ann_col, biz_col, symbol_col])
    work = work.drop_duplicates(subset=[ann_col, biz_col, symbol_col], keep="last")
    pivot = work.pivot_table(
        index=[ann_col, biz_col],
        columns=symbol_col,
        values=value_col,
        aggfunc="last",
    )
    pivot.index.names = ["ann_date", "biz_date"]
    pivot.columns.name = None
    return pivot.sort_index().astype("float32")


class WhfProfitnoticePitNetprofitminMatrix(BaseMatrix):
    """业绩预告净利下限 — WHF 旧口径 (NVL 回填 + -90d 过滤)。"""

    matrix_name = "whf_cn_eq_stock_profitnotice_pit_netprofitmin"
    matrix_class = "source_normalized"
    source = "whf"  # WHF 复现管线命名空间 (raw 实际来自 wind)
    author = "panyue"
    matrix_source = "wind.AShareProfitNotice (cn_eq_stock_profitnotice) - WHF 口径预告净利下限"
    transform_desc = (
        "PIT 双 index 宽表 (WHF 口径): NVL(netprofitmin, netprofitmax) 回填下限缺失 + "
        "×10000 (万元→元) + 过滤 ann-biz >= -90d (剔除报告期前 90 天以上的超早预告); "
        "ann=s_profitnotice_firstanndate, biz=s_profitnotice_period"
    )
    derivation = (
        "np_min = NVL(s_profitnotice_netprofitmin, s_profitnotice_netprofitmax) × 10000; "
        "filter (firstanndate - period) >= -90d; "
        "pivot_table(index=(ann_date,biz_date), columns=wind_code, aggfunc=last) → float32"
    )
    scope = "A 股业绩预告净利下限 (PIT, WHF 业务口径)"
    adjusted = "不复权"
    frequency = "event/report_period"
    known_limitations = (
        "WHF 业务口径 (下限缺失用上限回填 → 引入'下限=上限'乐观偏差; -90d 过滤剔除超早预告), 非忠实 raw",
        "忠实 raw 版本见 wind_cn_eq_stock_profitnotice_pit_netprofitmin (2026-06-25 起新口径, 双版本共存治理裁决 2026-07-02)",
        "单位: 元 (原始万元已 ×10000)",
    )
    same_source_other = (
        {
            "path": "matrix/wind_cn_eq_stock_profitnotice_pit_netprofitmin",
            "diff_desc": "忠实 raw 新口径 (直取 netprofitmin, 无回填/过滤); 通用消费用它, WHF 链用本 matrix",
        },
    )
    dependencies = (
        MatrixDependency(
            ref=".data/raw/wind/cn_eq_stock_profitnotice",
            ref_type="raw",
            fields=(
                "wind_code",
                "s_profitnotice_firstanndate",
                "s_profitnotice_period",
                "s_profitnotice_netprofitmin",
                "s_profitnotice_netprofitmax",
            ),
        ),
    )

    def build(self, ctx):
        dep = self.dependencies[0]
        raw = ctx.load_raw(dep, loader={"select_columns": list(dep.fields)})
        raw["np_min_yuan"] = (
            raw["s_profitnotice_netprofitmin"].fillna(raw["s_profitnotice_netprofitmax"]) * 10000
        )
        ann = pd.to_datetime(raw["s_profitnotice_firstanndate"], format="%Y%m%d", errors="coerce")
        biz = pd.to_datetime(raw["s_profitnotice_period"], format="%Y%m%d", errors="coerce")
        filtered = raw[((ann - biz) >= pd.Timedelta(days=-90)) & ann.notna() & biz.notna()].copy()
        return _pit_pivot(
            filtered,
            "s_profitnotice_firstanndate",
            "s_profitnotice_period",
            "wind_code",
            "np_min_yuan",
        )


# ════════════════════════════════════════════════════════════════════════
# WHF factor-derived 基础财务指标 (build_factor_matrices.py 原配方真搬)
# ════════════════════════════════════════════════════════════════════════

_M_NP_PARENT_Q = "ricequant_cn_eq_stock_fin_is_all_net_profit_parent_company"
_M_NP_DEDUCT = "ricequant_cn_eq_stock_fin_is_all_adjusted_net_profit"
_M_OPER_REVENUE_Q = "ricequant_cn_eq_stock_fin_is_all_operating_revenue"
_M_OPER_PROFIT_Q = "ricequant_cn_eq_stock_fin_is_all_profit_from_operation"
_M_CFO_Q = "ricequant_cn_eq_stock_fin_cf_all_cash_flow_from_operating_activities"
_M_EQUITY_PARENT = "ricequant_cn_eq_stock_fin_bs_all_equity_parent_company"
_M_TOTAL_ASSETS = "ricequant_cn_eq_stock_fin_bs_all_total_assets"

_QUARTER_END_MMDD = {"0331", "0630", "0930", "1231"}


# ── PIT helpers (原 build_factor_matrices.py 原样搬运) ────────────────────

def _pit_resolve_by_biz(df: pd.DataFrame) -> pd.DataFrame:
    """MultiIndex(ann_date, biz_date) → biz_date × stock, last revision."""
    if not isinstance(df.index, pd.MultiIndex) or df.index.nlevels != 2:
        return df
    biz_values = pd.DatetimeIndex(pd.to_datetime(df.index.get_level_values(1)))
    ann_values = pd.DatetimeIndex(pd.to_datetime(df.index.get_level_values(0)))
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


def _report_period_lag_label(dt: pd.Timestamp, quarters: int):
    quarter_ends = ("0331", "0630", "0930", "1231")
    mmdd = dt.strftime("%m%d")
    if mmdd not in quarter_ends:
        return pd.NaT
    absolute_quarter = dt.year * 4 + quarter_ends.index(mmdd)
    lagged = absolute_quarter - quarters
    year = lagged // 4
    return pd.Timestamp(f"{year}{quarter_ends[lagged % 4]}")


def _report_period_lag_frame(values: pd.DataFrame, quarters: int) -> pd.DataFrame:
    if values.empty:
        return values
    source = values.copy()
    source.index = pd.DatetimeIndex(pd.to_datetime(source.index), name=values.index.name)
    if source.index.has_duplicates:
        source = source.groupby(level=0, sort=True).last()
    lag_index = pd.DatetimeIndex(
        [_report_period_lag_label(pd.Timestamp(x), quarters)
         for x in pd.DatetimeIndex(pd.to_datetime(values.index))],
        name=values.index.name,
    )
    out = source.reindex(lag_index)
    out.index = values.index
    return out.reindex(columns=values.columns)


def _recover_ann_dates(source_matrix: pd.DataFrame) -> pd.Series:
    """(biz_date, stock) → min ann_date (首次可见日) — 原 dict 版的 Series 等价形。"""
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


def _build_pit_multiindex(ratio: pd.DataFrame, ann_map: pd.Series) -> pd.DataFrame:
    """biz_date × stock → MultiIndex(ann_date, biz_date) × stock 稀疏面板。

    原逐 (biz, stock) 单元格循环的矢量化等价形: stack 取非 NaN 单元格 → ann_map
    reindex 映射首次可见日 (缺失回退 biz + 4 个月) → 同一 pivot_table 成形。
    """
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


# ── 核心派生计算 (原脚本原样搬运, 全量矢量面板操作) ──────────────────────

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
    out.loc[mmdd == "0930"] = (
        source.loc[mmdd == "0930"].values
        + lag_3q.loc[mmdd == "0930"].values
        - lag_4q.loc[mmdd == "0930"].values
    )
    out.loc[mmdd == "0630"] = (
        source.loc[mmdd == "0630"].values
        + lag_2q.loc[mmdd == "0630"].values
        - lag_4q.loc[mmdd == "0630"].values
    )
    out.loc[mmdd == "0331"] = (
        source.loc[mmdd == "0331"].values
        + lag_1q.loc[mmdd == "0331"].values
        - lag_4q.loc[mmdd == "0331"].values
    )
    out.columns.name = source.columns.name
    return out.reindex(index=ytd.index, columns=ytd.columns)


def _single_q_from_ytd(ytd: pd.DataFrame) -> pd.DataFrame:
    """YTD 累计 → 单季: Q1 = YTD 直取; 其余 = YTD(当期) − YTD(上季)。"""
    if ytd.empty:
        return ytd
    source = ytd.copy()
    source.index = pd.DatetimeIndex(pd.to_datetime(source.index), name=ytd.index.name)
    source = source.sort_index()
    if source.index.has_duplicates:
        source = source.groupby(level=0, sort=True).last()

    lag_1q = _report_period_lag_frame(source, 1)
    out = source - lag_1q
    mmdd = source.index.strftime("%m%d")
    out.loc[mmdd == "0331"] = source.loc[mmdd == "0331"]
    out.columns.name = source.columns.name
    return out.reindex(index=ytd.index, columns=ytd.columns)


def _growth_yoy(ytd: pd.DataFrame) -> pd.DataFrame:
    """YTD 累计 → TTM 同比增速。"""
    ttm = _ttm_from_ytd(ytd)
    lag_4q = _report_period_lag_frame(ttm, 4)
    with np.errstate(divide="ignore", invalid="ignore"):
        growth = (ttm - lag_4q) / lag_4q.abs()
    return growth.replace([np.inf, -np.inf], np.nan)


def _growth_q_yoy(ytd: pd.DataFrame) -> pd.DataFrame:
    """YTD 累计 → 单季同比增速。"""
    q = _single_q_from_ytd(ytd)
    lag_4q = _report_period_lag_frame(q, 4)
    with np.errstate(divide="ignore", invalid="ignore"):
        growth = (q - lag_4q) / lag_4q.abs()
    return growth.replace([np.inf, -np.inf], np.nan)


def _ttm_growth_zscore(ytd: pd.DataFrame) -> pd.DataFrame:
    """YTD 累计 → TTM 增速 Z-score (当前增速 vs 最近 8 期增速窗口, std ddof=1)。"""
    ttms = []
    source = ytd.copy()
    source.index = pd.DatetimeIndex(pd.to_datetime(source.index), name=ytd.index.name)
    if source.index.has_duplicates:
        source = source.groupby(level=0, sort=True).last()
    source = source.sort_index()

    for offset in range(9):
        mmdd = source.index.strftime("%m%d")
        ttm = pd.DataFrame(np.nan, index=source.index, columns=source.columns, dtype=float)
        cur = _report_period_lag_frame(source, offset)
        ttm.loc[mmdd == "1231"] = cur.loc[mmdd == "1231"]
        for q, q_lag_to_annual in [("0930", 3), ("0630", 2), ("0331", 1)]:
            annual_prev = _report_period_lag_frame(source, offset + q_lag_to_annual)
            same_q_prev = _report_period_lag_frame(source, offset + 4)
            mask = mmdd == q
            if mask.any():
                ttm.loc[mask] = (
                    cur.loc[mask].values
                    + annual_prev.loc[mask].values
                    - same_q_prev.loc[mask].values
                )
        ttms.append(ttm)

    growths = []
    for i in range(8):
        with np.errstate(divide="ignore", invalid="ignore"):
            g = (ttms[i] - ttms[i + 1]) / ttms[i + 1].abs()
        growths.append(g.replace([np.inf, -np.inf], np.nan))

    stacked = np.stack([g.values for g in growths], axis=-1)
    current_g = stacked[:, :, 0]
    with warnings.catch_warnings():
        # 全 NaN 切片上 nanmean/nanstd 的 RuntimeWarning 静默 (值本就是 NaN, 不变)
        warnings.simplefilter("ignore", RuntimeWarning)
        mean_g = np.nanmean(stacked, axis=-1)
        std_g = np.nanstd(stacked, axis=-1, ddof=1)
    count = np.isfinite(stacked).sum(axis=-1)

    with np.errstate(divide="ignore", invalid="ignore"):
        zscore = (current_g - mean_g) / std_g
    zscore[count < 4] = np.nan
    zscore[~np.isfinite(zscore)] = np.nan

    return pd.DataFrame(zscore, index=ttms[0].index, columns=ttms[0].columns, dtype=float)


def _ratio_q(
    numerator_ytd: pd.DataFrame,
    denominator_biz: pd.DataFrame,
    use_avg_denominator: bool = True,
) -> pd.DataFrame:
    """单季财务比率 (如 ROE_Q = NP_Q / avg(Equity)), 分母仅取正值。"""
    num_q = _single_q_from_ytd(numerator_ytd)
    if use_avg_denominator:
        lag_1q = _report_period_lag_frame(denominator_biz, 1)
        denom = (denominator_biz + lag_1q) / 2.0
    else:
        denom = denominator_biz
    with np.errstate(divide="ignore", invalid="ignore"):
        ratio = num_q / denom.where(denom > 0.0)
    return ratio.replace([np.inf, -np.inf], np.nan)


_WHF_COMPUTES = ("ttm", "q", "growth_yoy", "growth_q_yoy", "ttm_g_zscore", "ratio_q")

_WHF_DERIVATION_BY_COMPUTE = {
    "ttm": "TTM(Q) = YTD(Q) + Annual(prev_year) − YTD(same_Q_prev_year); Q4 直接取年报; 上游取 last-revision biz 截面",
    "q": "Q1 = YTD(Q1); Qn = YTD(Qn) − YTD(Qn−1); 上游取 last-revision biz 截面",
    "growth_yoy": "g = (TTM − TTM_lag4Q) / |TTM_lag4Q|; TTM 由 YTD 重建; inf → NaN",
    "growth_q_yoy": "g = (Q − Q_lag4Q) / |Q_lag4Q|; 单季由 YTD 差分重建; inf → NaN",
    "ttm_g_zscore": "z = (g_now − mean(g_0..g_7)) / std(g_0..g_7, ddof=1); g_i = 滞后 i 季 TTM 同比增速; 有效增速 <4 期 → NaN",
    "ratio_q": "ratio = 单季分子 / avg(分母当期, 分母上期); 分母仅取正值; inf → NaN",
}


class _WhfFactorDerivedBase(BaseMatrix):
    """WHF factor-derived 基类 (下划线开头 → 不被 registry 发现)。

    子类只声明 ``matrix_name`` (字面量) + ``transform_desc`` + ``_source_matrix`` +
    ``_compute`` (+ ratio 类 ``_denominator``); matrix_source / derivation /
    rebuild_hint / dependencies 由 ``__init_subclass__`` 推导。
    """

    matrix_class = "factor"
    source = "whf"
    author = "panyue"
    owner_code = "legacy_whf_factors_daily"
    scope = "A 股全市场"
    adjusted = "不复权"
    frequency = "PIT (MultiIndex ann_date × biz_date)"
    known_limitations = (
        "last-revision 口径 (同 biz_date 取最新 ann_date 修订)",
        "TTM 计算在缺失前期季报时输出 NaN (不做外推填充)",
        "ann_date 取上游 PIT 首次可见日 (min ann); 缺失键回退 biz_date + 4 个月",
    )
    _source_matrix: str = ""
    _compute: str = ""
    _denominator: str = ""

    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__(**kwargs)
        if cls.__name__.startswith("_") or not cls.matrix_name:
            return
        if cls._compute not in _WHF_COMPUTES or not cls._source_matrix:
            raise ValueError(
                f"{cls.__name__} 必须声明 _source_matrix + _compute∈{_WHF_COMPUTES}"
            )
        if cls._compute == "ratio_q" and not cls._denominator:
            raise ValueError(f"{cls.__name__} ratio_q 必须声明 _denominator")
        upstream = [cls._source_matrix] + ([cls._denominator] if cls._denominator else [])
        cls.matrix_source = f"factor-derived from {', '.join(upstream)}"
        cls.derivation = _WHF_DERIVATION_BY_COMPUTE[cls._compute]
        cls.rebuild_hint = f".venv/bin/python3 -m quant_core.matrix build {cls.matrix_name}"
        cls.dependencies = tuple(
            MatrixDependency(ref=name, ref_type="matrix") for name in upstream
        )

    def build(self, ctx):
        source_raw = ctx.load_matrix(self._source_matrix, keep_ann=True)
        ann_map = _recover_ann_dates(source_raw)
        source_biz = _pit_resolve_by_biz(source_raw).apply(pd.to_numeric, errors="coerce")

        if self._compute == "ttm":
            result_biz = _ttm_from_ytd(source_biz)
        elif self._compute == "q":
            result_biz = _single_q_from_ytd(source_biz)
        elif self._compute == "growth_yoy":
            result_biz = _growth_yoy(source_biz)
        elif self._compute == "growth_q_yoy":
            result_biz = _growth_q_yoy(source_biz)
        elif self._compute == "ttm_g_zscore":
            result_biz = _ttm_growth_zscore(source_biz)
        elif self._compute == "ratio_q":
            denom_raw = ctx.load_matrix(self._denominator, keep_ann=True)
            denom_biz = _pit_resolve_by_biz(denom_raw).apply(pd.to_numeric, errors="coerce")
            result_biz = _ratio_q(source_biz, denom_biz)
            # 原脚本 ann_map.update(denom): 共有键以分母 ann 覆盖分子 (非 max)
            ann_map_denom = _recover_ann_dates(denom_raw)
            ann_map = pd.concat([ann_map, ann_map_denom]).groupby(level=[0, 1]).last()
        else:  # pragma: no cover — __init_subclass__ 已挡
            raise ValueError(f"Unknown compute type: {self._compute}")

        result_biz = result_biz.dropna(how="all")
        if result_biz.empty:
            raise ValueError(f"{self.matrix_name} 派生结果为空 (上游无季度末数据)")
        pit_panel = _build_pit_multiindex(result_biz, ann_map)
        if pit_panel.empty:
            raise ValueError(f"{self.matrix_name} PIT 面板为空")
        return pit_panel


# ── TTM (5) ───────────────────────────────────────────────────────────────

class WhfNpParentTtmMatrix(_WhfFactorDerivedBase):
    matrix_name = "whf_cn_eq_stock_profit_1d_np_parent_ttm"
    transform_desc = "归母净利润 TTM (from cumulative quarterly NP_PARENT)"
    _source_matrix = _M_NP_PARENT_Q
    _compute = "ttm"


class WhfNpDeductTtmMatrix(_WhfFactorDerivedBase):
    matrix_name = "whf_cn_eq_stock_profit_1d_np_deduct_ttm"
    transform_desc = "扣非归母净利润 TTM (from cumulative quarterly NP_DEDUCT)"
    _source_matrix = _M_NP_DEDUCT
    _compute = "ttm"


class WhfOperRevenueTtmMatrix(_WhfFactorDerivedBase):
    matrix_name = "whf_cn_eq_stock_profit_1d_oper_revenue_ttm"
    transform_desc = "营业收入 TTM (from cumulative quarterly OPER_REVENUE)"
    _source_matrix = _M_OPER_REVENUE_Q
    _compute = "ttm"


class WhfOperProfitTtmMatrix(_WhfFactorDerivedBase):
    matrix_name = "whf_cn_eq_stock_profit_1d_oper_profit_ttm"
    transform_desc = "营业利润 TTM (from cumulative quarterly OPER_PROFIT)"
    _source_matrix = _M_OPER_PROFIT_Q
    _compute = "ttm"


class WhfCfoTtmMatrix(_WhfFactorDerivedBase):
    matrix_name = "whf_cn_eq_stock_profit_1d_cfo_ttm"
    transform_desc = "经营现金流 TTM (from cumulative quarterly CFO)"
    _source_matrix = _M_CFO_Q
    _compute = "ttm"


# ── 单季 (5) ──────────────────────────────────────────────────────────────

class WhfNpParentQMatrix(_WhfFactorDerivedBase):
    matrix_name = "whf_cn_eq_stock_profit_1d_np_parent_q"
    transform_desc = "归母净利润单季 (from cumulative NP_PARENT)"
    _source_matrix = _M_NP_PARENT_Q
    _compute = "q"


class WhfNpDeductQMatrix(_WhfFactorDerivedBase):
    matrix_name = "whf_cn_eq_stock_profit_1d_np_deduct_q"
    transform_desc = "扣非归母净利润单季 (from cumulative NP_DEDUCT)"
    _source_matrix = _M_NP_DEDUCT
    _compute = "q"


class WhfOperRevenueQMatrix(_WhfFactorDerivedBase):
    matrix_name = "whf_cn_eq_stock_profit_1d_oper_revenue_q"
    transform_desc = "营业收入单季 (from cumulative OPER_REVENUE)"
    _source_matrix = _M_OPER_REVENUE_Q
    _compute = "q"


class WhfOperProfitQMatrix(_WhfFactorDerivedBase):
    matrix_name = "whf_cn_eq_stock_profit_1d_oper_profit_q"
    transform_desc = "营业利润单季 (from cumulative OPER_PROFIT)"
    _source_matrix = _M_OPER_PROFIT_Q
    _compute = "q"


class WhfCfoQMatrix(_WhfFactorDerivedBase):
    matrix_name = "whf_cn_eq_stock_profit_1d_cfo_q"
    transform_desc = "经营现金流单季 (from cumulative CFO)"
    _source_matrix = _M_CFO_Q
    _compute = "q"


# ── TTM 同比 (5) ──────────────────────────────────────────────────────────

class WhfNpParentGYoyMatrix(_WhfFactorDerivedBase):
    matrix_name = "whf_cn_eq_stock_growth_1d_np_parent_g_yoy"
    transform_desc = "归母净利润 TTM 同比增速"
    _source_matrix = _M_NP_PARENT_Q
    _compute = "growth_yoy"


class WhfNpDeductGYoyMatrix(_WhfFactorDerivedBase):
    matrix_name = "whf_cn_eq_stock_growth_1d_np_deduct_g_yoy"
    transform_desc = "扣非归母净利润 TTM 同比增速"
    _source_matrix = _M_NP_DEDUCT
    _compute = "growth_yoy"


class WhfOperRevenueGYoyMatrix(_WhfFactorDerivedBase):
    matrix_name = "whf_cn_eq_stock_growth_1d_oper_revenue_g_yoy"
    transform_desc = "营业收入 TTM 同比增速"
    _source_matrix = _M_OPER_REVENUE_Q
    _compute = "growth_yoy"


class WhfOperProfitGYoyMatrix(_WhfFactorDerivedBase):
    matrix_name = "whf_cn_eq_stock_growth_1d_oper_profit_g_yoy"
    transform_desc = "营业利润 TTM 同比增速"
    _source_matrix = _M_OPER_PROFIT_Q
    _compute = "growth_yoy"


class WhfCfoGYoyMatrix(_WhfFactorDerivedBase):
    matrix_name = "whf_cn_eq_stock_growth_1d_cfo_g_yoy"
    transform_desc = "经营现金流 TTM 同比增速"
    _source_matrix = _M_CFO_Q
    _compute = "growth_yoy"


# ── 单季同比 (4) ──────────────────────────────────────────────────────────

class WhfNpParentQGYoyMatrix(_WhfFactorDerivedBase):
    matrix_name = "whf_cn_eq_stock_growth_1d_np_parent_q_g_yoy"
    transform_desc = "归母净利润单季同比增速"
    _source_matrix = _M_NP_PARENT_Q
    _compute = "growth_q_yoy"


class WhfNpDeductQGYoyMatrix(_WhfFactorDerivedBase):
    matrix_name = "whf_cn_eq_stock_growth_1d_np_deduct_q_g_yoy"
    transform_desc = "扣非归母净利润单季同比增速"
    _source_matrix = _M_NP_DEDUCT
    _compute = "growth_q_yoy"


class WhfOperRevenueQGYoyMatrix(_WhfFactorDerivedBase):
    matrix_name = "whf_cn_eq_stock_growth_1d_oper_revenue_q_g_yoy"
    transform_desc = "营业收入单季同比增速"
    _source_matrix = _M_OPER_REVENUE_Q
    _compute = "growth_q_yoy"


class WhfOperProfitQGYoyMatrix(_WhfFactorDerivedBase):
    matrix_name = "whf_cn_eq_stock_growth_1d_oper_profit_q_g_yoy"
    transform_desc = "营业利润单季同比增速"
    _source_matrix = _M_OPER_PROFIT_Q
    _compute = "growth_q_yoy"


# ── TTM 增速 Z-score (4) ─────────────────────────────────────────────────

class WhfNpParentTtmGZscoreMatrix(_WhfFactorDerivedBase):
    matrix_name = "whf_cn_eq_stock_growth_1d_np_parent_ttm_g_zscore"
    transform_desc = "归母净利润 TTM 增速 Z-score (8 季度窗口)"
    _source_matrix = _M_NP_PARENT_Q
    _compute = "ttm_g_zscore"


class WhfNpDeductTtmGZscoreMatrix(_WhfFactorDerivedBase):
    matrix_name = "whf_cn_eq_stock_growth_1d_np_deduct_ttm_g_zscore"
    transform_desc = "扣非归母净利润 TTM 增速 Z-score"
    _source_matrix = _M_NP_DEDUCT
    _compute = "ttm_g_zscore"


class WhfOperRevenueTtmGZscoreMatrix(_WhfFactorDerivedBase):
    matrix_name = "whf_cn_eq_stock_growth_1d_oper_revenue_ttm_g_zscore"
    transform_desc = "营业收入 TTM 增速 Z-score"
    _source_matrix = _M_OPER_REVENUE_Q
    _compute = "ttm_g_zscore"


class WhfOperProfitTtmGZscoreMatrix(_WhfFactorDerivedBase):
    matrix_name = "whf_cn_eq_stock_growth_1d_oper_profit_ttm_g_zscore"
    transform_desc = "营业利润 TTM 增速 Z-score"
    _source_matrix = _M_OPER_PROFIT_Q
    _compute = "ttm_g_zscore"


# ── 单季财务比率 (4) ─────────────────────────────────────────────────────

class WhfRoeQMatrix(_WhfFactorDerivedBase):
    matrix_name = "whf_cn_eq_stock_profit_1d_roe_q"
    transform_desc = "ROE_Q = 归母净利润单季 / avg(归母股东权益)"
    _source_matrix = _M_NP_PARENT_Q
    _compute = "ratio_q"
    _denominator = _M_EQUITY_PARENT


class WhfRoaQMatrix(_WhfFactorDerivedBase):
    matrix_name = "whf_cn_eq_stock_profit_1d_roa_q"
    transform_desc = "ROA_Q = 归母净利润单季 / avg(总资产)"
    _source_matrix = _M_NP_PARENT_Q
    _compute = "ratio_q"
    _denominator = _M_TOTAL_ASSETS


class WhfRoeExQMatrix(_WhfFactorDerivedBase):
    matrix_name = "whf_cn_eq_stock_profit_1d_roe_ex_q"
    transform_desc = "ROE_EX_Q = 扣非净利润单季 / avg(归母股东权益)"
    _source_matrix = _M_NP_DEDUCT
    _compute = "ratio_q"
    _denominator = _M_EQUITY_PARENT


class WhfRoaExQMatrix(_WhfFactorDerivedBase):
    matrix_name = "whf_cn_eq_stock_profit_1d_roa_ex_q"
    transform_desc = "ROA_EX_Q = 扣非净利润单季 / avg(总资产)"
    _source_matrix = _M_NP_DEDUCT
    _compute = "ratio_q"
    _denominator = _M_TOTAL_ASSETS
