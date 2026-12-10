"""聚源 PIT 财务原表 (``PIT_*``) 的公共装配层。

PIT_BalanceSheet / PIT_IncomeStateTTM / PIT_QIncomeState 三张表结构同构:
主键是 ``CompanyCode``, 一行一份报表, 靠 ``IfMerged`` / ``IfAdjusted`` 选口径,
``InfoPublDate`` 是公告日 (ann)、``EndDate`` 是报告期 (biz)。三个 matrix 模块
各写一遍装配逻辑, 口径一旦漂移就会出现"同一家公司在资产负债表里有、在利润表里
没有"这种极难查的问题, 所以收在这里。

口径与上一代 (``gild_legacy/cn_eq_stock_fininfo/*``) 的差别 —— 都在代码轴上:

  ┌ 上一代 SQL: ``SecuCategory=1 AND SecuMarket IN (83,90)``
  │             ``AND REGEXP_LIKE(SecuCode, '^(00|30|60|68|92)\\d{4}$')``
  │             ``AND ROW_NUMBER() OVER (PARTITION BY CompanyCode …) = 1``
  └ 现在:       6 位纯数字 + 沪深北三市 + A股/CDR, **一对多全保留**

  ① 前缀白名单会误杀历史代码 —— `990018` (上港集箱) 这类 2006 年前的真实 A 股
     不匹配任何现行前缀。判据改成"纯 6 位数字"就不会随交易所新增代码段失效。
  ② `rn = 1` 让一个 CompanyCode 只落一个 SecuCode。对换码公司 (601268 / 601399
     这类) 意味着**换码后的新代码永远拿不到财务数据** —— 按上市日取最早的那个,
     留下的是已退市的旧代码。财务数据属于公司, 公司底下每个在市 A 股代码都应该
     能取到, 所以这里保留全部对应关系。
  ③ 北交所与科创板 CDR 上一代不含, 现在含。
"""

from __future__ import annotations

import pandas as pd

from data.matrix.gild.cn_identity import a_share_company_map
from quant_core.matrix.form_handlers.otv_handler import OTVHandler
from quant_core.matrix.symbol_normalize import normalize_columns

SECU_COLS = ("companycode", "secucode", "secumarket", "secucategory")

#: 聚源的全局写入序号。**重复行消解只能靠它**: 过滤到 IfMerged=1 / IfAdjusted=2
#: 之后, 同一 (公司, 公告日, 报告期) 仍可能有多行, 且 BulletinType /
#: InfoSourceCode / IfComplete 全都一样 —— 区分它们的只有 JSID, 大的是后写入的
#: 修订版。实测三例 (中兴通讯 2015Q3 归母权益 343.6 亿、兴业银行 2024H1
#: 8,475 亿) 都是 JSID 最大的那行与公司公告一致。
ORDER_COL = "jsid"

#: 合并报表。母公司报表 (IfMerged=2) 不进 matrix。
IF_MERGED = 1
#: 未调整 = 原始公告口径 (PIT 的意义所在)。只有年报/中报这类累计表有这个维度。
IF_ADJUSTED_ORIGINAL = 2


def load_pit(ctx, table_dep, secu_dep, fields: tuple[str, ...],
             *, require_adjusted: bool) -> pd.DataFrame:
    """读一张 PIT 原表, 按口径过滤, 贴上 A 股代码轴。

    Returns: 列为 ``secucode / infopubldate / enddate / <fields…>`` 的长表。
    """
    raw = ctx.load_raw(table_dep, loader={"select_columns": list(table_dep.fields)})
    secu = ctx.load_raw(secu_dep, loader={"select_columns": list(SECU_COLS)})

    mask = raw["ifmerged"] == IF_MERGED
    if require_adjusted:
        mask &= raw["ifadjusted"] == IF_ADJUSTED_ORIGINAL
    df = raw.loc[mask].copy()

    df[ORDER_COL] = pd.to_numeric(df[ORDER_COL], errors="coerce")
    df["infopubldate"] = pd.to_datetime(df["infopubldate"], errors="coerce").dt.normalize()
    df["enddate"] = pd.to_datetime(df["enddate"], errors="coerce").dt.normalize()
    for f in fields:
        df[f] = pd.to_numeric(df[f], errors="coerce")

    # ★ 必须 merge 不能 map: 一个 companycode 可以映射到多个 secucode,
    #   pd.Series.map 遇到重复 index 直接抛 InvalidIndexError。
    codes = a_share_company_map(secu).rename("secucode").reset_index()
    df = df.merge(codes, on="companycode", how="inner")
    return df.dropna(subset=["secucode", "infopubldate", "enddate"])


def pivot_field(df: pd.DataFrame, field: str) -> pd.DataFrame:
    """长表 → OTV 双索引宽表 (ann=infopubldate, biz=enddate)。

    ★ 同一 (代码, 报告期, 公告日) 在原表里可以有多行, 值还不一样。pivot 取最后
      一行, 所以**排序决定取哪个版本**, 不排就变成"看 parquet 里的物理顺序"。
      按 JSID 升序排 → 取到最后写入的修订版 (见 `ORDER_COL`)。
    """
    sub = df.dropna(subset=[field]).copy()
    sub = sub.sort_values(["secucode", "enddate", "infopubldate", ORDER_COL], kind="stable")
    wide = OTVHandler().fit(sub, {
        "date_col": "infopubldate",
        "ann_date_col": "infopubldate",
        "biz_date_col": "enddate",
        "symbol_col": "secucode",
        "field": field,
        "symbols": sorted(sub["secucode"].drop_duplicates().astype(str)),
    })
    return normalize_columns(wide, "stock")
