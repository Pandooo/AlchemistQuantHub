"""gild A 股利润表官方 TTM PIT matrix。

2026-09-16 迁移: raw 从上一代业务宽表 ``gild_legacy/cn_eq_stock_fininfo/is/ttm``
改为原表镜像 ``PIT_IncomeStateTTM`` + ``SecuMain`` (公司轴)。字段与口径过滤
(IfMerged=1 合并报表) 与上一代一致, 代码轴的口径修正见
`matrix.gild.cn_pit_fininfo` 模块头。

产物 (OTV, ann=infopubldate, biz=enddate):
  gild_cn_eq_stock_fininfo_is_ttm_npparentcompanyowners
  gild_cn_eq_stock_fininfo_is_ttm_otherrevenue         其他收益
  gild_cn_eq_stock_fininfo_is_ttm_nonoperatingincome   营业外收入
  gild_cn_eq_stock_fininfo_is_ttm_totalprofit          利润总额
  gild_cn_eq_stock_fininfo_is_ttm_incometaxcost        所得税费用
  gild_cn_eq_stock_fininfo_is_ttm_operatingrevenue     营业收入
  gild_cn_eq_stock_fininfo_is_ttm_interestfinexp       财务费用中的利息费用

2026-11-24 追加 6 个科目, 消费方: strategy/panyue/tool/macro_style_framework 第二十轮 (产业风格的候选特征: 政府补助、所得税率、利息费用)。
"""

from __future__ import annotations

from data.matrix.gild.cn_pit_fininfo import SECU_COLS, load_pit, pivot_field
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


_BASE_COLS = ("companycode", "infopubldate", "enddate", "ifmerged", "jsid")


class _IsTtmBase(BaseMatrix):
    """共享声明 (下划线开头 → 不被 MatrixClassRegistry 发现)。"""

    source = "gild"
    author = "panyue"
    form = "OTV"
    raw_cache_dir = "gild/PIT_IncomeStateTTM"
    date_col = "infopubldate"
    unique_key = ("secucode", "enddate", "infopubldate")
    transform_desc = "filter IfMerged=1; join SecuMain by CompanyCode; OTV dual index PIT: ann=infopubldate, biz=enddate"
    scope = "A 股全市场 (沪深主板/创业板/科创板 + 北交所 + CDR)"
    adjusted = "不复权"
    frequency = "1q"
    _FIELD = ""
    _LIMITS = (
        "聚源利润表官方 TTM PIT; 值为**滚动十二个月**, 单位元; 口径 IfMerged=1 (合并报表)。",
        "TTM 表没有 IfAdjusted 维度 —— 与累计表 (bs/pit) 不同, 不区分调整前后。",
    )

    def build(self, ctx):
        pit_dep, secu_dep = self.dependencies
        df = load_pit(ctx, pit_dep, secu_dep, (self._FIELD,), require_adjusted=False)
        return pivot_field(df, self._FIELD)


class GildCnEqStockFininfoIsTtmOtherrevenueMatrix(_IsTtmBase):
    matrix_name = "gild_cn_eq_stock_fininfo_is_ttm_otherrevenue"
    _FIELD = "otherrevenue"
    matrix_source = "gild.PIT_IncomeStateTTM.otherrevenue + SecuMain (公司轴)"
    known_limitations = _IsTtmBase._LIMITS + ("otherrevenue = 其他收益 (2017 年起单列, 与日常经营相关的政府补助记在这里)。未发生时原表多为空值而非 0, 消费端按「有当期报表而该科目为空」视为 0。",)
    fields_spec = {"date_col": "infopubldate", "ann_date_col": "infopubldate", "biz_date_col": "enddate",
                   "symbol_col": "secucode", "field": "otherrevenue"}  # noqa: RUF012
    dependencies = (
        MatrixDependency(ref=_PIT, ref_type="raw", fields=_BASE_COLS + ("otherrevenue",)),
        MatrixDependency(ref=_SECU, ref_type="raw", fields=SECU_COLS),
    )


