"""gild 公司供应商与客户 → 前五大客户 / 前五大供应商占比 (PIT)。

2026-11-23 新增, 消费方: strategy/panyue/tool/macro_style_framework (「国家制造」风格的上下游话语权候选特征)。

产物 (OTV, ann=infopubldate, biz=enddate):
  gild_cn_eq_stock_suppcust_pit_top5_customer_ratio   前五大客户销售额占比 (%)
  gild_cn_eq_stock_suppcust_pit_top5_supplier_ratio   前五大供应商采购额占比 (%)
"""

from __future__ import annotations

import pandas as pd

from data.matrix.gild.cn_identity import a_share_company_map
from data.matrix.gild.cn_pit_fininfo import ORDER_COL, SECU_COLS, pivot_field
from quant_core.matrix import BaseMatrix, MatrixDependency

_RAW = ".data/raw/gild/LC_SuppCustDetail"
_SECU = ".data/raw/gild/SecuMain"
_RAW_COLS = ("companycode", "enddate", "infopubldate", "relationtype", "serialnumber", "relatedpartyname", "ratio", "jsid")
#: 关系类型 4 = 客户, 6 = 供应商; 序号 999 = 前五大合计 (990 为其中的关联方交易, 不用)
_CUSTOMER, _SUPPLIER, _TOTAL = 4, 6, 999


class GildCnEqStockSuppcustPitTop5CustomerRatioMatrix(BaseMatrix):
    matrix_name = "gild_cn_eq_stock_suppcust_pit_top5_customer_ratio"
    source = "gild"
    author = "panyue"
    form = "OTV"
    raw_cache_dir = "gild/LC_SuppCustDetail"
    date_col = "infopubldate"
    unique_key = ("secucode", "enddate", "infopubldate")
    matrix_source = "gild.LC_SuppCustDetail (RelationType=4 客户, SerialNumber=999 前五大合计).Ratio + SecuMain (公司轴)"
    transform_desc = "filter RelationType=4 & SerialNumber=999 & 名称含「前5大」或「前五大」; value = Ratio (%); join SecuMain by CompanyCode; OTV dual index PIT: ann=infopubldate, biz=enddate"
    scope = "A 股全市场 (沪深主板/创业板/科创板 + 北交所 + CDR); 年度报告与招股书披露"
    adjusted = "不复权"
    frequency = "1y"
    known_limitations = (
        "只取「前五大合计」一行; 披露的是前十大合计的少数公司不入表。",
        "2015 年之前覆盖较少。",
        "集中度高既可能是依赖大客户 (话语权弱), 也可能是直销大客户的经营模式, 方向须由消费端结合行业判断。",
    )
    fields_spec = {"date_col": "infopubldate", "ann_date_col": "infopubldate", "biz_date_col": "enddate",
                   "symbol_col": "secucode", "field": "top5_customer_ratio"}  # noqa: RUF012
    dependencies = (
        MatrixDependency(ref=_RAW, ref_type="raw", fields=_RAW_COLS),
        MatrixDependency(ref=_SECU, ref_type="raw", fields=SECU_COLS),
    )
    _relation = _CUSTOMER
    _field = "top5_customer_ratio"

    def build(self, ctx):
        raw_dep, secu_dep = self.dependencies
        raw = ctx.load_raw(raw_dep, loader={"select_columns": list(raw_dep.fields)})
        secu = ctx.load_raw(secu_dep, loader={"select_columns": list(SECU_COLS)})
        name = raw["relatedpartyname"].astype(str)
        df = raw[(raw["relationtype"] == self._relation) & (raw["serialnumber"] == _TOTAL) & (name.str.contains("前5大") | name.str.contains("前五大"))].copy()
        df[ORDER_COL] = pd.to_numeric(df[ORDER_COL], errors="coerce")
        df["infopubldate"] = pd.to_datetime(df["infopubldate"], errors="coerce").dt.normalize()
        df["enddate"] = pd.to_datetime(df["enddate"], errors="coerce").dt.normalize()
        df[self._field] = pd.to_numeric(df["ratio"], errors="coerce").clip(0, 100)
        codes = a_share_company_map(secu).rename("secucode").reset_index()
        df = df.merge(codes, on="companycode", how="inner").dropna(subset=["secucode", "infopubldate", "enddate"])
        df = df[df["infopubldate"] >= df["enddate"]]
        return pivot_field(df, self._field)


class GildCnEqStockSuppcustPitTop5SupplierRatioMatrix(GildCnEqStockSuppcustPitTop5CustomerRatioMatrix):
    matrix_name = "gild_cn_eq_stock_suppcust_pit_top5_supplier_ratio"
    matrix_source = "gild.LC_SuppCustDetail (RelationType=6 供应商, SerialNumber=999 前五大合计).Ratio + SecuMain (公司轴)"
    transform_desc = "filter RelationType=6 & SerialNumber=999 & 名称含「前5大」或「前五大」; value = Ratio (%); join SecuMain by CompanyCode; OTV dual index PIT: ann=infopubldate, biz=enddate"
    fields_spec = {"date_col": "infopubldate", "ann_date_col": "infopubldate", "biz_date_col": "enddate",
                   "symbol_col": "secucode", "field": "top5_supplier_ratio"}  # noqa: RUF012
    _relation = _SUPPLIER
    _field = "top5_supplier_ratio"
