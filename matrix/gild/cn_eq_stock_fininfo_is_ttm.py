"""gild A 股利润表官方 TTM PIT matrix。

2026-09-16 迁移: raw 从上一代业务宽表 ``gild_legacy/cn_eq_stock_fininfo/is/ttm``
改为原表镜像 ``PIT_IncomeStateTTM`` + ``SecuMain`` (公司轴)。字段与口径过滤
(IfMerged=1 合并报表) 与上一代一致, 代码轴的口径修正见
`matrix.gild.cn_pit_fininfo` 模块头。

产物 (OTV, ann=infopubldate, biz=enddate):
  gild_cn_eq_stock_fininfo_is_ttm_npparentcompanyowners
"""

from __future__ import annotations

from matrix.gild.cn_pit_fininfo import SECU_COLS, load_pit, pivot_field
from quant_core.matrix import BaseMatrix, MatrixDependency

_PIT = ".data/raw/gild/PIT_IncomeStateTTM"
_SECU = ".data/raw/gild/SecuMain"
_FIELD = "npparentcompanyowners"
_PIT_COLS = ("companycode", "infopubldate", "enddate", "ifmerged", "jsid", _FIELD)


class GildCnEqStockFininfoIsTtmNpparentcompanyownersMatrix(BaseMatrix):
    matrix_name = "gild_cn_eq_stock_fininfo_is_ttm_npparentcompanyowners"
    source = "gild"
    author = "panyue"
    form = "OTV"
    raw_cache_dir = "gild/PIT_IncomeStateTTM"
    date_col = "infopubldate"
    unique_key = ("secucode", "enddate", "infopubldate")
    matrix_source = "gild.PIT_IncomeStateTTM.NPParentCompanyOwners + SecuMain (公司轴)"
    transform_desc = (
        "filter IfMerged=1; join SecuMain by CompanyCode; "
        "OTV dual index PIT: ann=infopubldate, biz=enddate"
    )
    scope = "A 股全市场 (沪深主板/创业板/科创板 + 北交所 + CDR)"
    adjusted = "不复权"
    frequency = "1q"
    known_limitations = (
        "聚源利润表官方 TTM PIT; 口径 IfMerged=1 (合并报表)。",
        "TTM 表没有 IfAdjusted 维度 —— 与累计表 (bs/pit) 不同, 不区分调整前后。",
        "★ 2026-09-16 起代码轴含北交所与科创板 CDR, 且换码公司的新旧代码都能取到。",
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
        df = load_pit(ctx, pit_dep, secu_dep, (_FIELD,), require_adjusted=False)
        return pivot_field(df, _FIELD)
