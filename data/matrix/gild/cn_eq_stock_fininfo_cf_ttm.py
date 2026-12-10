"""gild A 股现金流量表官方 TTM PIT matrix (滚动十二个月)。

2026-11-24 新增, 消费方: strategy/panyue/tool/macro_style_framework 第二十轮 (产业风格的候选特征:
税费返还、税负、新增借款、发债融资、股权融资)。取数与口径过滤 (IfMerged=1 合并报表) 沿用 `matrix.gild.cn_pit_fininfo`;
与利润表 TTM 一样不按 IfAdjusted 过滤。累计口径的同名科目见 `cn_eq_stock_fininfo_cf_pit.py`。

产物 (OTV, ann=infopubldate, biz=enddate; 值为滚动十二个月, 元):
  gild_cn_eq_stock_fininfo_cf_ttm_taxlevyrefund        收到的税费返还
  gild_cn_eq_stock_fininfo_cf_ttm_alltaxespaid         支付的各项税费
  gild_cn_eq_stock_fininfo_cf_ttm_cashfromborrowing    取得借款收到的现金
  gild_cn_eq_stock_fininfo_cf_ttm_cashfrombondsissue   发行债券收到的现金
  gild_cn_eq_stock_fininfo_cf_ttm_cashfrominvest       吸收投资收到的现金
"""

from __future__ import annotations

from data.matrix.gild.cn_pit_fininfo import SECU_COLS, load_pit, pivot_field
from quant_core.matrix import BaseMatrix, MatrixDependency

_PIT = ".data/raw/gild/PIT_CashFlowStateTTM"
_SECU = ".data/raw/gild/SecuMain"
_BASE_COLS = ("companycode", "infopubldate", "enddate", "ifmerged", "jsid")


class _CfTtmBase(BaseMatrix):
    """共享声明 (下划线开头 → 不被 MatrixClassRegistry 发现)。"""

    source = "gild"
    author = "panyue"
    form = "OTV"
    raw_cache_dir = "gild/PIT_CashFlowStateTTM"
    date_col = "infopubldate"
    unique_key = ("secucode", "enddate", "infopubldate")
    transform_desc = "filter IfMerged=1; join SecuMain by CompanyCode; OTV dual index PIT: ann=infopubldate, biz=enddate"
    scope = "A 股全市场 (沪深主板/创业板/科创板 + 北交所 + CDR)"
    adjusted = "不复权"
    frequency = "1q"
    _FIELD = ""
    _LIMITS = (
        "聚源现金流量表官方 TTM PIT; 值为**滚动十二个月**, 单位元; 口径 IfMerged=1 (合并报表)。",
        "TTM 表不按 IfAdjusted 过滤 (同利润表 TTM)。",
    )

    def build(self, ctx):
        pit_dep, secu_dep = self.dependencies
        df = load_pit(ctx, pit_dep, secu_dep, (self._FIELD,), require_adjusted=False)
        return pivot_field(df, self._FIELD)


class GildCnEqStockFininfoCfTtmTaxlevyrefundMatrix(_CfTtmBase):
    matrix_name = "gild_cn_eq_stock_fininfo_cf_ttm_taxlevyrefund"
    _FIELD = "taxlevyrefund"
    matrix_source = "gild.PIT_CashFlowStateTTM.taxlevyrefund + SecuMain (公司轴)"
    known_limitations = _CfTtmBase._LIMITS + ("taxlevyrefund = 收到的税费返还。未发生时原表多为空值而非 0, 消费端按「有当期报表而该科目为空」视为 0。",)
    fields_spec = {"date_col": "infopubldate", "ann_date_col": "infopubldate", "biz_date_col": "enddate",
                   "symbol_col": "secucode", "field": "taxlevyrefund"}  # noqa: RUF012
    dependencies = (
        MatrixDependency(ref=_PIT, ref_type="raw", fields=_BASE_COLS + ("taxlevyrefund",)),
        MatrixDependency(ref=_SECU, ref_type="raw", fields=SECU_COLS),
    )


