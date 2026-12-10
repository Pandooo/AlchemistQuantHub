"""gild A 股利润表官方单季度 PIT matrix。

2026-09-16 迁移: raw 从上一代业务宽表 ``gild_legacy/cn_eq_stock_fininfo/is/q``
改为原表镜像 ``PIT_QIncomeState`` + ``SecuMain`` (公司轴)。字段与口径过滤
(IfMerged=1 合并报表) 与上一代一致, 代码轴的口径修正见
`matrix.gild.cn_pit_fininfo` 模块头。

产物 (OTV, ann=infopubldate, biz=enddate):
  gild_cn_eq_stock_fininfo_is_q_npparentcompanyowners  单季归母净利润
  gild_cn_eq_stock_fininfo_is_q_infopubldate_days      公告日的整数天数编码
"""

from __future__ import annotations

import pandas as pd

from data.matrix.gild.cn_pit_fininfo import SECU_COLS, load_pit, pivot_field
from quant_core.matrix import BaseMatrix, MatrixDependency

_PIT = ".data/raw/gild/PIT_QIncomeState"
_SECU = ".data/raw/gild/SecuMain"
_VALUE = "npparentcompanyowners"
_PIT_COLS = ("companycode", "infopubldate", "enddate", "ifmerged", "jsid", _VALUE)
#: 天数编码的基准日 —— 与上一代 `date_days_since_epoch` 派生器一致
_EPOCH = pd.Timestamp("1970-01-01")


class _IsQBase(BaseMatrix):
    """共享声明 (下划线开头 → 不被 MatrixClassRegistry 发现)。"""

    source = "gild"
    author = "panyue"
    form = "OTV"
    raw_cache_dir = "gild/PIT_QIncomeState"
    date_col = "infopubldate"
    unique_key = ("secucode", "enddate", "infopubldate")
    scope = "A 股全市场 (沪深主板/创业板/科创板 + 北交所 + CDR)"
    adjusted = "不复权"
    frequency = "1q"
    dependencies = (
        MatrixDependency(ref=_PIT, ref_type="raw", fields=_PIT_COLS),
        MatrixDependency(ref=_SECU, ref_type="raw", fields=SECU_COLS),
    )

    def _load(self, ctx) -> pd.DataFrame:
        pit_dep, secu_dep = self.dependencies
        return load_pit(ctx, pit_dep, secu_dep, (_VALUE,), require_adjusted=False)


class GildCnEqStockFininfoIsQNpparentcompanyownersMatrix(_IsQBase):
    matrix_name = "gild_cn_eq_stock_fininfo_is_q_npparentcompanyowners"
    matrix_source = "gild.PIT_QIncomeState.NPParentCompanyOwners + SecuMain (公司轴)"
    transform_desc = (
        "filter IfMerged=1; join SecuMain by CompanyCode; "
        "OTV dual index PIT: ann=infopubldate, biz=enddate"
    )
    known_limitations = (
        "聚源利润表官方单季度 PIT; 单季值优先用公告披露值, 不可得时由供应商用累计差分计算。",
        "口径 IfMerged=1 (合并报表)。",
    "★ 2001 年之前的历史已不可得 —— 聚源在 2023-06-25 重建过 PIT_QIncomeState "
        "(整表 InsertTime 都是那一天), 重建时裁掉了绝大部分早年数据: 报告期 1991-1995 / "
        "1997-1999 现在一条不剩, 1996 只剩 2 行, 2000 年 125 行, 2002 年起才恢复正常量级。"
        "上一代 matrix 建于重建之前, 所以保留着 biz=1991 起约 1.8 万个单元格; 那批数据"
        "重新导出也拿不回来 (同库 PIT_BalanceSheet / PIT_IncomeStateTTM 未被裁, 仍有 1989 起的年份)。",
        "★ 2026-09-16 起代码轴含北交所与科创板 CDR, 且换码公司的新旧代码都能取到。",
    )
    fields_spec = {
        "date_col": "infopubldate",
        "ann_date_col": "infopubldate",
        "biz_date_col": "enddate",
        "symbol_col": "secucode",
        "field": _VALUE,
    }  # noqa: RUF012

    def build(self, ctx):
        return pivot_field(self._load(ctx), _VALUE)


class GildCnEqStockFininfoIsQInfopubldateDaysMatrix(_IsQBase):
    matrix_name = "gild_cn_eq_stock_fininfo_is_q_infopubldate_days"
    matrix_source = "gild.PIT_QIncomeState — infopubldate days anchor"
    transform_desc = "OTV: value=(infopubldate - 1970-01-01).days, ann=infopubldate, biz=enddate"
    known_limitations = (
        "value 为公告日距 1970-01-01 的整数天数编码；用于 PIT 安全消费 anchor。",
        "行列覆盖与 gild_cn_eq_stock_fininfo_is_q_npparentcompanyowners 一致 "
        "(同一张原表、同一口径过滤), 只是把值换成公告日编码。",
    "★ 2001 年之前的历史已不可得 —— 聚源在 2023-06-25 重建过 PIT_QIncomeState "
        "(整表 InsertTime 都是那一天), 重建时裁掉了绝大部分早年数据: 报告期 1991-1995 / "
        "1997-1999 现在一条不剩, 1996 只剩 2 行, 2000 年 125 行, 2002 年起才恢复正常量级。"
        "上一代 matrix 建于重建之前, 所以保留着 biz=1991 起约 1.8 万个单元格; 那批数据"
        "重新导出也拿不回来 (同库 PIT_BalanceSheet / PIT_IncomeStateTTM 未被裁, 仍有 1989 起的年份)。",
    )
    fields_spec = {
        "date_col": "infopubldate",
        "ann_date_col": "infopubldate",
        "biz_date_col": "enddate",
        "symbol_col": "secucode",
        "field": "infopubldate_days",
    }  # noqa: RUF012

    def build(self, ctx):
        df = self._load(ctx)
        df["infopubldate_days"] = (df["infopubldate"] - _EPOCH).dt.days
        return pivot_field(df, "infopubldate_days")