class GildCnEqStockFininfoIsTtmNonoperatingincomeMatrix(_IsTtmBase):
    matrix_name = "gild_cn_eq_stock_fininfo_is_ttm_nonoperatingincome"
    _FIELD = "nonoperatingincome"
    matrix_source = "gild.PIT_IncomeStateTTM.nonoperatingincome + SecuMain (公司轴)"
    known_limitations = _IsTtmBase._LIMITS + ("nonoperatingincome = 营业外收入 (2017 年以前政府补助主要记在这里)。未发生时原表多为空值而非 0, 消费端按「有当期报表而该科目为空」视为 0。",)
    fields_spec = {"date_col": "infopubldate", "ann_date_col": "infopubldate", "biz_date_col": "enddate",
                   "symbol_col": "secucode", "field": "nonoperatingincome"}  # noqa: RUF012
    dependencies = (
        MatrixDependency(ref=_PIT, ref_type="raw", fields=_BASE_COLS + ("nonoperatingincome",)),
        MatrixDependency(ref=_SECU, ref_type="raw", fields=SECU_COLS),
    )


class GildCnEqStockFininfoIsTtmTotalprofitMatrix(_IsTtmBase):
    matrix_name = "gild_cn_eq_stock_fininfo_is_ttm_totalprofit"
    _FIELD = "totalprofit"
    matrix_source = "gild.PIT_IncomeStateTTM.totalprofit + SecuMain (公司轴)"
    known_limitations = _IsTtmBase._LIMITS + ("totalprofit = 利润总额。",)
    fields_spec = {"date_col": "infopubldate", "ann_date_col": "infopubldate", "biz_date_col": "enddate",
                   "symbol_col": "secucode", "field": "totalprofit"}  # noqa: RUF012
    dependencies = (
        MatrixDependency(ref=_PIT, ref_type="raw", fields=_BASE_COLS + ("totalprofit",)),
        MatrixDependency(ref=_SECU, ref_type="raw", fields=SECU_COLS),
    )


class GildCnEqStockFininfoIsTtmIncometaxcostMatrix(_IsTtmBase):
    matrix_name = "gild_cn_eq_stock_fininfo_is_ttm_incometaxcost"
    _FIELD = "incometaxcost"
    matrix_source = "gild.PIT_IncomeStateTTM.incometaxcost + SecuMain (公司轴)"
    known_limitations = _IsTtmBase._LIMITS + ("incometaxcost = 所得税费用。",)
    fields_spec = {"date_col": "infopubldate", "ann_date_col": "infopubldate", "biz_date_col": "enddate",
                   "symbol_col": "secucode", "field": "incometaxcost"}  # noqa: RUF012
    dependencies = (
        MatrixDependency(ref=_PIT, ref_type="raw", fields=_BASE_COLS + ("incometaxcost",)),
        MatrixDependency(ref=_SECU, ref_type="raw", fields=SECU_COLS),
    )


class GildCnEqStockFininfoIsTtmOperatingrevenueMatrix(_IsTtmBase):
    matrix_name = "gild_cn_eq_stock_fininfo_is_ttm_operatingrevenue"
    _FIELD = "operatingrevenue"
    matrix_source = "gild.PIT_IncomeStateTTM.operatingrevenue + SecuMain (公司轴)"
    known_limitations = _IsTtmBase._LIMITS + ("operatingrevenue = 营业收入。",)
    fields_spec = {"date_col": "infopubldate", "ann_date_col": "infopubldate", "biz_date_col": "enddate",
                   "symbol_col": "secucode", "field": "operatingrevenue"}  # noqa: RUF012
    dependencies = (
        MatrixDependency(ref=_PIT, ref_type="raw", fields=_BASE_COLS + ("operatingrevenue",)),
        MatrixDependency(ref=_SECU, ref_type="raw", fields=SECU_COLS),
    )


class GildCnEqStockFininfoIsTtmInterestfinexpMatrix(_IsTtmBase):
    matrix_name = "gild_cn_eq_stock_fininfo_is_ttm_interestfinexp"
    _FIELD = "interestfinexp"
    matrix_source = "gild.PIT_IncomeStateTTM.interestfinexp + SecuMain (公司轴)"
    known_limitations = _IsTtmBase._LIMITS + ("interestfinexp = 财务费用中的利息费用 (2018 年起单列)。",)
    fields_spec = {"date_col": "infopubldate", "ann_date_col": "infopubldate", "biz_date_col": "enddate",
                   "symbol_col": "secucode", "field": "interestfinexp"}  # noqa: RUF012
    dependencies = (
        MatrixDependency(ref=_PIT, ref_type="raw", fields=_BASE_COLS + ("interestfinexp",)),
        MatrixDependency(ref=_SECU, ref_type="raw", fields=SECU_COLS),
    )
