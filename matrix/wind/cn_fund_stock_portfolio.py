"""wind 公募基金股票持仓 matrix (raw_state OOTV 长表 + TEAM 领先效应派生, class-base)。

class-base 迁移自:
1. ``data/pipeline/sources/wind/cn_fund_stock_portfolio/build_portfolio_long_matrix.py``
   → ``FundStockPortfolioOotvLongMatrix`` (raw_state 长表)。
2. ``data/pipeline/sources/wind/cn_fund_stock_portfolio/build_team_fund_factor_matrix.py``
   → ``TeamFundTLeadingScoreMatrix`` (契约 blocked_temp 孤儿收束, 单类双产出:
   基金 / 中信一级行业 t_leading_score)。frame 生成逻辑真搬进 ``build()``,
   不 import 原脚本; 每产出 pivot 复用 ``OTVHandler().fit`` + ``normalize_columns``
   (与旧 ``build_from_raw`` 同一条 convert 成形链) — 与旧脚本产物逐字节 parity。

产物:
- wind_cn_fund_stock_portfolio_ootv_long ← raw cn_fund_stock_portfolio
  (Wind ChinaMutualFundStockPortfolio; matrix_class=raw_state,
  index=MultiIndex(ann_date, biz_date, fund_code, stock_code), 消费端自过滤)
- wind_cn_fund_portfolio_quarterly_t_leading_score /
  wind_cn_eq_industry_fund_portfolio_quarterly_t_leading_score
  (matrix_class=raw_direct, 对齐原产物 .md §1; OTV, ann=infopubldate, biz=reportdate)
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from quant_core.matrix import BaseMatrix, MatrixAdapter, MatrixDependency, MatrixOutput
from quant_core.matrix.form_handlers.otv_handler import OTVHandler
from quant_core.matrix.symbol_normalize import normalize_columns, parse_asset_cat

RAW_FIELDS: tuple[str, ...] = (
    "wind_code",
    "f_prt_enddate",
    "crncy_code",
    "s_info_stockwindcode",
    "f_prt_stkvalue",
    "f_prt_stkquantity",
    "f_prt_stkvaluetonav",
    "f_prt_posstkvalue",
    "f_prt_posstkquantity",
    "f_prt_posstktonav",
    "f_prt_passtkevalue",
    "f_prt_passtkquantity",
    "f_prt_passtktonav",
    "ann_date",
    "stock_per",
    "float_shr_per",
    "numb_np_os",
    "avrg_clsprice_npos",
)

NUMERIC_FIELDS: tuple[str, ...] = (
    "f_prt_stkvalue",
    "f_prt_stkquantity",
    "f_prt_stkvaluetonav",
    "f_prt_posstkvalue",
    "f_prt_posstkquantity",
    "f_prt_posstktonav",
    "f_prt_passtkevalue",
    "f_prt_passtkquantity",
    "f_prt_passtktonav",
    "stock_per",
    "float_shr_per",
    "numb_np_os",
    "avrg_clsprice_npos",
)


class FundStockPortfolioOotvLongMatrix(BaseMatrix):
    matrix_name = "wind_cn_fund_stock_portfolio_ootv_long"
    matrix_class = "raw_state"
    source = "wind"
    author = "panyue"
    matrix_source = "wind.cn_fund_stock_portfolio — ChinaMutualFundStockPortfolio"
    transform_desc = (
        "OOTV-long: all raw rows retained; index=MultiIndex("
        "ann_date=ann_date, biz_date=f_prt_enddate, fund_code=wind_code, "
        "stock_code=s_info_stockwindcode); columns keep Wind raw value fields"
    )
    scope = "Wind 公募基金 x A 股股票全量持仓披露"
    adjusted = "不复权"
    frequency = "quarterly/semiannual disclosure OOTV-long"
    known_limitations = (
        "长表型 matrix，不适合 MatrixAdapter.get_matrix 的普通宽表读取路径",
        "ann_date 是 PIT 可见日, biz_date 是持仓报告期",
        "未披露股票不能在 matrix 层解释为 0；消费侧自行处理持仓缺失语义",
        "主动权益基金池、重复基金治理和显著调仓阈值均不在本基础 matrix 中实现",
    )
    same_type_diff_source = (
        {
            "path": ".data/matrix/gild_cn_fund_portfolio_detail_ootv_long.parquet",
            "diff_desc": "Gild 基金持仓明细长表, 供应商口径和季度覆盖不同",
        },
    )
    same_source_other = (
        {
            "path": ".data/matrix/wind_cn_eq_stock_valinfo_1d_s_dq_mv.parquet",
            "diff_desc": "Wind 股票估值总市值字段, 可用于 TEAM stock hotness 市值占比",
        },
    )
    dependencies = (
        MatrixDependency(
            ref=".data/raw/wind/cn_fund_stock_portfolio",
            ref_type="raw",
            fields=RAW_FIELDS,
        ),
    )

    def build(self, ctx):
        # 与原脚本 _load_raw 同口径: 按 RAW_FIELDS 裁列读全部年度分区
        df = ctx.load_raw(self.dependencies[0], loader={"select_columns": list(RAW_FIELDS)})
        df["ann_date"] = pd.to_datetime(df["ann_date"], errors="coerce").dt.normalize()
        df["f_prt_enddate"] = pd.to_datetime(df["f_prt_enddate"], errors="coerce").dt.normalize()
        df["wind_code"] = df["wind_code"].astype(str).str.upper()
        df["s_info_stockwindcode"] = df["s_info_stockwindcode"].astype(str).str.upper()
        for field in NUMERIC_FIELDS:
            df[field] = pd.to_numeric(df[field], errors="coerce")
        df = df.dropna(subset=["ann_date", "f_prt_enddate", "wind_code", "s_info_stockwindcode"])
        df = df.sort_values(["ann_date", "f_prt_enddate", "wind_code", "s_info_stockwindcode"])

        out = df.rename(
            columns={
                "f_prt_enddate": "biz_date",
                "wind_code": "fund_code",
                "s_info_stockwindcode": "stock_code",
            }
        )
        out.index = pd.MultiIndex.from_arrays(
            [
                out.pop("ann_date"),
                out.pop("biz_date"),
                out.pop("fund_code"),
                out.pop("stock_code"),
            ],
            names=["ann_date", "biz_date", "fund_code", "stock_code"],
        )
        return out.sort_index()


# ────────────────────────────────────────────────────────────────────────────
# TEAM p21 领先效应 T 因子 (build_team_fund_factor_matrix.py 真迁移, 单类双产出)
# ────────────────────────────────────────────────────────────────────────────

_MARKET_VALUE_MATRIX = "wind_cn_eq_stock_valinfo_1d_s_dq_mv"
_INDUSTRY_STATE_MATRIX = "gild_cn_eq_stock_industry_zx1_firstindustrycode"
_INDEX_INDUSTRY_MAP_MATRIX = "gild_cn_eq_index_basicinfo_static_citic1_firstindustrycode"

_ACTIVE_FUND_TEXT_FIELDS = (
    "f_info_fullname",
    "f_info_name",
    "f_info_benchmark",
    "f_info_investscope",
    "f_info_investobject",
    "investstrategy",
    "risk_return",
    "management_risk",
    "redemption_risk",
)
_BASICINFO_COLS = (
    "wind_code",
    "f_info_firstinvesttype",
    "f_info_firstinveststyle",
    "f_info_type",
    "f_info_isinitial",
    "is_indexfund",
    "f_info_setupdate",
    "f_info_maturitydate",
    "f_info_delistdate",
    *_ACTIVE_FUND_TEXT_FIELDS,
)
_PORTFOLIO_COLS = (
    "wind_code",
    "s_info_stockwindcode",
    "f_prt_enddate",
    "ann_date",
    "f_prt_stkvaluetonav",
    "f_prt_stkvalue",
    "f_prt_stkquantity",
)
_KEY_STOCK_TOP_N = 10  # 前十大重仓 (Wind 缺 Gild serialnumber, 按占净值比例排序取得)
_SIGNIFICANT_DELTA_THRESHOLD = 0.05  # 显著调仓阈值 (占净值比例变化绝对值)

_TEAM_EXTRACT_SNIPPET = (
    "active equity funds from Wind cn_fund_basicinfo option A: "
    "f_info_type=契约型开放式, is_indexfund!=1, f_info_isinitial=1, "
    "and stock type / flexible allocation / text contains 偏股; collapse "
    "duplicate share classes by initial-share flag; for each fund disclosure "
    "keep top 10 stocks by f_prt_stkvaluetonav; stock hotness uses holding "
    "fund count share minus all-market wind s_dq_mv share; fund score is MA3 "
    "of previous top-holding weights times current stock-hotness change; industry score "
    "is mean(delta_w * fund_score)."
)


def _team_transform_desc(field_name: str) -> str:
    """§1 transform_desc (逐产出), 原脚本 _md_meta 模板原样。"""
    return (
        "TEAM p21 strategy-derived leading-effect factor: stock_hot = holding "
        "fund count share - Wind market value share; IFL raw = W(t-1) dot "
        f"delta_stock_hot(t); MA3 -> {field_name}"
    )


def _team_output(matrix_name: str, field_name: str) -> MatrixOutput:
    return MatrixOutput(
        matrix_name=matrix_name,
        md_overrides={
            "transform_desc": _team_transform_desc(field_name),
            "raw_path": ".data/raw/wind/cn_fund_stock_portfolio/",
            "raw_fields": list(_PORTFOLIO_COLS),
            "extract_snippet": _TEAM_EXTRACT_SNIPPET,
            "update_reason": "TEAM strict Wind fund T factor data repair",
        },
    )


def _dedupe_panel_columns(panel: pd.DataFrame) -> pd.DataFrame:
    if not panel.columns.has_duplicates:
        return panel
    return panel.T.groupby(level=0, sort=False).last().T


def _contains_partial_stock(frame: pd.DataFrame) -> pd.Series:
    hit = pd.Series(False, index=frame.index)
    for field in _ACTIVE_FUND_TEXT_FIELDS:
        if field in frame:
            hit = hit | frame[field].fillna("").astype(str).str.contains("偏股", regex=False)
    return hit


def _load_active_equity_fund_info(ctx, dep: MatrixDependency) -> pd.DataFrame:
    """Wind 基金基本信息 → 主动权益基金池 (原脚本 option A 口径原样)。"""
    basic = ctx.load_raw(dep, loader={"select_columns": list(_BASICINFO_COLS)})
    basic["wind_code"] = basic["wind_code"].astype(str).str.upper()
    for field in ("f_info_setupdate", "f_info_maturitydate", "f_info_delistdate"):
        basic[field] = pd.to_datetime(basic[field], errors="coerce").dt.normalize()
    basic["f_info_isinitial"] = pd.to_numeric(basic["f_info_isinitial"], errors="coerce")
    basic["is_indexfund"] = pd.to_numeric(basic["is_indexfund"], errors="coerce")

    stock_type = basic["f_info_firstinvesttype"].fillna("").eq("股票型")
    flexible = basic["f_info_firstinveststyle"].fillna("").eq("灵活配置型")
    partial_stock = _contains_partial_stock(basic)
    active_style = stock_type | flexible | partial_stock
    return basic.loc[
        basic["f_info_type"].fillna("").eq("契约型开放式")
        & basic["f_info_isinitial"].eq(1)
        & basic["is_indexfund"].ne(1)
        & active_style
    ].copy()


def _load_portfolio(ctx, dep: MatrixDependency, active_info: pd.DataFrame) -> pd.DataFrame:
    """持仓明细 → 主动权益基金 × 存续期内 × 前十大重仓 (原脚本口径原样)。"""
    active_funds = set(active_info["wind_code"])
    lifecycle = active_info[
        ["wind_code", "f_info_setupdate", "f_info_maturitydate", "f_info_delistdate"]
    ].copy()
    df = ctx.load_raw(dep, loader={"select_columns": list(_PORTFOLIO_COLS)})
    df["wind_code"] = df["wind_code"].astype(str).str.upper()
    df = df[df["wind_code"].isin(active_funds)]
    if df.empty:
        return pd.DataFrame(
            columns=[
                "fundcode",
                "stockcode",
                "reportdate",
                "infopubldate",
                "ratioinnv",
                "stock_value",
                "stock_quantity",
            ]
        )

    df = df.rename(
        columns={
            "wind_code": "fundcode",
            "s_info_stockwindcode": "stockcode",
            "f_prt_enddate": "reportdate",
            "ann_date": "infopubldate",
            "f_prt_stkvaluetonav": "ratioinnv",
            "f_prt_stkvalue": "stock_value",
            "f_prt_stkquantity": "stock_quantity",
        }
    )
    df["fundcode"] = df["fundcode"].astype(str).str.upper()
    df["stockcode"] = df["stockcode"].astype(str).str.upper()
    df["reportdate"] = pd.to_datetime(df["reportdate"], errors="coerce").dt.normalize()
    df["infopubldate"] = pd.to_datetime(df["infopubldate"], errors="coerce").dt.normalize()
    for field in ("ratioinnv", "stock_value", "stock_quantity"):
        df[field] = pd.to_numeric(df[field], errors="coerce")
    df = df.dropna(subset=["fundcode", "stockcode", "reportdate", "infopubldate", "ratioinnv"])
    df = df[df["stockcode"].str.fullmatch(r"\d{6}\.(SH|SZ|BJ)")]
    # 占净值比例口径自适应: 95 分位 > 1 视为百分数, 统一为小数
    if df["ratioinnv"].dropna().abs().quantile(0.95) > 1:
        df["ratioinnv"] = df["ratioinnv"] / 100.0

    lifecycle = lifecycle.rename(
        columns={
            "wind_code": "fundcode",
            "f_info_setupdate": "setup_date",
            "f_info_maturitydate": "maturity_date",
            "f_info_delistdate": "delist_date",
        }
    )
    df = df.merge(lifecycle, on="fundcode", how="left")
    established = df["setup_date"].isna() | (df["reportdate"] >= df["setup_date"])
    before_maturity = df["maturity_date"].isna() | (df["reportdate"] <= df["maturity_date"])
    before_delist = df["delist_date"].isna() | (df["reportdate"] <= df["delist_date"])
    df = df[established & before_maturity & before_delist].copy()

    grouped = (
        df.groupby(["fundcode", "reportdate", "infopubldate", "stockcode"], as_index=False)
        .agg(
            ratioinnv=("ratioinnv", "sum"),
            stock_value=("stock_value", "sum"),
            stock_quantity=("stock_quantity", "sum"),
        )
        .sort_values(
            ["fundcode", "reportdate", "infopubldate", "ratioinnv"],
            ascending=[True, True, True, False],
        )
    )
    grouped["rank_in_fund_period"] = grouped.groupby(
        ["fundcode", "reportdate", "infopubldate"]
    )["ratioinnv"].rank(method="first", ascending=False)
    top = grouped[grouped["rank_in_fund_period"] <= _KEY_STOCK_TOP_N].copy()
    return top.drop(columns=["rank_in_fund_period"]).sort_values(
        ["fundcode", "reportdate", "infopubldate", "stockcode"]
    )


def _period_ann_dates(holdings: pd.DataFrame) -> pd.Series:
    return holdings.groupby("reportdate")["infopubldate"].max().sort_index()


def _stock_hotness(adapter: MatrixAdapter, holdings: pd.DataFrame) -> pd.DataFrame:
    """stock_hot = 持有基金数占比 − 全市场 Wind 总市值占比; 取环比变化 (原脚本原样)。"""
    reportdates = pd.DatetimeIndex(holdings["reportdate"].drop_duplicates().sort_values())
    mv = _dedupe_panel_columns(adapter.load_state_panel(_MARKET_VALUE_MATRIX, calendar=reportdates))
    total_mv = mv.sum(axis=1, min_count=1)
    mv_long = mv.stack(future_stack=True).rename("market_value").reset_index()
    mv_long.columns = ["reportdate", "stockcode", "market_value"]
    mv_long["mv_share"] = mv_long["market_value"] / mv_long["reportdate"].map(total_mv)

    stock_fund_counts = (
        holdings.groupby(["reportdate", "stockcode"])["fundcode"]
        .nunique()
        .rename("holding_fund_count")
        .reset_index()
    )
    period_fund_counts = holdings.groupby("reportdate")["fundcode"].nunique()
    stock_fund_counts["holding_fund_share"] = (
        stock_fund_counts["holding_fund_count"]
        / stock_fund_counts["reportdate"].map(period_fund_counts)
    )
    hot = stock_fund_counts.merge(
        mv_long[["reportdate", "stockcode", "mv_share"]],
        on=["reportdate", "stockcode"],
        how="left",
    )
    hot = hot.dropna(subset=["mv_share"])
    hot["stock_hot"] = hot["holding_fund_share"] - hot["mv_share"]
    hot = hot.sort_values(["stockcode", "reportdate"])
    hot["delta_stock_hot"] = hot.groupby("stockcode")["stock_hot"].diff()
    return hot.dropna(subset=["delta_stock_hot"])


def _fund_t_scores(holdings: pd.DataFrame, hot: pd.DataFrame) -> pd.DataFrame:
    """基金 T 分: IFL raw = W(t-1) · Δstock_hot(t), MA3 (原脚本原样)。"""
    fund_periods = (
        holdings[["fundcode", "reportdate"]]
        .drop_duplicates()
        .sort_values(["fundcode", "reportdate"])
    )
    fund_periods["next_reportdate"] = fund_periods.groupby("fundcode")["reportdate"].shift(-1)
    prev_holdings = holdings.merge(fund_periods, on=["fundcode", "reportdate"], how="left")
    prev_holdings = prev_holdings.dropna(subset=["next_reportdate"])
    prev_holdings["next_reportdate"] = pd.to_datetime(prev_holdings["next_reportdate"]).dt.normalize()

    contrib = prev_holdings.merge(
        hot[["reportdate", "stockcode", "delta_stock_hot"]].rename(
            columns={"reportdate": "next_reportdate"}
        ),
        on=["next_reportdate", "stockcode"],
        how="left",
    )
    contrib = contrib.dropna(subset=["delta_stock_hot", "ratioinnv"])
    contrib["iflt_raw"] = contrib["ratioinnv"] * contrib["delta_stock_hot"]
    raw_score = (
        contrib.groupby(["fundcode", "next_reportdate"])["iflt_raw"]
        .sum()
        .rename("iflt_raw")
        .reset_index()
        .rename(columns={"next_reportdate": "reportdate"})
        .sort_values(["fundcode", "reportdate"])
    )

    raw_score["t_leading_score"] = (
        raw_score.groupby("fundcode")["iflt_raw"]
        .rolling(3, min_periods=1)
        .mean()
        .reset_index(level=0, drop=True)
    )
    ann_dates = _period_ann_dates(holdings)
    raw_score["infopubldate"] = raw_score["reportdate"].map(ann_dates)
    raw_score["fund_symbol"] = raw_score["fundcode"]
    return raw_score.dropna(subset=["infopubldate", "t_leading_score"])


def _build_deltas(holdings: pd.DataFrame) -> pd.DataFrame:
    """基金相邻披露期持仓权重显著变化 (旧脚本逐基金逐期 python 循环的矢量化等价)。

    旧实现对每基金按 (reportdate, infopubldate) 升序取相邻期, 在两期股票**并集**上
    fillna(0) 相减。矢量化: 期序号 _k = 每基金披露期 cumcount; 当期 (_k) 与上一期
    (_k-1 平移到 _k) 按 (fundcode, _k, stockcode) 外连接 (外连接 = 并集), 缺席侧
    填 0 相减; 上一期行限制 _k ≤ 该基金最大期号 (旧循环止于最后一期)。差值逐位一致
    (同 float64 操作数同序相减); 行序按 (fundcode, reportdate, infopubldate,
    stockcode) 稳定排序 = 旧循环发射顺序 (基金升序 × 期升序 × 并集股票升序,
    键唯一故全序确定), 保证下游 groupby 浮点求和顺序不变。
    """
    empty = pd.DataFrame(
        columns=["fundcode", "reportdate", "infopubldate", "stockcode", "delta_ratioinnv"]
    )
    if holdings.empty:
        return empty
    periods = (
        holdings[["fundcode", "reportdate", "infopubldate"]]
        .drop_duplicates()
        .sort_values(["fundcode", "reportdate", "infopubldate"])
        .reset_index(drop=True)
    )
    periods["_k"] = periods.groupby("fundcode").cumcount()
    pos = holdings[["fundcode", "reportdate", "infopubldate", "stockcode", "ratioinnv"]].merge(
        periods, on=["fundcode", "reportdate", "infopubldate"], how="left"
    )
    cur = pos.loc[pos["_k"] > 0, ["fundcode", "_k", "stockcode", "ratioinnv"]]
    last_k = periods.groupby("fundcode")["_k"].max()
    prev = pos[["fundcode", "_k", "stockcode", "ratioinnv"]].copy()
    prev["_k"] = prev["_k"] + 1
    prev = prev[prev["_k"] <= prev["fundcode"].map(last_k)]
    pair = cur.merge(prev, on=["fundcode", "_k", "stockcode"], how="outer", suffixes=("", "_prev"))
    if pair.empty:
        return empty
    pair["delta_ratioinnv"] = pair["ratioinnv"].fillna(0.0) - pair["ratioinnv_prev"].fillna(0.0)
    deltas = pair.merge(periods, on=["fundcode", "_k"], how="left").sort_values(
        ["fundcode", "reportdate", "infopubldate", "stockcode"], kind="mergesort"
    )
    deltas = deltas[
        ["fundcode", "reportdate", "infopubldate", "stockcode", "delta_ratioinnv"]
    ].reset_index(drop=True)
    deltas = deltas[deltas["delta_ratioinnv"].abs() >= _SIGNIFICANT_DELTA_THRESHOLD]
    deltas = deltas[deltas["delta_ratioinnv"] != 0]
    deltas["delta_w"] = np.where(deltas["delta_ratioinnv"] > 0, 1.0, -1.0)
    return deltas


def _industry_code_to_index_symbol(adapter: MatrixAdapter) -> dict[int, str]:
    """中信一级行业代码 → 行业指数 symbol 静态映射 (旧逐项 dict 循环的矢量化等价)。"""
    mapping = adapter.get_matrix(_INDEX_INDUSTRY_MAP_MATRIX, warn_stale=False).iloc[0]
    s = mapping.dropna()
    return dict(zip(pd.to_numeric(s).astype("int64").tolist(), s.index.astype(str).tolist(), strict=True))


def _attach_industry(adapter: MatrixAdapter, deltas: pd.DataFrame) -> pd.DataFrame:
    if deltas.empty:
        return deltas.assign(industry_index_code=pd.Series(dtype="object"))

    dates = pd.DatetimeIndex(deltas["infopubldate"].drop_duplicates().sort_values())
    stocks = sorted(deltas["stockcode"].drop_duplicates().astype(str))
    industry_panel = adapter.load_state_panel(
        _INDUSTRY_STATE_MATRIX,
        calendar=dates,
        universe=stocks,
    )
    industry_panel = _dedupe_panel_columns(industry_panel).dropna(axis=1, how="all")

    long_industry = (
        industry_panel.stack(future_stack=True)
        .rename("firstindustrycode")
        .reset_index()
    )
    long_industry.columns = ["infopubldate", "stockcode", "firstindustrycode"]
    long_industry["firstindustrycode"] = pd.to_numeric(
        long_industry["firstindustrycode"], errors="coerce"
    )
    code_to_index = _industry_code_to_index_symbol(adapter)
    long_industry["industry_index_code"] = (
        long_industry["firstindustrycode"].round().astype("Int64").map(code_to_index)
    )

    merged = deltas.merge(long_industry, on=["infopubldate", "stockcode"], how="left")
    return merged.dropna(subset=["industry_index_code"])


def _industry_t_scores(
    adapter: MatrixAdapter, holdings: pd.DataFrame, fund_scores: pd.DataFrame
) -> pd.DataFrame:
    """行业 T 分 = mean(delta_w × 基金 T 分) (原脚本原样)。"""
    deltas = _build_deltas(holdings)
    mapped = _attach_industry(adapter, deltas)
    if mapped.empty:
        return pd.DataFrame(
            columns=["infopubldate", "reportdate", "industry_index_code", "t_leading_score"]
        )

    joined = mapped.merge(
        fund_scores[["fundcode", "reportdate", "t_leading_score"]],
        on=["fundcode", "reportdate"],
        how="left",
    )
    joined = joined.dropna(subset=["t_leading_score"])
    joined["signed_fund_score"] = joined["delta_w"] * joined["t_leading_score"]
    ann_dates = _period_ann_dates(holdings)
    grouped = (
        joined.groupby(["reportdate", "industry_index_code"])
        .agg(
            t_leading_score=("signed_fund_score", "mean"),
            contributing_funds=("fundcode", "nunique"),
        )
        .reset_index()
    )
    grouped["infopubldate"] = grouped["reportdate"].map(ann_dates)
    return grouped.dropna(subset=["infopubldate"]).sort_values(
        ["infopubldate", "industry_index_code"]
    )


class TeamFundTLeadingScoreMatrix(BaseMatrix):
    """TEAM p21 领先效应 T 因子 (双产出: 基金 / 中信一级行业)。

    公式 (原脚本口径):
        stock_hot(t) = 持有基金数占比(t) − Wind 全市场总市值占比(t)
        IFL_raw(fund, t) = Σ_stock W(fund, t-1) × Δstock_hot(t)
        fund t_leading_score = MA3(IFL_raw)
        industry t_leading_score = mean_fund(delta_w × fund_score),
          delta_w = sign(显著调仓 |Δratioinnv| ≥ 0.05)
    """

    matrix_name = "wind_cn_fund_portfolio_quarterly_t_leading_score"
    matrix_class = "raw_direct"  # 对齐现存 .md §1 (matrix 类型: raw_direct)
    source = "wind"
    author = "panyue"
    form = "OTV"
    raw_cache_dir = "wind/cn_fund_stock_portfolio"
    matrix_source = "wind.cn_fund_stock_portfolio + wind.cn_fund_basicinfo + wind stock valuation"
    transform_desc = _team_transform_desc("t_leading_score")
    scope = "Wind A 方案公募主动权益基金 / 中信一级行业"
    adjusted = "not applicable"
    frequency = "quarterly disclosure event OTV"
    known_limitations = (
        "这是 TEAM 策略派生矩阵, 不是基础 raw-state matrix; 基础事实源为 wind_cn_fund_stock_portfolio_ootv_long",
        "基金基本信息为 snapshot, active equity 样本无法历史回溯基金类型迁移",
        "Wind 持仓表缺少 Gild serialnumber, 前十大重仓用本期持仓占净值比例排序取得",
        "Wind 未提供 Gild maincode, 重复份额治理使用 f_info_isinitial=1",
        "stock_hot 市值占比使用 Wind s_dq_mv, 是否等同原文流通市值需在 align 审查",
    )
    # ★ outputs 内联字面量调用 (AST 分派/投影按产出名命中的前提, 禁改回生成式)
    outputs = (
        _team_output("wind_cn_fund_portfolio_quarterly_t_leading_score", "fund t_leading_score"),
        _team_output(
            "wind_cn_eq_industry_fund_portfolio_quarterly_t_leading_score",
            "industry mean(delta_w * fund t_leading_score)",
        ),
    )
    dependencies = (
        MatrixDependency(
            ref=".data/raw/wind/cn_fund_stock_portfolio",
            ref_type="raw",
            fields=_PORTFOLIO_COLS,
        ),
        MatrixDependency(
            ref=".data/raw/wind/cn_fund_basicinfo",
            ref_type="raw",
            fields=_BASICINFO_COLS,
        ),
        MatrixDependency(ref=_MARKET_VALUE_MATRIX, ref_type="matrix"),
        MatrixDependency(ref=_INDUSTRY_STATE_MATRIX, ref_type="matrix"),
        MatrixDependency(ref=_INDEX_INDUSTRY_MAP_MATRIX, ref_type="matrix"),
    )

    def build(self, ctx):
        # 上游 matrix 读取与旧脚本一致: MatrixAdapter(code_style=wind, auto_update=False)
        adapter = MatrixAdapter(ctx.matrix_root, code_style="wind", auto_update=False)
        active_info = _load_active_equity_fund_info(ctx, self.dependencies[1])
        holdings = _load_portfolio(ctx, self.dependencies[0], active_info)
        hot = _stock_hotness(adapter, holdings) if not holdings.empty else pd.DataFrame()
        fund_scores = _fund_t_scores(holdings, hot) if not hot.empty else pd.DataFrame()
        industry_scores = (
            _industry_t_scores(adapter, holdings, fund_scores)
            if not fund_scores.empty
            else pd.DataFrame()
        )

        # 成形与旧 build_from_raw 同链: OTVHandler.fit (显式 symbols) + normalize_columns
        handler = OTVHandler()
        fund_name, industry_name = (out.matrix_name for out in self.outputs)
        fund_symbols = sorted(fund_scores["fund_symbol"].drop_duplicates().astype(str))
        fund_wide = handler.fit(
            fund_scores,
            {
                "date_col": "infopubldate",
                "ann_date_col": "infopubldate",
                "biz_date_col": "reportdate",
                "symbol_col": "fund_symbol",
                "field": "t_leading_score",
                "symbols": fund_symbols,
            },
        )
        industry_symbols = [f"CI005{i:03d}" for i in range(1, 31)]  # 中信一级 30 行业指数
        industry_wide = handler.fit(
            industry_scores,
            {
                "date_col": "infopubldate",
                "ann_date_col": "infopubldate",
                "biz_date_col": "reportdate",
                "symbol_col": "industry_index_code",
                "field": "t_leading_score",
                "symbols": industry_symbols,
            },
        )
        return {
            fund_name: normalize_columns(fund_wide, parse_asset_cat(fund_name)),
            industry_name: normalize_columns(industry_wide, parse_asset_cat(industry_name)),
        }
