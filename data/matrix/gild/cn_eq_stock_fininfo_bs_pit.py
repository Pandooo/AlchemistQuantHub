"""gild A 股资产负债表 PIT matrix。

2026-09-16 迁移: raw 从上一代业务宽表 ``gild_legacy/cn_eq_stock_fininfo/bs/pit``
改为原表镜像 ``PIT_BalanceSheet`` + ``SecuMain`` (公司轴)。字段与口径过滤
(IfMerged=1 合并报表 / IfAdjusted=2 原始公告) 与上一代一致, 代码轴的口径修正
见 `matrix.gild.cn_pit_fininfo` 模块头。

产物 (OTV, ann=infopubldate, biz=enddate):
  gild_cn_eq_stock_fininfo_bs_pit_sewithoutmi
  gild_cn_eq_stock_fininfo_bs_pit_deferredproceeds     递延收益
  gild_cn_eq_stock_fininfo_bs_pit_longdeferincome      长期递延收益
  gild_cn_eq_stock_fininfo_bs_pit_longtermloan         长期借款
  gild_cn_eq_stock_fininfo_bs_pit_shorttermloan        短期借款
  gild_cn_eq_stock_fininfo_bs_pit_bondspayable         应付债券
  gild_cn_eq_stock_fininfo_bs_pit_tconstruinprocess    在建工程合计
  gild_cn_eq_stock_fininfo_bs_pit_totalassets          资产总计

2026-11-24 追加 7 个科目, 消费方: strategy/panyue/tool/macro_style_framework 第二十轮 (产业风格的候选特征: 递延收益、借款、应付债券、在建工程)。
"""

from __future__ import annotations

from data.matrix.gild.cn_pit_fininfo import SECU_COLS, load_pit, pivot_field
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


_BASE_COLS = ("companycode", "infopubldate", "enddate", "ifmerged", "ifadjusted", "jsid")


class _BsPitBase(BaseMatrix):
    """共享声明 (下划线开头 → 不被 MatrixClassRegistry 发现)。"""

    source = "gild"
    author = "panyue"
    form = "OTV"
    raw_cache_dir = "gild/PIT_BalanceSheet"
    date_col = "infopubldate"
    unique_key = ("secucode", "enddate", "infopubldate")
    transform_desc = "filter IfMerged=1 & IfAdjusted=2; join SecuMain by CompanyCode; OTV dual index PIT: ann=infopubldate, biz=enddate"
    scope = "A 股全市场 (沪深主板/创业板/科创板 + 北交所 + CDR)"
    adjusted = "不复权"
    frequency = "1q"
    _FIELD = ""
    _LIMITS = ("聚源资产负债表 PIT; 期末时点值, 单位元; 口径 IfMerged=1 (合并报表) + IfAdjusted=2 (原始公告, 未追溯调整)。",)

    def build(self, ctx):
        pit_dep, secu_dep = self.dependencies
        df = load_pit(ctx, pit_dep, secu_dep, (self._FIELD,), require_adjusted=True)
        return pivot_field(df, self._FIELD)


class GildCnEqStockFininfoBsPitDeferredproceedsMatrix(_BsPitBase):
    matrix_name = "gild_cn_eq_stock_fininfo_bs_pit_deferredproceeds"
    _FIELD = "deferredproceeds"
    matrix_source = "gild.PIT_BalanceSheet.deferredproceeds + SecuMain (公司轴)"
    known_limitations = _BsPitBase._LIMITS + ("deferredproceeds = 递延收益 (与资产相关的政府补助的存量主要记在这里)。未发生时原表多为空值而非 0, 消费端按「有当期报表而该科目为空」视为 0。",)
    fields_spec = {"date_col": "infopubldate", "ann_date_col": "infopubldate", "biz_date_col": "enddate",
                   "symbol_col": "secucode", "field": "deferredproceeds"}  # noqa: RUF012
    dependencies = (
        MatrixDependency(ref=_PIT, ref_type="raw", fields=_BASE_COLS + ("deferredproceeds",)),
        MatrixDependency(ref=_SECU, ref_type="raw", fields=SECU_COLS),
    )


class GildCnEqStockFininfoBsPitLongdeferincomeMatrix(_BsPitBase):
    matrix_name = "gild_cn_eq_stock_fininfo_bs_pit_longdeferincome"
    _FIELD = "longdeferincome"
    matrix_source = "gild.PIT_BalanceSheet.longdeferincome + SecuMain (公司轴)"
    known_limitations = _BsPitBase._LIMITS + ("longdeferincome = 长期递延收益。未发生时原表多为空值而非 0, 消费端按「有当期报表而该科目为空」视为 0。",)
    fields_spec = {"date_col": "infopubldate", "ann_date_col": "infopubldate", "biz_date_col": "enddate",
                   "symbol_col": "secucode", "field": "longdeferincome"}  # noqa: RUF012
    dependencies = (
        MatrixDependency(ref=_PIT, ref_type="raw", fields=_BASE_COLS + ("longdeferincome",)),
        MatrixDependency(ref=_SECU, ref_type="raw", fields=SECU_COLS),
    )


