"""gild 公司主营业务构成 (按地区) → 境外收入占比 (PIT)。

2026-11-23 新增, 消费方: strategy/panyue/tool/macro_style_framework (检验「出口」在市场里的位置: 是否构成一种风格)。

产物 (OTV, ann=infopubldate, biz=enddate):
  gild_cn_eq_stock_mainoper_pit_overseas_income_share   境外收入 ÷ (境内收入 + 境外收入), 0–1
  gild_cn_eq_stock_mainoper_pit_overseas_income_annualized   境外收入 (元, 半年报 ×2 折成全年)
  gild_cn_eq_stock_mainoper_pit_overseas_margin_gap     境外毛利率 − 境内毛利率 (两边都披露了成本时)
"""

from __future__ import annotations

import pandas as pd

from data.matrix.gild.cn_identity import a_share_company_map
from data.matrix.gild.cn_pit_fininfo import ORDER_COL, SECU_COLS, pivot_field
from quant_core.matrix import BaseMatrix, MatrixDependency

_RAW = ".data/raw/gild/LC_MainOperIncome"
_SECU = ".data/raw/gild/SecuMain"
_RAW_COLS = ("companycode", "enddate", "infopubldate", "classification", "regionandbusiness", "mainoperincome", "mainopercost", "jsid")
#: 分类方式 30 = 按地区
_BY_REGION = 30
#: 地区与业务性质: 11 境内; 12 港澳台; 13 境外 (含各大洲); 33 外销 / 出口。19 其他地区、59 特别调整、99 合计、空 (下级明细) 不计入
_DOMESTIC, _OVERSEAS = (11,), (12, 13, 33)
_FIELD = "overseas_income_share"


class GildCnEqStockMainoperPitOverseasIncomeShareMatrix(BaseMatrix):
    matrix_name = "gild_cn_eq_stock_mainoper_pit_overseas_income_share"
    source = "gild"
    author = "panyue"
    form = "OTV"
    raw_cache_dir = "gild/LC_MainOperIncome"
    date_col = "infopubldate"
    unique_key = ("secucode", "enddate", "infopubldate")
    matrix_source = "gild.LC_MainOperIncome (Classification=30 按地区).MainOperIncome + SecuMain (公司轴)"
    transform_desc = (
        "filter Classification=30 (按地区); 按 (公司, 报告期, 公告日) 汇总: 境外 = RegionAndBusiness ∈ {12 港澳台, 13 境外, 33 外销/出口} 的主营业务收入, "
        "境内 = RegionAndBusiness=11; value = 境外 ÷ (境内 + 境外); join SecuMain by CompanyCode; OTV dual index PIT: ann=infopubldate, biz=enddate"
    )
    scope = "A 股全市场 (沪深主板/创业板/科创板 + 北交所 + CDR); 披露了按地区分类的主营构成的公司"
    adjusted = "不复权"
    frequency = "半年 (年度报告与半年度报告; 另含招股与审计报告)"
    known_limitations = (
        "只有披露了「按地区」主营构成的公司有值; 未披露地区构成的公司为空, 不代表没有境外收入。",
        "只披露境内各大区而无境外项的公司, 值为 0。",
        "「其他地区」(19)、特别调整 (59) 与未标注地区性质的下级明细不计入分子分母; 少数公司把境外收入归在这些项里会被低估。",
        "境外收入含在境外设厂的本地销售, 不等同于海关口径的出口。",
    )
    fields_spec = {"date_col": "infopubldate", "ann_date_col": "infopubldate", "biz_date_col": "enddate",
                   "symbol_col": "secucode", "field": _FIELD}  # noqa: RUF012
    dependencies = (
        MatrixDependency(ref=_RAW, ref_type="raw", fields=_RAW_COLS),
        MatrixDependency(ref=_SECU, ref_type="raw", fields=SECU_COLS),
    )

    def build(self, ctx):
        raw_dep, secu_dep = self.dependencies
        raw = ctx.load_raw(raw_dep, loader={"select_columns": list(raw_dep.fields)})
        secu = ctx.load_raw(secu_dep, loader={"select_columns": list(SECU_COLS)})
        df = raw[(raw["classification"] == _BY_REGION) & raw["regionandbusiness"].isin(_DOMESTIC + _OVERSEAS)].copy()
        df["infopubldate"] = pd.to_datetime(df["infopubldate"], errors="coerce").dt.normalize()
        df["enddate"] = pd.to_datetime(df["enddate"], errors="coerce").dt.normalize()
        df["inc"] = pd.to_numeric(df["mainoperincome"], errors="coerce").clip(lower=0)
        df["ovs"] = df["inc"].where(df["regionandbusiness"].isin(_OVERSEAS), 0.0)
        df[ORDER_COL] = pd.to_numeric(df[ORDER_COL], errors="coerce")
        g = df.groupby(["companycode", "enddate", "infopubldate"], as_index=False).agg(inc=("inc", "sum"), ovs=("ovs", "sum"), **{ORDER_COL: (ORDER_COL, "max")})
        g = g[g["inc"] > 0]
        g[_FIELD] = g["ovs"] / g["inc"]
        codes = a_share_company_map(secu).rename("secucode").reset_index()
        g = g.merge(codes, on="companycode", how="inner").dropna(subset=["secucode", "infopubldate", "enddate"])
        g = g[g["infopubldate"] >= g["enddate"]]
        return pivot_field(g, _FIELD)