class GildCnEqStockFininfoCfTtmAlltaxespaidMatrix(_CfTtmBase):
    matrix_name = "gild_cn_eq_stock_fininfo_cf_ttm_alltaxespaid"
    _FIELD = "alltaxespaid"
    matrix_source = "gild.PIT_CashFlowStateTTM.alltaxespaid + SecuMain (公司轴)"
    known_limitations = _CfTtmBase._LIMITS + ("alltaxespaid = 支付的各项税费。",)
    fields_spec = {"date_col": "infopubldate", "ann_date_col": "infopubldate", "biz_date_col": "enddate",
                   "symbol_col": "secucode", "field": "alltaxespaid"}  # noqa: RUF012
    dependencies = (
        MatrixDependency(ref=_PIT, ref_type="raw", fields=_BASE_COLS + ("alltaxespaid",)),
        MatrixDependency(ref=_SECU, ref_type="raw", fields=SECU_COLS),
    )


class GildCnEqStockFininfoCfTtmCashfromborrowingMatrix(_CfTtmBase):
    matrix_name = "gild_cn_eq_stock_fininfo_cf_ttm_cashfromborrowing"
    _FIELD = "cashfromborrowing"
    matrix_source = "gild.PIT_CashFlowStateTTM.cashfromborrowing + SecuMain (公司轴)"
    known_limitations = _CfTtmBase._LIMITS + ("cashfromborrowing = 取得借款收到的现金。未发生时原表多为空值而非 0, 消费端按「有当期报表而该科目为空」视为 0。",)
    fields_spec = {"date_col": "infopubldate", "ann_date_col": "infopubldate", "biz_date_col": "enddate",
                   "symbol_col": "secucode", "field": "cashfromborrowing"}  # noqa: RUF012
    dependencies = (
        MatrixDependency(ref=_PIT, ref_type="raw", fields=_BASE_COLS + ("cashfromborrowing",)),
        MatrixDependency(ref=_SECU, ref_type="raw", fields=SECU_COLS),
    )


class GildCnEqStockFininfoCfTtmCashfrombondsissueMatrix(_CfTtmBase):
    matrix_name = "gild_cn_eq_stock_fininfo_cf_ttm_cashfrombondsissue"
    _FIELD = "cashfrombondsissue"
    matrix_source = "gild.PIT_CashFlowStateTTM.cashfrombondsissue + SecuMain (公司轴)"
    known_limitations = _CfTtmBase._LIMITS + ("cashfrombondsissue = 发行债券收到的现金。未发生时原表多为空值而非 0, 消费端按「有当期报表而该科目为空」视为 0。",)
    fields_spec = {"date_col": "infopubldate", "ann_date_col": "infopubldate", "biz_date_col": "enddate",
                   "symbol_col": "secucode", "field": "cashfrombondsissue"}  # noqa: RUF012
    dependencies = (
        MatrixDependency(ref=_PIT, ref_type="raw", fields=_BASE_COLS + ("cashfrombondsissue",)),
        MatrixDependency(ref=_SECU, ref_type="raw", fields=SECU_COLS),
    )


class GildCnEqStockFininfoCfTtmCashfrominvestMatrix(_CfTtmBase):
    matrix_name = "gild_cn_eq_stock_fininfo_cf_ttm_cashfrominvest"
    _FIELD = "cashfrominvest"
    matrix_source = "gild.PIT_CashFlowStateTTM.cashfrominvest + SecuMain (公司轴)"
    known_limitations = _CfTtmBase._LIMITS + ("cashfrominvest = 吸收投资收到的现金。未发生时原表多为空值而非 0, 消费端按「有当期报表而该科目为空」视为 0。",)
    fields_spec = {"date_col": "infopubldate", "ann_date_col": "infopubldate", "biz_date_col": "enddate",
                   "symbol_col": "secucode", "field": "cashfrominvest"}  # noqa: RUF012
    dependencies = (
        MatrixDependency(ref=_PIT, ref_type="raw", fields=_BASE_COLS + ("cashfrominvest",)),
        MatrixDependency(ref=_SECU, ref_type="raw", fields=SECU_COLS),
    )