class GildCnEqStockFininfoBsPitLongtermloanMatrix(_BsPitBase):
    matrix_name = "gild_cn_eq_stock_fininfo_bs_pit_longtermloan"
    _FIELD = "longtermloan"
    matrix_source = "gild.PIT_BalanceSheet.longtermloan + SecuMain (公司轴)"
    known_limitations = _BsPitBase._LIMITS + ("longtermloan = 长期借款。未发生时原表多为空值而非 0, 消费端按「有当期报表而该科目为空」视为 0。",)
    fields_spec = {"date_col": "infopubldate", "ann_date_col": "infopubldate", "biz_date_col": "enddate",
                   "symbol_col": "secucode", "field": "longtermloan"}  # noqa: RUF012
    dependencies = (
        MatrixDependency(ref=_PIT, ref_type="raw", fields=_BASE_COLS + ("longtermloan",)),
        MatrixDependency(ref=_SECU, ref_type="raw", fields=SECU_COLS),
    )


class GildCnEqStockFininfoBsPitShorttermloanMatrix(_BsPitBase):
    matrix_name = "gild_cn_eq_stock_fininfo_bs_pit_shorttermloan"
    _FIELD = "shorttermloan"
    matrix_source = "gild.PIT_BalanceSheet.shorttermloan + SecuMain (公司轴)"
    known_limitations = _BsPitBase._LIMITS + ("shorttermloan = 短期借款。未发生时原表多为空值而非 0, 消费端按「有当期报表而该科目为空」视为 0。",)
    fields_spec = {"date_col": "infopubldate", "ann_date_col": "infopubldate", "biz_date_col": "enddate",
                   "symbol_col": "secucode", "field": "shorttermloan"}  # noqa: RUF012
    dependencies = (
        MatrixDependency(ref=_PIT, ref_type="raw", fields=_BASE_COLS + ("shorttermloan",)),
        MatrixDependency(ref=_SECU, ref_type="raw", fields=SECU_COLS),
    )


class GildCnEqStockFininfoBsPitBondspayableMatrix(_BsPitBase):
    matrix_name = "gild_cn_eq_stock_fininfo_bs_pit_bondspayable"
    _FIELD = "bondspayable"
    matrix_source = "gild.PIT_BalanceSheet.bondspayable + SecuMain (公司轴)"
    known_limitations = _BsPitBase._LIMITS + ("bondspayable = 应付债券。未发生时原表多为空值而非 0, 消费端按「有当期报表而该科目为空」视为 0。",)
    fields_spec = {"date_col": "infopubldate", "ann_date_col": "infopubldate", "biz_date_col": "enddate",
                   "symbol_col": "secucode", "field": "bondspayable"}  # noqa: RUF012
    dependencies = (
        MatrixDependency(ref=_PIT, ref_type="raw", fields=_BASE_COLS + ("bondspayable",)),
        MatrixDependency(ref=_SECU, ref_type="raw", fields=SECU_COLS),
    )


class GildCnEqStockFininfoBsPitTconstruinprocessMatrix(_BsPitBase):
    matrix_name = "gild_cn_eq_stock_fininfo_bs_pit_tconstruinprocess"
    _FIELD = "tconstruinprocess"
    matrix_source = "gild.PIT_BalanceSheet.tconstruinprocess + SecuMain (公司轴)"
    known_limitations = _BsPitBase._LIMITS + ("tconstruinprocess = 在建工程合计。未发生时原表多为空值而非 0, 消费端按「有当期报表而该科目为空」视为 0。",)
    fields_spec = {"date_col": "infopubldate", "ann_date_col": "infopubldate", "biz_date_col": "enddate",
                   "symbol_col": "secucode", "field": "tconstruinprocess"}  # noqa: RUF012
    dependencies = (
        MatrixDependency(ref=_PIT, ref_type="raw", fields=_BASE_COLS + ("tconstruinprocess",)),
        MatrixDependency(ref=_SECU, ref_type="raw", fields=SECU_COLS),
    )


class GildCnEqStockFininfoBsPitTotalassetsMatrix(_BsPitBase):
    matrix_name = "gild_cn_eq_stock_fininfo_bs_pit_totalassets"
    _FIELD = "totalassets"
    matrix_source = "gild.PIT_BalanceSheet.totalassets + SecuMain (公司轴)"
    known_limitations = _BsPitBase._LIMITS + ("totalassets = 资产总计。",)
    fields_spec = {"date_col": "infopubldate", "ann_date_col": "infopubldate", "biz_date_col": "enddate",
                   "symbol_col": "secucode", "field": "totalassets"}  # noqa: RUF012
    dependencies = (
        MatrixDependency(ref=_PIT, ref_type="raw", fields=_BASE_COLS + ("totalassets",)),
        MatrixDependency(ref=_SECU, ref_type="raw", fields=SECU_COLS),
    )
