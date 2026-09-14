"""聚源美股 FactSet 财务竖表 (us_eq_stock_fininfo/{bs,is,cf,derived}) → 两层 matrix。

## 为什么是两层 (us_cmm_research r3 会计特征, 2026-09-12)

- **PIT 真值层** `*_bs_pit_<item>` / `*_is_q_<item>` / `*_derived_pit_<item>` / `*_derived_q_<item>`:
  一科目一 matrix, MultiIndex(ann=infopubldate, biz=报告期月末) × chain_id, 保留全部披露版本
  (更正报告为同 biz 的更晚 ann)。存量科目取 季/年/中期/更正年度 报告行 (期末值相同), 流量科目只取
  **季度报告 (reporttype=31) 行 = 单季值** (含第四季度单季, 期初 = 上季末)。
- **月末 as-of 消费层** `*_1m_<item>_last` (存量: 最新可见报告期的值) / `*_1m_<item>_ttm` (流量:
  最近 4 个连续单季之和, JKP §6.3 年化口径) / `*_1m_<stmt>_age_days` (最新可见报告期距月末天数):
  index = MultiIndex(ann=biz=美股最后交易日), 列 chain_id。**首次公告值** (as-reported, 不吸收后续
  更正)。这是因子唯一消费入口: 月频因子用 Dependency(window≈N 个交易日) 即可取到 t 与 t−12m 的状态,
  不必把整段 PIT 历史 (万行 × 万列) 搬进 calc。

  月末 as-of 是把「公告日 ≤ T」的 PIT 切片预先按美股月末采样, 不是研究特征 (无截面处理 / 无滚动统计
  之外的加工); TTM 是会计年化 (JKP 对季报的标准处理), 与 A 股供应商 TTM 表同位。

## 口径要点 (详见 .data/raw/gild_legacy/us_eq_stock_fininfo/README.md)

- 只取 `currencyunit=1000` (美元); innercode → chain_id 经 gild_us_eq_stock_chain_lineage (一一映射),
  不在链谱系的 innercode (ADR / 非主板 / 外国发行人) 丢弃。
- 同一报告期常有两种 `enddate` (财年自然期末 02-27 与月末规整 02-28, 值相同), 统一规整到月末去重。
- derived 表没有 `infopubldate`: 借同 (innercode, enddate) 的 bs 总资产 / is 营收行的**最早**公告日
  (2012 年实测 98.9% 可借); 衍生值可能按重述重算, 消费 SPEC 标 [数据妥协]。
- `orinamesubject` 不可靠 (UFI000000028 同码两名), 全部按 itemcode 取数。
- 2017 年以前 FactSet 只回填核心科目 (bs 7 / is 6 / cf 0 / derived 26); 本模块只建 2010 起就有值的科目。
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from quant_core.matrix import BaseMatrix, MatrixDependency, MatrixOutput

RAW_BS = ".data/raw/gild_legacy/us_eq_stock_fininfo/bs"
RAW_IS = ".data/raw/gild_legacy/us_eq_stock_fininfo/is"
RAW_CF = ".data/raw/gild_legacy/us_eq_stock_fininfo/cf"
RAW_DERIVED = ".data/raw/gild_legacy/us_eq_stock_fininfo/derived"
SQL_BS, SQL_IS, SQL_CF, SQL_DERIVED = (
    "gild/us_eq_stock_fininfo/bs", "gild/us_eq_stock_fininfo/is",
    "gild/us_eq_stock_fininfo/cf", "gild/us_eq_stock_fininfo/derived",
)
LINEAGE = "gild_us_eq_stock_chain_lineage"
CALENDAR = "gild_us_all_market_trading_calendar_1d_is_open"

USD = 1000
RT_INTERIM, RT_ANNUAL, RT_CUM, RT_QUARTER, RT_ANNUAL_CORR, RT_CUM_CORR = 3, 5, 30, 31, 32, 34
STOCK_REPORT_TYPES = (RT_QUARTER, RT_ANNUAL, RT_INTERIM, RT_ANNUAL_CORR)   # 期末存量: 各类报表的期末值相同
FLOW_REPORT_TYPES = (RT_QUARTER,)                                          # 单季流量: 只认季度报告行
FLOW_SPAN_DAYS = (60, 120)         # 单季期间跨度合法范围 (begindate 非空时校验)
TTM_SPAN_DAYS = (240, 300)         # 4 个连续单季: 首末报告期相距 ≈ 9 个月
FIRST_MONTH = "2010-01"            # 消费层起点 (raw 报告期自 2010-01 起)

BS_STOCK_ITEMS = {
    "UMI000000021": "total_assets",
    "UMI000000041": "common_equity",
    "UMI000000048": "total_equity",
    "UMI000000005": "receivables",
    "UMI000000009": "inventories",
}
IS_FLOW_ITEMS = {
    "UMI000000051": "sales",
    "UMI000000068": "net_income",
    "UMI000000070": "net_income_incl_disc",
}
DERIVED_STOCK_ITEMS = {
    "UFI000000006": "total_liabilities",
    "UDI000000010": "current_ratio",
    "UDI000000011": "quick_ratio",
    "UDI000000019": "total_debt_pct_assets",
}
DERIVED_FLOW_ITEMS = {
    "UFI000000016": "cogs",
    "UFI000000029": "ocf",
    "UFI000000023": "ni_avail_common",
}
RAW_FIELDS = ("innercode", "infopubldate", "enddate", "begindate", "reporttype", "itemcode", "currencyunit", "datavalue")
RAW_FIELDS_DERIVED = ("innercode", "enddate", "begindate", "reporttype", "itemcode", "currencyunit", "datavalue")


# ---------------------------------------------------------------------------
# 取数 (DuckDB 长表) 与规整
# ---------------------------------------------------------------------------
def _sql_in(codes) -> str:
    return ", ".join(f"'{c}'" for c in codes)


def _query_statement(ctx, table: str, items: dict[str, str], report_types: tuple[int, ...]) -> pd.DataFrame:
    return ctx.sql(
        f"""
        SELECT innercode, infopubldate, enddate, begindate, reporttype, itemcode, datavalue
        FROM t
        WHERE itemcode IN ({_sql_in(items)})
          AND currencyunit = {USD}
          AND datavalue IS NOT NULL
          AND infopubldate IS NOT NULL
          AND reporttype IN ({_sql_in(report_types)})
        """,
        t=table,
    )


def _query_derived(ctx, items: dict[str, str], report_types: tuple[int, ...]) -> pd.DataFrame:
    """derived 无公告日: 借同 (innercode, enddate) 的 bs 总资产 / is 营收 行的最早 infopubldate。"""
    return ctx.sql(
        f"""
        WITH pub AS (
            SELECT innercode, enddate, MIN(infopubldate) AS infopubldate FROM (
                SELECT innercode, enddate, infopubldate FROM bs
                 WHERE itemcode = 'UMI000000021' AND infopubldate IS NOT NULL
                UNION ALL
                SELECT innercode, enddate, infopubldate FROM inc
                 WHERE itemcode = 'UMI000000051' AND infopubldate IS NOT NULL
            ) GROUP BY innercode, enddate
        )
        SELECT d.innercode, pub.infopubldate, d.enddate, d.begindate, d.reporttype, d.itemcode, d.datavalue
        FROM derived d
        JOIN pub ON pub.innercode = d.innercode AND pub.enddate = d.enddate
        WHERE d.itemcode IN ({_sql_in(items)})
          AND d.currencyunit = {USD}
          AND d.datavalue IS NOT NULL
          AND d.reporttype IN ({_sql_in(report_types)})
        """,
        derived=SQL_DERIVED, bs=SQL_BS, inc=SQL_IS,
    )


def _lineage_map(ctx) -> pd.Series:
    lin = ctx.load_matrix(LINEAGE)
    ic = pd.to_numeric(lin["innercode"], errors="coerce")
    frame = pd.DataFrame({"innercode": ic, "chain_id": lin["chain_id"].astype(str)}).dropna()
    frame["innercode"] = frame["innercode"].astype("int64")
    return frame.drop_duplicates("innercode").set_index("innercode")["chain_id"]


def _month_ends(ctx) -> pd.DatetimeIndex:
    cal = ctx.load_matrix(CALENDAR)
    idx = cal.index
    level = idx.get_level_values(0) if isinstance(idx, pd.MultiIndex) else idx   # get_matrix 默认已折叠为单层日期 index
    days = pd.DatetimeIndex(level).normalize().unique().sort_values()
    days = days[days >= pd.Timestamp(FIRST_MONTH)]
    ends = pd.Series(days).groupby(days.to_period("M")).max()
    return pd.DatetimeIndex(ends.values).astype("datetime64[ns]")


def _normalize(df: pd.DataFrame, ic2chain: pd.Series, items: dict[str, str], *, flow: bool) -> pd.DataFrame:
    """长表规整: chain 映射 / 月末 biz / 流量期间跨度校验 / 列名。"""
    out = df.copy()
    out["innercode"] = pd.to_numeric(out["innercode"], errors="coerce")
    out = out.dropna(subset=["innercode"])
    out["chain_id"] = out["innercode"].astype("int64").map(ic2chain)
    out = out.dropna(subset=["chain_id"])
    out["infopubldate"] = pd.to_datetime(out["infopubldate"]).dt.normalize().astype("datetime64[ns]")
    end = pd.to_datetime(out["enddate"]).dt.normalize().astype("datetime64[ns]")
    out["biz"] = (end + pd.offsets.MonthEnd(0)).astype("datetime64[ns]")   # DuckDB 返回 [us] 精度, 统一为 [ns] 以便 merge_asof
    if flow:
        begin = pd.to_datetime(out["begindate"]).dt.normalize().astype("datetime64[ns]")
        span = (end - begin).dt.days
        ok = begin.isna() | span.between(*FLOW_SPAN_DAYS)
        out = out[ok]
    out = out[out["infopubldate"] >= out["biz"]]          # 公告不得早于报告期 (PIT 契约)
    out["item"] = out["itemcode"].map(items)
    out["datavalue"] = pd.to_numeric(out["datavalue"], errors="coerce")
    out = out.dropna(subset=["item", "datavalue"])
    # 同 (chain, ann, biz) 多行: 更正报告 (32) 排在 季(31)/年(5)/中期(3) 之后, to_pit agg=last 取更正值
    out["reporttype"] = pd.to_numeric(out["reporttype"], errors="coerce")
    return out.sort_values(["item", "chain_id", "infopubldate", "biz", "reporttype"]).reset_index(drop=True)


def _pit_frames(ctx, long: pd.DataFrame, prefix: str, items: dict[str, str]) -> dict[str, pd.DataFrame]:
    frames = {}
    for code, item in items.items():
        part = long[long["item"] == item]
        if part.empty:
            continue
        frames[f"{prefix}_{item}"] = ctx.to_pit(part, symbol="chain_id", value="datavalue",
                                                ann_date="infopubldate", biz_date="biz", agg="last")
    return frames


# ---------------------------------------------------------------------------
# 月末 as-of 状态 (首次公告值), 全矢量: 按公告时间轴 cummax(biz) 得状态序列 → merge_asof 到月末
# ---------------------------------------------------------------------------
def _first_publication(long: pd.DataFrame) -> pd.DataFrame:
    first = long.sort_values(["item", "chain_id", "biz", "infopubldate"])
    return first.drop_duplicates(["item", "chain_id", "biz"], keep="first")


def _state_timeline(rows: pd.DataFrame, value_col: str) -> pd.DataFrame:
    """rows: 单一 item, 列 chain_id / infopubldate / biz / value_col。
    返回按 (chain_id, infopubldate) 排序的状态点: 在该公告时刻, 「已可见的最新报告期」的值与报告期。"""
    r = rows.sort_values(["chain_id", "infopubldate", "biz"]).reset_index(drop=True)
    run_biz = r.groupby("chain_id")["biz"].cummax()
    is_new = r["biz"].eq(run_biz)                                   # 本行刷新了最新报告期
    r["state_value"] = np.where(is_new, r[value_col], np.nan)
    r["state_biz"] = np.where(is_new, r["biz"], np.datetime64("NaT"))
    r["state_value"] = r.groupby("chain_id")["state_value"].ffill()
    r["state_biz"] = pd.to_datetime(r.groupby("chain_id")["state_biz"].ffill()).astype("datetime64[ns]")
    # 同 chain 同公告日多点只留最后 (更大 biz)
    r = r.drop_duplicates(["chain_id", "infopubldate"], keep="last")
    return r[["chain_id", "infopubldate", "state_value", "state_biz"]]


def _asof_monthly(timeline: pd.DataFrame, month_ends: pd.DatetimeIndex) -> tuple[pd.DataFrame, pd.DataFrame]:
    """状态序列 → 月末 (ann=biz=月末交易日) × chain 宽表 (值, 报告期龄天数)。"""
    chains = np.sort(timeline["chain_id"].unique())
    left = pd.DataFrame({"T": np.repeat(month_ends.values.astype("datetime64[ns]"), len(chains)), "chain_id": np.tile(chains, len(month_ends))})
    left = left.sort_values(["T", "chain_id"]).reset_index(drop=True)
    right = timeline.rename(columns={"infopubldate": "T"}).sort_values(["T", "chain_id"])
    right["T"] = right["T"].astype("datetime64[ns]")
    merged = pd.merge_asof(left, right, on="T", by="chain_id", direction="backward")
    value = merged.pivot(index="T", columns="chain_id", values="state_value")
    age = (merged["T"] - merged["state_biz"]).dt.days.astype("float64")
    age_df = pd.DataFrame({"T": merged["T"], "chain_id": merged["chain_id"], "age": age}).pivot(index="T", columns="chain_id", values="age")
    return _as_state_matrix(value), _as_state_matrix(age_df)


def _as_state_matrix(wide: pd.DataFrame) -> pd.DataFrame:
    wide = wide.sort_index().sort_index(axis=1)
    wide.columns = pd.Index([str(c) for c in wide.columns], name=None)
    idx = pd.DatetimeIndex(wide.index)
    wide.index = pd.MultiIndex.from_arrays([idx, idx], names=["ann_date", "biz_date"])
    return wide.astype("float64")


def _ttm_rows(first: pd.DataFrame) -> pd.DataFrame:
    """单季首次公告值 → 每个报告期的 TTM (该季 + 前 3 个连续单季), 可见日 = 4 期公告日的最大值。
    非连续 (首末报告期相距不在 240–300 天) 或前 3 期晚于本期公告 (乱序披露) → 该期 TTM 为 NaN。"""
    r = first.sort_values(["chain_id", "biz"]).reset_index(drop=True)
    g = r.groupby("chain_id")
    v = r["datavalue"]
    ttm = v + g["datavalue"].shift(1) + g["datavalue"].shift(2) + g["datavalue"].shift(3)
    span = (r["biz"] - g["biz"].shift(3)).dt.days
    pub_max = pd.concat([r["infopubldate"], g["infopubldate"].shift(1), g["infopubldate"].shift(2), g["infopubldate"].shift(3)], axis=1).max(axis=1)
    ok = span.between(*TTM_SPAN_DAYS) & (pub_max == r["infopubldate"])
    r["ttm"] = ttm.where(ok)
    return r[["chain_id", "infopubldate", "biz", "ttm"]].dropna(subset=["ttm"])


def _monthly_frames(long: pd.DataFrame, month_ends: pd.DatetimeIndex, prefix_1m: str, items: dict[str, str],
                    *, flow: bool, age_name: str | None) -> dict[str, pd.DataFrame]:
    frames: dict[str, pd.DataFrame] = {}
    first = _first_publication(long)
    age_frame = None
    for code, item in items.items():
        part = first[first["item"] == item]
        if part.empty:
            continue
        if flow:
            # 最新单季 (首次公告值): 季度盈利惊喜 / 季度 ROE 等特征用
            q_value, _ = _asof_monthly(_state_timeline(part, "datavalue"), month_ends)
            frames[f"{prefix_1m}_{item}_q"] = q_value
            rows = _ttm_rows(part)
            timeline = _state_timeline(rows, "ttm")
            name = f"{prefix_1m}_{item}_ttm"
        else:
            timeline = _state_timeline(part, "datavalue")
            name = f"{prefix_1m}_{item}_last"
        value, age = _asof_monthly(timeline, month_ends)
        frames[name] = value
        if age_frame is None:
            age_frame = age
    if age_name and age_frame is not None:
        frames[age_name] = age_frame
    return frames


def _common_limitations(extra: tuple[str, ...] = ()) -> tuple[str, ...]:
    return (
        "只取 currencyunit=1000 (美元) 行; innercode 经 gild_us_eq_stock_chain_lineage 映射为 chain_id, 不在链谱系者丢弃。",
        "同一报告期的两种 enddate (财年自然期末 / 月末规整) 统一规整到月末 (biz_date), 同 (ann, biz) 多行按 季/年/中期/更正年度 顺序取最后 (更正值)。",
        "2017 年以前 FactSet 只回填核心科目, 本模块只建 2010 起就有值的科目; 全科目 (含现金流量表) 自 2017 起才可用。",
        "月末 as-of 层 (*_1m_*) 取每个报告期的首次公告值 (as-reported), 不吸收后续更正; 报告期龄 (*_age_days) 供消费端做过期剔除 (建议 > 400 天视为缺失)。",
        *extra,
    )


def _out(name: str, **md) -> MatrixOutput:
    return MatrixOutput(name, md_overrides=md)


_M1_DESC = "月末 (美股最后交易日) as-of 状态: index ann=biz=月末, 值 = 公告日 ≤ 月末的最新报告期的首次公告值"
_TTM_DESC = "月末 (美股最后交易日) as-of 状态: 值 = 公告日 ≤ 月末的最新报告期及其前 3 个连续单季之和 (TTM, 首次公告值)"
_AGE_DESC = "月末 as-of: 最新可见报告期距月末的天数 (过期剔除用)"
_Q_DESC = "月末 (美股最后交易日) as-of 状态: 值 = 公告日 ≤ 月末的最新单季 (季度报告行) 的首次公告值"


class GildUsEqStockFininfoBsMatrix(BaseMatrix):
    """资产负债表核心存量科目: PIT 真值层 (bs_pit_*) + 月末 as-of 消费层 (1m_*_last, 1m_bs_age_days)。"""

    matrix_name = "gild_us_eq_stock_fininfo_bs_pit_total_assets"
    source = "gild"
    author = "panyue"
    matrix_source = "gild.us_eq_stock_fininfo/bs (FS_USBalanceSheet 竖表) + gild_us_eq_stock_chain_lineage + 美股交易日历"
    transform_desc = "OTV dual index PIT: ann=infopubldate, biz=报告期月末; 存量科目取 季/年/中期/更正年度 报告行; 值 = 美元原始单位"
    scope = "美股主板普通股 (gild chain 轴)"
    adjusted = "not applicable"
    frequency = "1q"
    time_range_col = "ann_date"
    known_limitations = _common_limitations()
    outputs = (
        _out("gild_us_eq_stock_fininfo_bs_pit_total_assets"),
        _out("gild_us_eq_stock_fininfo_bs_pit_common_equity", transform_desc="OTV dual index PIT: 普通股权益 (账面权益 BE), 口径同 total_assets"),
        _out("gild_us_eq_stock_fininfo_bs_pit_total_equity", transform_desc="OTV dual index PIT: 总权益 (含少数股东), 口径同 total_assets"),
        _out("gild_us_eq_stock_fininfo_bs_pit_receivables", transform_desc="OTV dual index PIT: 短期应收, 口径同 total_assets"),
        _out("gild_us_eq_stock_fininfo_bs_pit_inventories", transform_desc="OTV dual index PIT: 存货, 口径同 total_assets"),
        _out("gild_us_eq_stock_fininfo_1m_total_assets_last", transform_desc=_M1_DESC, frequency="1m"),
        _out("gild_us_eq_stock_fininfo_1m_common_equity_last", transform_desc=_M1_DESC, frequency="1m"),
        _out("gild_us_eq_stock_fininfo_1m_total_equity_last", transform_desc=_M1_DESC, frequency="1m"),
        _out("gild_us_eq_stock_fininfo_1m_receivables_last", transform_desc=_M1_DESC, frequency="1m"),
        _out("gild_us_eq_stock_fininfo_1m_inventories_last", transform_desc=_M1_DESC, frequency="1m"),
        _out("gild_us_eq_stock_fininfo_1m_bs_age_days", transform_desc=_AGE_DESC + " (以总资产行为准)", frequency="1m"),
    )
    dependencies = (
        MatrixDependency(ref=RAW_BS, ref_type="raw", fields=RAW_FIELDS),
        MatrixDependency(ref=LINEAGE, ref_type="matrix"),
        MatrixDependency(ref=CALENDAR, ref_type="matrix"),
    )

    def build(self, ctx):
        ic2chain = _lineage_map(ctx)
        month_ends = _month_ends(ctx)
        long = _normalize(_query_statement(ctx, SQL_BS, BS_STOCK_ITEMS, STOCK_REPORT_TYPES), ic2chain, BS_STOCK_ITEMS, flow=False)
        frames = _pit_frames(ctx, long, "gild_us_eq_stock_fininfo_bs_pit", BS_STOCK_ITEMS)
        frames.update(_monthly_frames(long, month_ends, "gild_us_eq_stock_fininfo_1m", BS_STOCK_ITEMS, flow=False,
                                      age_name="gild_us_eq_stock_fininfo_1m_bs_age_days"))
        return frames


class GildUsEqStockFininfoIsMatrix(BaseMatrix):
    """利润表核心流量科目: 单季 PIT 真值层 (is_q_*) + 月末 as-of TTM 消费层 (1m_*_ttm, 1m_is_age_days)。"""

    matrix_name = "gild_us_eq_stock_fininfo_is_q_sales"
    source = "gild"
    author = "panyue"
    matrix_source = "gild.us_eq_stock_fininfo/is (FS_USIncomeState 竖表) + gild_us_eq_stock_chain_lineage + 美股交易日历"
    transform_desc = "OTV dual index PIT: ann=infopubldate, biz=报告期月末; 只取季度报告 (reporttype=31) 行 = 单季值 (含 Q4 单季), 期间跨度 60–120 天; 美元原始单位"
    scope = "美股主板普通股 (gild chain 轴)"
    adjusted = "not applicable"
    frequency = "1q"
    time_range_col = "ann_date"
    known_limitations = _common_limitations((
        "TTM (*_1m_*_ttm) = 最新可见单季 + 前 3 个连续单季 (首末报告期相距 240–300 天) 之和, 缺季或乱序披露时为 NaN, 不用累计报告差分补季。",
    ))
    outputs = (
        _out("gild_us_eq_stock_fininfo_is_q_sales"),
        _out("gild_us_eq_stock_fininfo_is_q_net_income", transform_desc="OTV dual index PIT 单季: 合并净利润, 口径同 sales"),
        _out("gild_us_eq_stock_fininfo_is_q_net_income_incl_disc", transform_desc="OTV dual index PIT 单季: 含终止经营净利润, 口径同 sales"),
        _out("gild_us_eq_stock_fininfo_1m_sales_ttm", transform_desc=_TTM_DESC, frequency="1m"),
        _out("gild_us_eq_stock_fininfo_1m_net_income_ttm", transform_desc=_TTM_DESC, frequency="1m"),
        _out("gild_us_eq_stock_fininfo_1m_net_income_incl_disc_ttm", transform_desc=_TTM_DESC, frequency="1m"),
        _out("gild_us_eq_stock_fininfo_1m_sales_q", transform_desc=_Q_DESC, frequency="1m"),
        _out("gild_us_eq_stock_fininfo_1m_net_income_q", transform_desc=_Q_DESC, frequency="1m"),
        _out("gild_us_eq_stock_fininfo_1m_net_income_incl_disc_q", transform_desc=_Q_DESC, frequency="1m"),
        _out("gild_us_eq_stock_fininfo_1m_is_age_days", transform_desc=_AGE_DESC + " (以营收 TTM 行为准)", frequency="1m"),
    )
    dependencies = (
        MatrixDependency(ref=RAW_IS, ref_type="raw", fields=RAW_FIELDS),
        MatrixDependency(ref=LINEAGE, ref_type="matrix"),
        MatrixDependency(ref=CALENDAR, ref_type="matrix"),
    )

    def build(self, ctx):
        ic2chain = _lineage_map(ctx)
        month_ends = _month_ends(ctx)
        long = _normalize(_query_statement(ctx, SQL_IS, IS_FLOW_ITEMS, FLOW_REPORT_TYPES), ic2chain, IS_FLOW_ITEMS, flow=True)
        frames = _pit_frames(ctx, long, "gild_us_eq_stock_fininfo_is_q", IS_FLOW_ITEMS)
        frames.update(_monthly_frames(long, month_ends, "gild_us_eq_stock_fininfo_1m", IS_FLOW_ITEMS, flow=True,
                                      age_name="gild_us_eq_stock_fininfo_1m_is_age_days"))
        return frames


class GildUsEqStockFininfoDerivedMatrix(BaseMatrix):
    """衍生表核心科目 (借同期报表公告日): 存量 PIT (derived_pit_*) / 单季 PIT (derived_q_*) + 月末 as-of 消费层。"""

    matrix_name = "gild_us_eq_stock_fininfo_derived_pit_total_liabilities"
    source = "gild"
    author = "panyue"
    matrix_source = "gild.us_eq_stock_fininfo/derived (FS_USDerivedData 竖表, 无公告日) + bs/is 公告日 + gild_us_eq_stock_chain_lineage + 美股交易日历"
    transform_desc = "OTV dual index PIT: ann = 同 (innercode, enddate) 的 bs 总资产 / is 营收行的最早 infopubldate (借用), biz=报告期月末; 存量科目取 季/年/中期/更正年度 行"
    scope = "美股主板普通股 (gild chain 轴)"
    adjusted = "not applicable"
    frequency = "1q"
    time_range_col = "ann_date"
    known_limitations = _common_limitations((
        "★ [数据妥协] derived 表无公告日, ann_date 借自同期报表的最早公告日 (2012 年实测 98.9% 可借); 衍生值可能按后续重述重算, 存在轻微前视风险。",
        "orinamesubject 不可靠 (UFI000000028 同码两名), 全部按 itemcode 取数: UFI000000006 总负债 / UFI000000016 COGS 含 D&A / UFI000000029 经营现金流 / UFI000000023 归属普通股净利润 / UDI000000010 流动比率 / UDI000000011 速动比率 / UDI000000019 总债务占总资产 (%)。",
        "流量科目 (cogs / ocf / ni_avail_common) 只取季度报告行 = 单季值; TTM 口径同 is 类。",
    ))
    outputs = (
        _out("gild_us_eq_stock_fininfo_derived_pit_total_liabilities"),
        _out("gild_us_eq_stock_fininfo_derived_pit_current_ratio", transform_desc="OTV dual index PIT (借公告日): 流动比率"),
        _out("gild_us_eq_stock_fininfo_derived_pit_quick_ratio", transform_desc="OTV dual index PIT (借公告日): 速动比率"),
        _out("gild_us_eq_stock_fininfo_derived_pit_total_debt_pct_assets", transform_desc="OTV dual index PIT (借公告日): 总债务占总资产 (%)"),
        _out("gild_us_eq_stock_fininfo_derived_q_cogs", transform_desc="OTV dual index PIT 单季 (借公告日): 销售成本含 D&A"),
        _out("gild_us_eq_stock_fininfo_derived_q_ocf", transform_desc="OTV dual index PIT 单季 (借公告日): 经营现金流"),
        _out("gild_us_eq_stock_fininfo_derived_q_ni_avail_common", transform_desc="OTV dual index PIT 单季 (借公告日): 归属普通股净利润"),
        _out("gild_us_eq_stock_fininfo_1m_total_liabilities_last", transform_desc=_M1_DESC + " (借公告日)", frequency="1m"),
        _out("gild_us_eq_stock_fininfo_1m_current_ratio_last", transform_desc=_M1_DESC + " (借公告日)", frequency="1m"),
        _out("gild_us_eq_stock_fininfo_1m_quick_ratio_last", transform_desc=_M1_DESC + " (借公告日)", frequency="1m"),
        _out("gild_us_eq_stock_fininfo_1m_total_debt_pct_assets_last", transform_desc=_M1_DESC + " (借公告日)", frequency="1m"),
        _out("gild_us_eq_stock_fininfo_1m_cogs_ttm", transform_desc=_TTM_DESC + " (借公告日)", frequency="1m"),
        _out("gild_us_eq_stock_fininfo_1m_ocf_ttm", transform_desc=_TTM_DESC + " (借公告日)", frequency="1m"),
        _out("gild_us_eq_stock_fininfo_1m_ni_avail_common_ttm", transform_desc=_TTM_DESC + " (借公告日)", frequency="1m"),
        _out("gild_us_eq_stock_fininfo_1m_cogs_q", transform_desc=_Q_DESC + " (借公告日)", frequency="1m"),
        _out("gild_us_eq_stock_fininfo_1m_ocf_q", transform_desc=_Q_DESC + " (借公告日)", frequency="1m"),
        _out("gild_us_eq_stock_fininfo_1m_ni_avail_common_q", transform_desc=_Q_DESC + " (借公告日)", frequency="1m"),
        _out("gild_us_eq_stock_fininfo_1m_derived_age_days", transform_desc=_AGE_DESC + " (以总负债行为准)", frequency="1m"),
    )
    dependencies = (
        MatrixDependency(ref=RAW_DERIVED, ref_type="raw", fields=RAW_FIELDS_DERIVED),
        MatrixDependency(ref=RAW_BS, ref_type="raw", fields=("innercode", "enddate", "infopubldate", "itemcode")),
        MatrixDependency(ref=RAW_IS, ref_type="raw", fields=("innercode", "enddate", "infopubldate", "itemcode")),
        MatrixDependency(ref=LINEAGE, ref_type="matrix"),
        MatrixDependency(ref=CALENDAR, ref_type="matrix"),
    )

    def build(self, ctx):
        ic2chain = _lineage_map(ctx)
        month_ends = _month_ends(ctx)
        stock = _normalize(_query_derived(ctx, DERIVED_STOCK_ITEMS, STOCK_REPORT_TYPES), ic2chain, DERIVED_STOCK_ITEMS, flow=False)
        flow = _normalize(_query_derived(ctx, DERIVED_FLOW_ITEMS, FLOW_REPORT_TYPES), ic2chain, DERIVED_FLOW_ITEMS, flow=True)
        frames = _pit_frames(ctx, stock, "gild_us_eq_stock_fininfo_derived_pit", DERIVED_STOCK_ITEMS)
        frames.update(_pit_frames(ctx, flow, "gild_us_eq_stock_fininfo_derived_q", DERIVED_FLOW_ITEMS))
        frames.update(_monthly_frames(stock, month_ends, "gild_us_eq_stock_fininfo_1m", DERIVED_STOCK_ITEMS, flow=False,
                                      age_name="gild_us_eq_stock_fininfo_1m_derived_age_days"))
        frames.update(_monthly_frames(flow, month_ends, "gild_us_eq_stock_fininfo_1m", DERIVED_FLOW_ITEMS, flow=True, age_name=None))
        return frames
