"""gild 主要股东名单 → 第一大股东是否国有 (PIT)。

2026-11-23 新增, 消费方: strategy/panyue/tool/style_index_monitor (低波红利风格的「央国企属性」候选特征)。
同花顺基础信息里的「企业属性」只有当前快照 (不可回溯, 且不含已退市公司); 聚源主要股东名单逐期披露
前十大股东及其类别, 可按公告日回溯。

产物 (OTV, ann=infopubldate, biz=enddate):
  gild_cn_eq_stock_mainsh_pit_top1_state_owned   1 = 第一大股东的股东类别为「国有股东」, 0 = 其他 / 外资
"""

from __future__ import annotations

import pandas as pd

from data.matrix.gild.cn_identity import a_share_company_map
from data.matrix.gild.cn_pit_fininfo import ORDER_COL, SECU_COLS, pivot_field
from quant_core.matrix import BaseMatrix, MatrixDependency

_RAW = ".data/raw/gild/LC_MainSHListNew"
_SECU = ".data/raw/gild/SecuMain"
_RAW_COLS = ("companycode", "enddate", "infopubldate", "infotypecode", "shno", "shtype", "jsid")
#: 信息类别 1 = 前十大股东 (2 = 前十大无限售流通股东, 口径不同不混用)
_INFO_TOP10 = 1
_FIELD = "top1_state_owned"


class GildCnEqStockMainshPitTop1StateOwnedMatrix(BaseMatrix):
    matrix_name = "gild_cn_eq_stock_mainsh_pit_top1_state_owned"
    source = "gild"
    author = "panyue"
    form = "OTV"
    raw_cache_dir = "gild/LC_MainSHListNew"
    date_col = "infopubldate"
    unique_key = ("secucode", "enddate", "infopubldate")
    matrix_source = "gild.LC_MainSHListNew (InfoTypeCode=1, SHNo=1).SHType + SecuMain (公司轴)"
    transform_desc = (
        "filter InfoTypeCode=1 (前十大股东) & SHNo=1 (第一大股东); value = 1 if SHType='国有股东' else 0 "
        "(SHType 为空则留空); join SecuMain by CompanyCode; OTV dual index PIT: ann=infopubldate, biz=enddate"
    )
    scope = "A 股全市场 (沪深主板/创业板/科创板 + 北交所 + CDR)"
    adjusted = "不复权"
    frequency = "1q"
    known_limitations = (
        "「第一大股东为国有股东」是央国企属性的代理, 不等于实际控制人认定: 国资通过多层非国有法人间接控股、"
        "或第一大股东非国有而实控人为国资的公司会被漏判。",
        "股东类别 SHType 为聚源标注 (国有股东 / 外资股东 / 其他股东), 早年记录有空值, 空值不判 0。",
        "不区分央企与地方国企。",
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
        df = raw[(raw["infotypecode"] == _INFO_TOP10) & (raw["shno"] == 1)].copy()
        df[ORDER_COL] = pd.to_numeric(df[ORDER_COL], errors="coerce")
        df["infopubldate"] = pd.to_datetime(df["infopubldate"], errors="coerce").dt.normalize()
        df["enddate"] = pd.to_datetime(df["enddate"], errors="coerce").dt.normalize()
        df[_FIELD] = (df["shtype"] == "国有股东").astype(float).where(df["shtype"].notna())
        codes = a_share_company_map(secu).rename("secucode").reset_index()
        df = df.merge(codes, on="companycode", how="inner").dropna(subset=["secucode", "infopubldate", "enddate"])
        df = df[df["infopubldate"] >= df["enddate"]]
        return pivot_field(df, _FIELD)
