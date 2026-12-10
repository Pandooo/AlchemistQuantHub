"""ricequant A 股员工人数 → 员工总数 (PIT)。

2026-11-23 新增, 消费方: strategy/panyue/tool/macro_style_framework (「国家制造」风格的制造能力候选特征: 用工体量、人均创收)。

产物 (OTV, ann=date 公告日, biz=end_date 报告期末):
  ricequant_cn_eq_stock_staff_pit_staff_count   员工总数 (人)
"""

from __future__ import annotations

import pandas as pd

from data.matrix.gild.cn_pit_fininfo import ORDER_COL, pivot_field
from quant_core.matrix import BaseMatrix, MatrixDependency

_RAW = ".data/raw/ricequant/cn_cs_staff_count"
_RAW_COLS = ("secu_code", "date", "end_date", "staff_count", "rice_create_tm")


class RicequantCnEqStockStaffPitStaffCountMatrix(BaseMatrix):
    matrix_name = "ricequant_cn_eq_stock_staff_pit_staff_count"
    source = "ricequant"
    author = "panyue"
    form = "OTV"
    raw_cache_dir = "ricequant/cn_cs_staff_count"
    date_col = "date"
    unique_key = ("secu_code", "end_date", "date")
    matrix_source = "ricequant.cn_cs_staff_count - staff_count"
    transform_desc = "value = staff_count (员工总数); OTV dual index PIT: ann=date (公告日), biz=end_date (报告期末); 同一键多条时取入库时间最新的一条"
    scope = "A 股全市场"
    adjusted = "不复权"
    frequency = "半年 (年度报告与半年度报告)"
    known_limitations = ("员工总数口径由各公司披露 (是否含子公司、劳务派遣不一)。", "半年度报告披露员工人数的公司较少, 多数公司一年一条。")
    fields_spec = {"date_col": "date", "ann_date_col": "date", "biz_date_col": "end_date", "symbol_col": "secu_code", "field": "staff_count"}  # noqa: RUF012
    dependencies = (MatrixDependency(ref=_RAW, ref_type="raw", fields=_RAW_COLS),)

    def build(self, ctx):
        (dep,) = self.dependencies
        raw = ctx.load_raw(dep, loader={"select_columns": list(dep.fields)})
        df = raw.rename(columns={"secu_code": "secucode", "date": "infopubldate", "end_date": "enddate", "rice_create_tm": ORDER_COL}).copy()
        df["infopubldate"] = pd.to_datetime(df["infopubldate"], errors="coerce").dt.normalize()
        df["enddate"] = pd.to_datetime(df["enddate"], errors="coerce").dt.normalize()
        df[ORDER_COL] = pd.to_numeric(df[ORDER_COL], errors="coerce").fillna(0)
        df["staff_count"] = pd.to_numeric(df["staff_count"], errors="coerce")
        df = df[(df["staff_count"] > 0) & (df["infopubldate"] >= df["enddate"])].dropna(subset=["secucode", "infopubldate", "enddate"])
        return pivot_field(df, "staff_count")
