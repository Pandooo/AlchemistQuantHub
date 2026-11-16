"""gild A 股资产负债表 PIT matrix。

2026-09-16 迁移: raw 从上一代业务宽表 ``gild_legacy/cn_eq_stock_fininfo/bs/pit``
改为原表镜像 ``PIT_BalanceSheet`` + ``SecuMain`` (公司轴)。字段与口径过滤
(IfMerged=1 合并报表 / IfAdjusted=2 原始公告) 与上一代一致, 代码轴的口径修正
见 `matrix.gild.cn_pit_fininfo` 模块头。

产物 (OTV, ann=infopubldate, biz=enddate):
  gild_cn_eq_stock_fininfo_bs_pit_sewithoutmi
"""

from __future__ import annotations

from matrix.gild.cn_pit_fininfo import SECU_COLS, load_pit, pivot_field
from quant_core.matrix import BaseMatrix, MatrixDependency

_PIT = ".data/raw/gild/PIT_BalanceSheet"
_SECU = ".data/raw/gild/SecuMain"
_FIELD = "sewithoutmi"
_PIT_COLS = ("companycode", "infopubldate", "enddate", "ifmerged", "ifadjusted", "jsid", _FIELD)


class GildCnEqStockFininfoBsPitSewithoutmiMatrix(BaseMatrix):
    matrix_name = "gild_cn_eq_stock_fininfo_bs_pit_sewithoutmi"
    source = "gild"
    author = "panyue"
    form = "OTV"
    raw_cache_dir = "gild/PIT_BalanceSheet"
    date_col = "infopubldate"
    unique_key = ("secucode", "enddate", "infopubldate")
    matrix_source = "gild.PIT_BalanceSheet.SEWithoutMI + SecuMain (公司轴)"
    transform_desc = (
        "filter IfMerged=1 & IfAdjusted=2; join SecuMain by CompanyCode; "
        "OTV dual index PIT: ann=infopubldate, biz=enddate"
    )
    scope = "A 股全市场 (沪深主板/创业板/科创板 + 北交所 + CDR)"
    adjusted = "不复权"
    frequency = "1q"
    known_limitations = (
        "聚源资产负债表 PIT; SEWithoutMI = 归属母公司股东权益 (不含少数股东权益)。",
        "口径 IfMerged=1 (合并报表) + IfAdjusted=2 (原始公告, 未追溯调整)。",
        "★ 2026-09-16 起代码轴含北交所与科创板 CDR, 且换码公司的新旧代码都能取到 "
        "(上一代每个 CompanyCode 只落一个 SecuCode, 换码后的新代码取不到财务数据)。",
    )
    fields_spec = {
        "date_col": "infopubldate",
        "ann_date_col": "infopubldate",
        "biz_date_col": "enddate",
        "symbol_col": "secucode",
        "field": _FIELD,
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(ref=_PIT, ref_type="raw", fields=_PIT_COLS),
        MatrixDependency(ref=_SECU, ref_type="raw", fields=SECU_COLS),
    )

    def build(self, ctx):
        pit_dep, secu_dep = self.dependencies
        df = load_pit(ctx, pit_dep, secu_dep, (_FIELD,), require_adjusted=True)
        return pivot_field(df, _FIELD)
