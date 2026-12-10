"""gild 公募基金股票持仓 OOTV 长表 matrix (raw_state, 非 pivot)。

2026-09-16 迁移: raw 从上一代业务宽表改为原表镜像 + ``SecuMain`` (两条代码轴):

  gild_cn_fund_portfolio_ootv_long         ← MF_KeyStockPortfolio    季报前十大重仓
  gild_cn_fund_portfolio_detail_ootv_long  ← MF_StockPortfolioDetail 半年报/年报全持仓

两张原表结构同构 (只差一个 `infosource` 列), 共用一套装配。原表的基金与股票
都记 ``InnerCode``, 上一代 raw 在导出侧 JOIN 出 fundcode / fundabbr / stockcode /
stockabbr / stockexchange 五列, 现在这层 JOIN 挪到构建层。

★ 北交所持仓不再被打成 "OTHER": 上一代的 stockexchange 只认 83→SH / 90→SZ,
  北交所 (SecuMarket=18) 和三板全落进 OTHER (旧产物 5,631 行)。新版给 18 → BJ。

口径 (与上一代一致, 逐条保留):
- OOTV-long: 保留全部 raw 行, index=MultiIndex(ann_date=infopubldate,
  biz_date=reportdate), columns 是其余 11 个字段。
- fundcode / stockcode zfill(6)。
- 排序键 (infopubldate, reportdate, fundcode, investtype, stockcode, serialnumber)。
"""

from __future__ import annotations

import pandas as pd

from data.matrix.gild.cn_identity import DEFAULT_CATEGORIES
from quant_core.matrix import BaseMatrix, MatrixDependency

_KEY = ".data/raw/gild/MF_KeyStockPortfolio"
_DETAIL = ".data/raw/gild/MF_StockPortfolioDetail"
_SECU = ".data/raw/gild/SecuMain"

#: 原表里直接可用的列 (两张表都有)
_RAW_COLS = ("innercode", "stockinnercode", "infopubldate", "reportdate",
             "serialnumber", "investtype", "sharesholding",
             "changeofsharesholding", "marketvalue", "ratioinnv")
_SECU_COLS = ("innercode", "secucode", "secuabbr", "secumarket", "secucategory")

#: 证券类别 8 = 公募基金
_FUND_CATEGORY = 8

#: 持仓明细里股票所属交易所的字面量 (上一代口径 + 北交所)
_EXCHANGE = {83: "SH", 90: "SZ", 18: "BJ"}

_INT_FIELDS = ("serialnumber", "investtype")
_NUM_FIELDS = ("sharesholding", "changeofsharesholding", "marketvalue", "ratioinnv")

#: 产物列顺序 —— 与上一代逐字段一致
_OUT_COLS = ("fundcode", "fundabbr", "serialnumber", "investtype", "stockcode",
             "stockabbr", "stockexchange", "sharesholding",
             "changeofsharesholding", "marketvalue", "ratioinnv")


def _load_portfolio_long(ctx, dep: MatrixDependency, secu_dep: MatrixDependency) -> pd.DataFrame:
    """装配一张持仓表: 贴基金/股票代码轴 → 类型规整 → dropna → 排序 → 双 index。"""
    df = ctx.load_raw(dep, loader={"select_columns": list(_RAW_COLS)})
    secu = ctx.load_raw(secu_dep, loader={"select_columns": list(_SECU_COLS)})

    funds = secu[secu["secucategory"] == _FUND_CATEGORY].drop_duplicates("innercode")
    stocks = secu[secu["secucategory"].isin(DEFAULT_CATEGORIES)].drop_duplicates("innercode")
    fund_code = funds.set_index("innercode")["secucode"]
    fund_abbr = funds.set_index("innercode")["secuabbr"]
    stock_code = stocks.set_index("innercode")["secucode"]
    stock_abbr = stocks.set_index("innercode")["secuabbr"]
    stock_mkt = stocks.set_index("innercode")["secumarket"]

    out = pd.DataFrame({
        "infopubldate": pd.to_datetime(df["infopubldate"], errors="coerce").dt.normalize(),
        "reportdate": pd.to_datetime(df["reportdate"], errors="coerce").dt.normalize(),
        "fundcode": df["innercode"].map(fund_code).astype(str).str.zfill(6),
        "fundabbr": df["innercode"].map(fund_abbr),
        "stockcode": df["stockinnercode"].map(stock_code).astype(str).str.zfill(6),
        "stockabbr": df["stockinnercode"].map(stock_abbr),
        "stockexchange": df["stockinnercode"].map(stock_mkt).map(_EXCHANGE).fillna("OTHER"),
    })
    for col in _INT_FIELDS:
        out[col] = pd.to_numeric(df[col], errors="coerce").astype("Int64")
    for col in _NUM_FIELDS:
        out[col] = pd.to_numeric(df[col], errors="coerce")

    # ★ map miss 会留下字符串 "nan" (zfill 之后), 不是 NaN —— 必须显式剔除,
    #   否则非 A 股持仓 (港股通 / 债券) 会以 "000nan" 这种代码混进长表。
    out = out[(out["fundcode"] != "000nan") & (out["stockcode"] != "000nan")]
    out = out.dropna(subset=["infopubldate", "reportdate"])
    out = out.sort_values(["infopubldate", "reportdate", "fundcode", "investtype",
                           "stockcode", "serialnumber"])
    out.index = pd.MultiIndex.from_arrays(
        [out.pop("infopubldate"), out.pop("reportdate")],
        names=["ann_date", "biz_date"],
    )
    return out[list(_OUT_COLS)].sort_index()


