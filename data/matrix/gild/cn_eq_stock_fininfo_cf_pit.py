"""gild A 股现金流量表 PIT matrix (累计口径)。

2026-11-23 新增, 消费方: strategy/panyue/tool/style_index_monitor (四风格特征候选池的缺口数据:
自由现金流 = 经营现金流净额 − 购建长期资产支付的现金; 净股东回报 = 分红 − 吸收投资收到的现金)。
取数与口径过滤 (IfMerged=1 合并报表 / IfAdjusted=2 原始公告) 沿用 `matrix.gild.cn_pit_fininfo`。

产物 (OTV, ann=infopubldate, biz=enddate; 值为年内累计, 元):
  gild_cn_eq_stock_fininfo_cf_pit_netoperatecashflow          经营活动产生的现金流量净额
  gild_cn_eq_stock_fininfo_cf_pit_fixintanotherassetacquicash 购建固定资产、无形资产和其他长期资产支付的现金
  gild_cn_eq_stock_fininfo_cf_pit_cashfrominvest              吸收投资收到的现金
"""

from __future__ import annotations

from data.matrix.gild.cn_pit_fininfo import SECU_COLS, load_pit, pivot_field
from quant_core.matrix import BaseMatrix, MatrixDependency

_PIT = ".data/raw/gild/PIT_CashFlowState"
_SECU = ".data/raw/gild/SecuMain"
_BASE_COLS = ("companycode", "infopubldate", "enddate", "ifmerged", "ifadjusted", "jsid")


class _CfPitBase(BaseMatrix):
    source = "gild"
    author = "panyue"
    form = "OTV"
    raw_cache_dir = "gild/PIT_CashFlowState"
    date_col = "infopubldate"
    unique_key = ("secucode", "enddate", "infopubldate")
    scope = "A 股全市场 (沪深主板/创业板/科创板 + 北交所 + CDR)"
    adjusted = "不复权"
    frequency = "1q"
    _FIELD = ""
    _LIMITS = (
        "聚源现金流量表 PIT; 值为**年内累计** (一季报=1–3 月, 中报=1–6 月, 三季报=1–9 月, 年报=全年), 单位元。"
        "近十二个月 = 本期累计 + 上年全年 − 上年同期累计, 由消费端计算。",
        "口径 IfMerged=1 (合并报表) + IfAdjusted=2 (原始公告, 未追溯调整)。",
    )

    def build(self, ctx):
        pit_dep, secu_dep = self.dependencies
        df = load_pit(ctx, pit_dep, secu_dep, (self._FIELD,), require_adjusted=True)
        return pivot_field(df, self._FIELD)


class GildCnEqStockFininfoCfPitNetoperatecashflowMatrix(_CfPitBase):
    matrix_name = "gild_cn_eq_stock_fininfo_cf_pit_netoperatecashflow"
    _FIELD = "netoperatecashflow"
    matrix_source = "gild.PIT_CashFlowState.NetOperateCashFlow + SecuMain (公司轴)"
    transform_desc = "filter IfMerged=1 & IfAdjusted=2; join SecuMain by CompanyCode; OTV dual index PIT: ann=infopubldate, biz=enddate"
    known_limitations = _CfPitBase._LIMITS + ("NetOperateCashFlow = 经营活动产生的现金流量净额。",)
    fields_spec = {"date_col": "infopubldate", "ann_date_col": "infopubldate", "biz_date_col": "enddate",
                   "symbol_col": "secucode", "field": "netoperatecashflow"}  # noqa: RUF012
    dependencies = (
        MatrixDependency(ref=_PIT, ref_type="raw", fields=_BASE_COLS + ("netoperatecashflow",)),
        MatrixDependency(ref=_SECU, ref_type="raw", fields=SECU_COLS),
    )


class GildCnEqStockFininfoCfPitFixintanotherassetacquicashMatrix(_CfPitBase):
    matrix_name = "gild_cn_eq_stock_fininfo_cf_pit_fixintanotherassetacquicash"
    _FIELD = "fixintanotherassetacquicash"
    matrix_source = "gild.PIT_CashFlowState.FixIntanOtherAssetAcquiCash + SecuMain (公司轴)"
    transform_desc = "filter IfMerged=1 & IfAdjusted=2; join SecuMain by CompanyCode; OTV dual index PIT: ann=infopubldate, biz=enddate"
    known_limitations = _CfPitBase._LIMITS + (
        "FixIntanOtherAssetAcquiCash = 购建固定资产、无形资产和其他长期资产支付的现金 (资本开支的现金流口径); 金融类公司该科目口径不同, 慎用。",)
    fields_spec = {"date_col": "infopubldate", "ann_date_col": "infopubldate", "biz_date_col": "enddate",
                   "symbol_col": "secucode", "field": "fixintanotherassetacquicash"}  # noqa: RUF012
    dependencies = (
        MatrixDependency(ref=_PIT, ref_type="raw", fields=_BASE_COLS + ("fixintanotherassetacquicash",)),
        MatrixDependency(ref=_SECU, ref_type="raw", fields=SECU_COLS),
    )


class GildCnEqStockFininfoCfPitCashfrominvestMatrix(_CfPitBase):
    matrix_name = "gild_cn_eq_stock_fininfo_cf_pit_cashfrominvest"
    _FIELD = "cashfrominvest"
    matrix_source = "gild.PIT_CashFlowState.CashFromInvest + SecuMain (公司轴)"
    transform_desc = "filter IfMerged=1 & IfAdjusted=2; join SecuMain by CompanyCode; OTV dual index PIT: ann=infopubldate, biz=enddate"
    known_limitations = _CfPitBase._LIMITS + (
        "CashFromInvest = 吸收投资收到的现金 (股权融资的现金流口径: 含首发、增发、配股, 也含子公司吸收少数股东投资); "
        "未发生时原表多为空值而非 0, 消费端按「有当期现金流量表而该科目为空」视为 0。",)
    fields_spec = {"date_col": "infopubldate", "ann_date_col": "infopubldate", "biz_date_col": "enddate",
                   "symbol_col": "secucode", "field": "cashfrominvest"}  # noqa: RUF012
    dependencies = (
        MatrixDependency(ref=_PIT, ref_type="raw", fields=_BASE_COLS + ("cashfrominvest",)),
        MatrixDependency(ref=_SECU, ref_type="raw", fields=SECU_COLS),
    )
