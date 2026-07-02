"""wind 公募基金股票持仓 matrix (raw_state, OOTV 长表, 非 pivot)。

class-base 迁移自 ``data/pipeline/sources/wind/cn_fund_stock_portfolio/
build_portfolio_long_matrix.py``: frame 生成逻辑保留在 ``build()``, 元信息上收为
类属性, 落盘统一委托 ``MatrixBuilder.build_base_frame`` (收编原脚本手工 md_meta)。

产物 (matrix_class=raw_state, index=MultiIndex(ann_date, biz_date, fund_code,
stock_code) 全量持仓披露长表, 消费端自过滤):
- wind_cn_fund_stock_portfolio_ootv_long ← raw cn_fund_stock_portfolio
  (Wind ChinaMutualFundStockPortfolio)
"""

from __future__ import annotations

import pandas as pd

from quant_core.matrix import BaseMatrix, MatrixDependency

RAW_FIELDS: tuple[str, ...] = (
    "wind_code",
    "f_prt_enddate",
    "crncy_code",
    "s_info_stockwindcode",
    "f_prt_stkvalue",
    "f_prt_stkquantity",
    "f_prt_stkvaluetonav",
    "f_prt_posstkvalue",
    "f_prt_posstkquantity",
    "f_prt_posstktonav",
    "f_prt_passtkevalue",
    "f_prt_passtkquantity",
    "f_prt_passtktonav",
    "ann_date",
    "stock_per",
    "float_shr_per",
    "numb_np_os",
    "avrg_clsprice_npos",
)

NUMERIC_FIELDS: tuple[str, ...] = (
    "f_prt_stkvalue",
    "f_prt_stkquantity",
    "f_prt_stkvaluetonav",
    "f_prt_posstkvalue",
    "f_prt_posstkquantity",
    "f_prt_posstktonav",
    "f_prt_passtkevalue",
    "f_prt_passtkquantity",
    "f_prt_passtktonav",
    "stock_per",
    "float_shr_per",
    "numb_np_os",
    "avrg_clsprice_npos",
)


class FundStockPortfolioOotvLongMatrix(BaseMatrix):
    matrix_name = "wind_cn_fund_stock_portfolio_ootv_long"
    matrix_class = "raw_state"
    source = "wind"
    author = "panyue"
    matrix_source = "wind.cn_fund_stock_portfolio — ChinaMutualFundStockPortfolio"
    transform_desc = (
        "OOTV-long: all raw rows retained; index=MultiIndex("
        "ann_date=ann_date, biz_date=f_prt_enddate, fund_code=wind_code, "
        "stock_code=s_info_stockwindcode); columns keep Wind raw value fields"
    )
    scope = "Wind 公募基金 x A 股股票全量持仓披露"
    adjusted = "不复权"
    frequency = "quarterly/semiannual disclosure OOTV-long"
    known_limitations = (
        "长表型 matrix，不适合 MatrixAdapter.get_matrix 的普通宽表读取路径",
        "ann_date 是 PIT 可见日, biz_date 是持仓报告期",
        "未披露股票不能在 matrix 层解释为 0；消费侧自行处理持仓缺失语义",
        "主动权益基金池、重复基金治理和显著调仓阈值均不在本基础 matrix 中实现",
    )
    same_type_diff_source = (
        {
            "path": ".data/matrix/gild_cn_fund_portfolio_detail_ootv_long.parquet",
            "diff_desc": "Gild 基金持仓明细长表, 供应商口径和季度覆盖不同",
        },
    )
    same_source_other = (
        {
            "path": ".data/matrix/wind_cn_eq_stock_valinfo_1d_s_dq_mv.parquet",
            "diff_desc": "Wind 股票估值总市值字段, 可用于 TEAM stock hotness 市值占比",
        },
    )
    dependencies = (
        MatrixDependency(
            ref=".data/raw/wind/cn_fund_stock_portfolio",
            ref_type="raw",
            fields=RAW_FIELDS,
        ),
    )

    def build(self, ctx):
        # 与原脚本 _load_raw 同口径: 按 RAW_FIELDS 裁列读全部年度分区
        df = ctx.load_raw(self.dependencies[0], loader={"select_columns": list(RAW_FIELDS)})
        df["ann_date"] = pd.to_datetime(df["ann_date"], errors="coerce").dt.normalize()
        df["f_prt_enddate"] = pd.to_datetime(df["f_prt_enddate"], errors="coerce").dt.normalize()
        df["wind_code"] = df["wind_code"].astype(str).str.upper()
        df["s_info_stockwindcode"] = df["s_info_stockwindcode"].astype(str).str.upper()
        for field in NUMERIC_FIELDS:
            df[field] = pd.to_numeric(df[field], errors="coerce")
        df = df.dropna(subset=["ann_date", "f_prt_enddate", "wind_code", "s_info_stockwindcode"])
        df = df.sort_values(["ann_date", "f_prt_enddate", "wind_code", "s_info_stockwindcode"])

        out = df.rename(
            columns={
                "f_prt_enddate": "biz_date",
                "wind_code": "fund_code",
                "s_info_stockwindcode": "stock_code",
            }
        )
        out.index = pd.MultiIndex.from_arrays(
            [
                out.pop("ann_date"),
                out.pop("biz_date"),
                out.pop("fund_code"),
                out.pop("stock_code"),
            ],
            names=["ann_date", "biz_date", "fund_code", "stock_code"],
        )
        return out.sort_index()