class _PortfolioBase(BaseMatrix):
    """共享声明 (下划线开头 → 不被 MatrixClassRegistry 发现)。"""

    source = "gild"
    author = "panyue"
    adjusted = "不复权"
    transform_desc = (
        "join SecuMain twice (fund InnerCode / stock InnerCode); OOTV-long: all raw "
        "rows retained; index=MultiIndex(ann_date=infopubldate, biz_date=reportdate)"
    )

    def build(self, ctx):
        raw_dep, secu_dep = self.dependencies
        return _load_portfolio_long(ctx, raw_dep, secu_dep)


# ⚠ 上游 matrix 已删除 (2026-09-18): `wind_cn_fund_stock_portfolio_ootv_long`
#   原建自上一代 wind raw (wind_legacy), 该 raw 已退役删除, matrix 类与产物一并移除。
#   需要这些数据就基于新的 wind 原表镜像 (.data/raw/wind/, 90 张表) 重建 matrix ——
#   不要直接复用旧名字, 旧口径的列轴本身是错的 (旧 raw 导出时做过 WHERE 裁剪)。
class KeyFundPortfolioOotvLongMatrix(_PortfolioBase):
    matrix_name = "gild_cn_fund_portfolio_ootv_long"
    raw_cache_dir = "gild/MF_KeyStockPortfolio"
    matrix_source = "gild.MF_KeyStockPortfolio + SecuMain (基金轴 + 股票轴)"
    scope = "A 股公募基金 x A 股股票季报前十大持仓披露"
    frequency = "quarterly/PIT"
    known_limitations = (
        "长表型 matrix，不适合 MatrixAdapter.get_matrix 的普通宽表读取路径",
        "Q1/Q3 与 Q2/Q4 均为季报前十大重仓披露，不是半年报/年报全持仓",
        "基金类型、主动权益筛选、初始基金筛选、topN、聚合、季度均价乘法均在消费侧实现",
        "未披露股票不能在 matrix 层解释为 0；消费侧自行处理持仓缺失语义",
        "只保留标的能映射到 A 股/CDR 的行，港股通与债券持仓不在本表。",
        "★ 2026-09-16 起 stockexchange 的北交所是 BJ —— 上一代只认 SH/SZ, "
        "北交所与三板全落进 OTHER (旧产物 5,631 行)。",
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
        MatrixDependency(ref=_KEY, ref_type="raw", fields=_RAW_COLS),
        MatrixDependency(ref=_SECU, ref_type="raw", fields=_SECU_COLS),
    )


class FundPortfolioDetailOotvLongMatrix(_PortfolioBase):
    matrix_name = "gild_cn_fund_portfolio_detail_ootv_long"
    raw_cache_dir = "gild/MF_StockPortfolioDetail"
    matrix_source = "gild.MF_StockPortfolioDetail + SecuMain (基金轴 + 股票轴)"
    scope = "A 股公募基金 x A 股股票全量持仓明细"
    frequency = "half-year/PIT"
    known_limitations = (
        "长表型 matrix，不适合 MatrixAdapter.get_matrix 的普通宽表读取路径",
        "Q2/Q4 为半年报/年报全持仓；Q1/Q3 前十大重仓需使用 cn_fund_portfolio",
        "未披露股票不能在 matrix 层解释为 0；消费侧自行处理持仓缺失语义",
        "只保留标的能映射到 A 股/CDR 的行，港股通与债券持仓不在本表。",
        "★ 2026-09-16 起 stockexchange 的北交所是 BJ —— 上一代只认 SH/SZ。",
    )
    same_source_other = (
        {
            "path": ".data/matrix/gild_cn_fund_portfolio_quarterly_t_leading_score.parquet",
            "diff_desc": "研究型聚合产物，已筛主动权益并计算 T score，不是 raw-state matrix",
        },
    )
    dependencies = (
        MatrixDependency(ref=_DETAIL, ref_type="raw", fields=_RAW_COLS),
        MatrixDependency(ref=_SECU, ref_type="raw", fields=_SECU_COLS),
    )
