"""WHF 复现管线专属口径 matrix (owner: LEGACY_WHF_FACTORS_DAILY)。

治理裁决 (2026-07-02, 双版本共存): wind_cn_eq_stock_profitnotice_pit_netprofitmin
于 2026-06-25 契约化重建后为"忠实 raw"新口径 (直取 netprofitmin, 无回填/过滤);
WHF 因子链依赖的旧口径 (NVL(min,max) 回填 + ann-biz>=-90d 过滤) 以 whf_ 前缀
另立本 matrix, 供 finnoticeexpress 组合链与 legacy WHF NoticeNPMin 因子消费。

考证源 (逻辑真搬, 不 import 原脚本):
``factor/panyue/legacy_whf_factors_daily/exploration/build_wind_pit_matrices.py``
``build_notice_matrices()`` 的 netprofitmin 段 (2026-06-09 现存组合产物的原始配方)。
"""

from __future__ import annotations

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