def _region_frame(ctx, deps):
    """按 (公司, 报告期, 公告日) 汇总境内 / 境外的收入与成本。"""
    raw_dep, secu_dep = deps
    raw = ctx.load_raw(raw_dep, loader={"select_columns": list(raw_dep.fields)})
    secu = ctx.load_raw(secu_dep, loader={"select_columns": list(SECU_COLS)})
    df = raw[(raw["classification"] == _BY_REGION) & raw["regionandbusiness"].isin(_DOMESTIC + _OVERSEAS)].copy()
    df["infopubldate"] = pd.to_datetime(df["infopubldate"], errors="coerce").dt.normalize()
    df["enddate"] = pd.to_datetime(df["enddate"], errors="coerce").dt.normalize()
    df["inc"] = pd.to_numeric(df["mainoperincome"], errors="coerce").clip(lower=0)
    df["cost"] = pd.to_numeric(df["mainopercost"], errors="coerce")
    ovs = df["regionandbusiness"].isin(_OVERSEAS)
    df["o_inc"], df["d_inc"] = df["inc"].where(ovs, 0.0), df["inc"].where(~ovs, 0.0)
    has = df["cost"].notna() & (df["inc"] > 0)                     # 毛利率只用同时披露了收入与成本的行
    df["o_inc_c"], df["o_cost"] = df["inc"].where(ovs & has, 0.0), df["cost"].where(ovs & has, 0.0)
    df["d_inc_c"], df["d_cost"] = df["inc"].where(~ovs & has, 0.0), df["cost"].where(~ovs & has, 0.0)
    df[ORDER_COL] = pd.to_numeric(df[ORDER_COL], errors="coerce")
    g = df.groupby(["companycode", "enddate", "infopubldate"], as_index=False).agg(
        o_inc=("o_inc", "sum"), d_inc=("d_inc", "sum"), o_inc_c=("o_inc_c", "sum"), o_cost=("o_cost", "sum"), d_inc_c=("d_inc_c", "sum"), d_cost=("d_cost", "sum"),
        **{ORDER_COL: (ORDER_COL, "max")})
    codes = a_share_company_map(secu).rename("secucode").reset_index()
    g = g.merge(codes, on="companycode", how="inner").dropna(subset=["secucode", "infopubldate", "enddate"])
    return g[g["infopubldate"] >= g["enddate"]]


class GildCnEqStockMainoperPitOverseasIncomeAnnualizedMatrix(GildCnEqStockMainoperPitOverseasIncomeShareMatrix):
    matrix_name = "gild_cn_eq_stock_mainoper_pit_overseas_income_annualized"
    matrix_source = "gild.LC_MainOperIncome (Classification=30 按地区).MainOperIncome + SecuMain (公司轴)"
    transform_desc = (
        "filter Classification=30; 境外 = RegionAndBusiness ∈ {12, 13, 33} 的主营业务收入之和 (元); 报告期在 6 月的 ×2、3 月的 ×4、9 月的 ×4/3 折成全年; "
        "join SecuMain by CompanyCode; OTV dual index PIT: ann=infopubldate, biz=enddate"
    )
    known_limitations = (
        "只有披露了「按地区」主营构成的公司有值; 只披露境内的公司为 0。",
        "年化用简单倍数, 不处理季节性。",
        "境外收入含在境外设厂的本地销售, 不等同于海关口径的出口。",
    )
    fields_spec = {"date_col": "infopubldate", "ann_date_col": "infopubldate", "biz_date_col": "enddate",
                   "symbol_col": "secucode", "field": "overseas_income_annualized"}  # noqa: RUF012

    def build(self, ctx):
        g = _region_frame(ctx, self.dependencies)
        g = g[(g["o_inc"] + g["d_inc"]) > 0].copy()
        mult = g["enddate"].dt.month.map({3: 4.0, 6: 2.0, 9: 4.0 / 3.0, 12: 1.0}).fillna(1.0)
        g["overseas_income_annualized"] = g["o_inc"] * mult
        return pivot_field(g, "overseas_income_annualized")


class GildCnEqStockMainoperPitOverseasMarginGapMatrix(GildCnEqStockMainoperPitOverseasIncomeShareMatrix):
    matrix_name = "gild_cn_eq_stock_mainoper_pit_overseas_margin_gap"
    matrix_source = "gild.LC_MainOperIncome (Classification=30 按地区).MainOperIncome / MainOperCost + SecuMain (公司轴)"
    transform_desc = (
        "filter Classification=30; 境外毛利率 = 1 − 境外成本 ÷ 境外收入, 境内同理 (只用同时披露收入与成本的行); value = 境外毛利率 − 境内毛利率; "
        "join SecuMain by CompanyCode; OTV dual index PIT: ann=infopubldate, biz=enddate"
    )
    known_limitations = (
        "只有境内、境外两边都披露了分地区成本的公司有值 (约占披露地区构成公司的六到八成)。",
        "分地区成本的归集口径各公司不一, 极端值由消费端处理。",
    )
    fields_spec = {"date_col": "infopubldate", "ann_date_col": "infopubldate", "biz_date_col": "enddate",
                   "symbol_col": "secucode", "field": "overseas_margin_gap"}  # noqa: RUF012

    def build(self, ctx):
        g = _region_frame(ctx, self.dependencies)
        g = g[(g["o_inc_c"] > 0) & (g["d_inc_c"] > 0)].copy()
        g["overseas_margin_gap"] = ((1 - g["o_cost"] / g["o_inc_c"]) - (1 - g["d_cost"] / g["d_inc_c"])).clip(-1, 1)
        return pivot_field(g, "overseas_margin_gap")
