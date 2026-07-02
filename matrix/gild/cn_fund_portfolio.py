"""gild 公募基金持仓 OOTV 长表 matrix (raw_state, 非 pivot; class-base 迁移)。

迁移源 (逻辑真搬进 ``build()``, 不 import 原脚本; 契约
``gild_fund_portfolio_ootv_long`` [blocked_custom_builder] 的孤儿收束):
- ``data/pipeline/sources/gild/cn_fund_portfolio/build_portfolio_long_matrix.py``
  → ``gild_cn_fund_portfolio_ootv_long`` (MF_KeyStockPortfolio 季报前十大重仓)
- ``data/pipeline/sources/gild/cn_fund_portfolio_detail/build_portfolio_detail_long_matrix.py``
  → ``gild_cn_fund_portfolio_detail_ootv_long`` (MF_StockPortfolioDetail 半年报/年报全持仓)

两脚本除 raw dataset / 元信息外逐行同构 (同 13 字段、同类型规整、同排序键),
故合并为一文件两类, 共享 ``_load_portfolio_long`` 装载 (与旧 ``_load_raw`` 同口径),
落盘统一委托 ``MatrixBuilder.build_base_frame`` — 与旧脚本产物逐字节 parity。

口径注释 (原脚本语义, 逐条保留):
- OOTV-long: 保留全部 raw 行, index=MultiIndex(ann_date=infopubldate,
  biz_date=reportdate), columns 保留 13 个本地 raw 字段中的其余 11 个。
- fundcode/stockcode zfill(6) **先于** dropna (旧脚本顺序; NaN → "nan" 不会被
  dropna 剔除, 语义原样保留)。
- serialnumber/investtype → Int64 (可空整型); 4 个持仓数值列 → to_numeric。
- 行序 = sort_values(infopubldate, reportdate, fundcode, investtype, stockcode,
  serialnumber) 后再按 (ann_date, biz_date) sort_index。
- 基金类型、主动权益筛选、topN、聚合、季度均价乘法均在消费侧实现, 不进 matrix。
"""

from __future__ import annotations

import pandas as pd

from quant_core.matrix import BaseMatrix, MatrixDependency

_RAW_FIELDS: tuple[str, ...] = (
    "fundcode",
    "fundabbr",
    "infopubldate",
    "reportdate",
    "serialnumber",
    "investtype",
    "stockcode",
    "stockabbr",
    "stockexchange",
    "sharesholding",
    "changeofsharesholding",
    "marketvalue",
    "ratioinnv",
)

_INT_FIELDS = ("serialnumber", "investtype")
_NUM_FIELDS = ("sharesholding", "changeofsharesholding", "marketvalue", "ratioinnv")


def _load_portfolio_long(ctx, dep: MatrixDependency) -> pd.DataFrame:
    """与旧 ``_load_raw`` 同口径: 全年度分区裁 13 列 → 类型规整 → dropna → 排序 → 双 index。"""
    df = ctx.load_raw(dep, loader={"select_columns": list(_RAW_FIELDS)})
    df["infopubldate"] = pd.to_datetime(df["infopubldate"], errors="coerce").dt.normalize()
    df["reportdate"] = pd.to_datetime(df["reportdate"], errors="coerce").dt.normalize()
    df["fundcode"] = df["fundcode"].astype(str).str.zfill(6)
    df["stockcode"] = df["stockcode"].astype(str).str.zfill(6)
    for col in _INT_FIELDS:
        df[col] = pd.to_numeric(df[col], errors="coerce").astype("Int64")
    for col in _NUM_FIELDS:
        df[col] = pd.to_numeric(df[col], errors="coerce")
    df = df.dropna(subset=["infopubldate", "reportdate", "fundcode", "stockcode"])
    df = df.sort_values(
        ["infopubldate", "reportdate", "fundcode", "investtype", "stockcode", "serialnumber"]
    )
    df.index = pd.MultiIndex.from_arrays(
        [df.pop("infopubldate"), df.pop("reportdate")],
        names=["ann_date", "biz_date"],
    )
    return df.sort_index()


class KeyFundPortfolioOotvLongMatrix(BaseMatrix):
    matrix_name = "gild_cn_fund_portfolio_ootv_long"
    matrix_class = "raw_state"
    source = "gild"
    author = "panyue"
    matrix_source = "gild.cn_fund_portfolio — MF_KeyStockPortfolio"
    transform_desc = (
        "OOTV-long: all raw rows retained; index=MultiIndex(ann_date=infopubldate, "
        "biz_date=reportdate); columns keep the 13 local raw fields"
    )
    scope = "A 股公募基金 x A 股股票季报前十大持仓披露"
    adjusted = "不复权"
    frequency = "quarterly/PIT"
    known_limitations = (
        "长表型 matrix，不适合 MatrixAdapter.get_matrix 的普通宽表读取路径",
        "Q1/Q3 与 Q2/Q4 均为季报前十大重仓披露，不是半年报/年报全持仓",
        "基金类型、主动权益筛选、初始基金筛选、topN、聚合、季度均价乘法均在消费侧实现",
        "未披露股票不能在 matrix 层解释为 0；消费侧自行处理持仓缺失语义",
    )
    same_type_diff_source = (
        {
            "path": ".data/matrix/gild_cn_fund_portfolio_detail_ootv_long.parquet",
            "diff_desc": "Gild 半年报/年报全持仓明细长表",
        },
        {
            "path": ".data/matrix/wind_cn_fund_stock_portfolio_ootv_long.parquet",
            "diff_desc": "Wind 公募基金股票持仓长表",
        },
    )
    dependencies = (
        MatrixDependency(
            ref=".data/raw/gild/cn_fund_portfolio",
            ref_type="raw",
            fields=_RAW_FIELDS,
        ),
    )

    def build(self, ctx):
        return _load_portfolio_long(ctx, self.dependencies[0])


class FundPortfolioDetailOotvLongMatrix(BaseMatrix):
    matrix_name = "gild_cn_fund_portfolio_detail_ootv_long"
    matrix_class = "raw_state"
    source = "gild"
    author = "panyue"
    matrix_source = "gild.cn_fund_portfolio_detail — MF_StockPortfolioDetail"
    transform_desc = (
        "OOTV-long: all raw rows retained; index=MultiIndex(ann_date=infopubldate, "
        "biz_date=reportdate); columns keep the 13 local raw fields"
    )
    scope = "A 股公募基金 x A 股股票全量持仓明细"
    adjusted = "不复权"
    frequency = "half-year/PIT"
    known_limitations = (
        "长表型 matrix，不适合 MatrixAdapter.get_matrix 的普通宽表读取路径",
        "Q2/Q4 为半年报/年报全持仓；Q1/Q3 前十大重仓需使用 cn_fund_portfolio",
        "未披露股票不能在 matrix 层解释为 0；消费侧自行处理持仓缺失语义",
    )
    same_source_other = (
        {
            "path": ".data/matrix/gild_cn_fund_portfolio_quarterly_t_leading_score.parquet",
            "diff_desc": "研究型聚合产物，已筛主动权益并计算 T score，不是 raw-state matrix",
        },
    )
    dependencies = (
        MatrixDependency(
            ref=".data/raw/gild/cn_fund_portfolio_detail",
            ref_type="raw",
            fields=_RAW_FIELDS,
        ),
    )

    def build(self, ctx):
        return _load_portfolio_long(ctx, self.dependencies[0])
