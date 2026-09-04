"""聚源美股证券域与掩码 —— FMP 价格清洗的**权威身份/时序工具层**。

FMP 美股数据在身份与时序上有三类根本缺陷, 且都无法在 FMP 内部根治:

1. **无证券类别字段** —— 优先股 / baby bond / 权证 / 单位证券混在正股里。此前只能用
   Nasdaq 第五位字母 + 同 CIK + 面值上限的启发式判据凑, 只抓到 30 只。
2. **无永久证券 ID** —— ticker 复用与改名无法区分, 同一列拼接了多个主体。
3. **ipoDate 是原始上市日, 不是主板上市日** —— OTC 转板证券带着 OTC 时代的历史
   (PRTG 记为 2002-01-02 而实际 2021-02-25 登陆 Nasdaq)。两版 SEC 8-A12B 判据均已证伪。

聚源 `US_SecuMain` 体系把这三件事都作为**事实字段**给出:

  · `secucategory`  74=普通股 · 75=ADR · 55=优先股 · 62=ETF · 204=权利 · 206=单位 · 207=权证
  · `innercode`     永久证券 ID (secucode 会被复用, innercode 不会)
  · `secumarket`    76=AMEX · 77=NASDAQ · 78=NYSE · 460=美国OTC (OTC 单列!)
  · **换交易所即新建一条 innercode** —— 旧记录标终止、新记录从转板日起算, 靠 ISIN 关联。
    所以 `secumarket IN (76,77,78)` 一过滤, 拿到的 listeddate 天然就是**主板上市日**,
    OTC 时期在另一条记录里 (且多用 F 后缀外国股代码, 如 CYTO vs CYTOF)。

本模块把这些事实投影成 FMP 轴上的掩码与静态日期表, 供 FMP 清洗链消费 (用户 2026-09-03
裁定: "用 gild 作为辅助工具清洗 FMP")。

## 域定义 (universe)

`secucategory == 74 普通股` ∩ `secumarket ∈ {76, 77, 78}`。

**ADR 不纳入** —— 用户 2026-09-03 先要求纳入后撤回。实测原因: FMP 侧没有 ADR 价格
(其 us_acs_info universe 在拉取阶段按 isAdr 过滤掉 670 只), gild ADR 域 1,272 只里
1,107 只在 FMP 无任何行情。要纳入须先补拉这批 FMP 价格。

## ticker 区间解析 —— 三类事件一次处理

每个 innercode 由 `us_eq_stock_secu_changes` 的 `1201 证券代码变更` 事件切成若干
ticker 段 (实测某些实体改名 5 次, 如 AQU→KBSF→LLL→JXJT→JXG), 段的两端再被
`[ipo, delist]` 夹住。同一 ticker 落在多个 innercode 上时按 ISIN 二分:

**ticker 是序列身份, 但拼接需同公司证据** (用户 2026-09-03 两条裁定):
同 ticker 的段按**时间接续性**分链 —— 间隔 <= 30 天判为同一公司行为的交接 (分拆/
改名/换所/合并都表现为紧邻交接) 并拼接, ipo 取链首; 间隔更大判为 ticker 空置后被
无关公司复用, 断成不同链, 保留跨度最长的一条。ticker 不同则天然是两列。

  CR   Crane NXT 持 CR 至 2023-04-04 后改名 CXT, Crane Company 自 2023-04-04 起持 CR
       —— gap = **0 天** → 拼接为 [1936-10-26 → ∞], ipo=1936-10-26; CXT 自成一列。
  ABX  Barrick [1987→2019] 与 Abacus Global [2025-12→] —— gap = **2,554 天** → 断链,
       保留 Barrick。
  WMT  NYSE 1970 → NASDAQ 2025-12-09, 两段重叠 → 拼接。

gild 无可靠同公司字段: companycode / isin 在 CR、STRR、ABX 上**全都不同**,
cap_events 的 related*innercode 全表 0 条非空。时间接续性是唯一可观测证据, 实测把
两类完全分开 (349 对相邻段: 交接侧 CR 0 / HEXO 0 / WTW 0 / STRR 14 天; 复用侧
ABX 2,554 / AGC 827 / ADPT 780 / GOLD 207 天)。

## 已验证的硬案例

  PRTG   [2021-02-25 → 2025-09-04]   OTC 期整段剔除 (FMP 给 2002-01-02)
  APEN   [2012-10-22 → 2023-04-05]   与用户实测"合理股价从 2012-10-26 开始"吻合
  CLSN/IMNN   同 innercode 7005388, 按 2022-09-21 切开 (FMP 侧两列各持一份全历史)
  MMC/MRSH    同 innercode 7002868, 按 2026-01-14 切开
  STRR   两个 innercode 两段 (Star Equity / Hudson Global) —— 同 ticker, 按裁定拼接
  CR     Crane NXT 段 + Crane Company 段 → 拼接 [1936-10-26 → ∞]; CXT 自成一列
  OXLCM  不在域内 (secucategory=55 优先股)
  BABA/TSM  不在域内 (ADR 已撤回)
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from quant_core.matrix import BaseMatrix, MatrixDependency, MatrixOutput
from quant_core.matrix.raw_loader import MatrixBuildError

# ── 域定义 ────────────────────────────────────────────────────
COMMON_CATEGORY = 74
ADR_CATEGORY = 75
# 用户 2026-09-03 先纳入 ADR 后又撤回: "算了, 不要 ADR 了, 那就只覆盖普通股"。
# 撤回的实际原因是 FMP 侧根本没有 ADR 价格 —— 其 us_acs_info universe 在拉取阶段就按
# isAdr 把 670 只 ADR 全过滤了 (common_stock_filter_reason = isAdr), gild ADR 域 1,272
# 只里 1,107 只在 FMP 无任何行情。纳入 ADR 需先补拉这批价格, 成本与收益不匹配。
# ADR_CATEGORY 常量保留 —— 将来若补齐 FMP ADR 行情, 改这一行即可。
UNIVERSE_CATEGORIES = (COMMON_CATEGORY,)
MAIN_BOARD_MARKETS = (76, 77, 78)          # AMEX / NASDAQ / NYSE

# ── 事件类型 (us_eq_stock_secu_changes) ──────────────────────
EVENTTYPE_LISTING_STATE = 1101              # 上市状态变更
EVENTTYPE_TICKER_CHANGE = 1201              # 证券代码变更
STATE_LISTED = "上市"
STATE_TERMINATED = "终止"

FAR_PAST = pd.Timestamp("1900-01-01")
FAR_FUTURE = pd.Timestamp("2100-01-01")

MIN_UNIVERSE_SYMBOLS = 4_000                # 低于此值视为上游异常, fail-closed
# 同 ticker 相邻两段的间隔 <= 该值 → 判为**同一公司行为的交接**, 拼接为一条链。
# 用户 2026-09-03: "同 ticker 拼接一定要在两段确实是同一个公司的前提下才能由 CR 泛化"。
# gild 没有可靠的同公司字段 —— companycode / isin 在 CR、STRR、ABX 上全都不同,
# cap_events 的 relatedainnercode/b/c 全表 0 条非空。唯一可观测证据是**时间接续性**,
# 而实测它把两类完全分开 (349 对相邻段):
#   交接 (gap <= 0 或十几天): CR 0 天 Crane NXT→Crane Company · HEXO 0 天 (同名) ·
#       WTW 0 天 Weight Watchers→WW · STRR 14 天 (同名) · WMT 重叠 (换交易所)
#   空置后被无关公司复用 (数百至数千天): ABX 2,554 天 Barrick→Abacus Global ·
#       AGC 827 天 Advent Claymore→Grab · ADPT 780 天 · GOLD 207 天 Barrick→Gold.com
CONTIGUITY_DAYS = 30

_BASIC_RAW = ".data/raw/gild/us_eq_stock_basicinfo"
_CHANGE_RAW = ".data/raw/gild/us_eq_stock_secu_changes"
_CALENDAR = "fmp_us_all_market_trading_calendar_1d_is_open"

_BASIC_LOADER = {"type": "ParquetPartitionLoader", "mode": "full_snapshot"}
_CHANGE_LOADER = {"type": "ParquetPartitionLoader", "mode": "full_history"}

_BASIC_FIELDS = (
    "innercode", "secucode", "engname", "secucategory", "secumarket",
    "listeddate", "delistingdate", "listedstate", "isin", "companycode",
)
_CHANGE_FIELDS = (
    "innercode", "secucode", "eventtype", "beforechange", "afterchange", "effectivedate",
)


def _norm_ticker(value: object) -> str:
    text = "" if value is None else str(value).strip().upper()
    return "" if text in {"NONE", "NAN", "<NA>"} else text


def resolve_universe(basic: pd.DataFrame, changes: pd.DataFrame) -> pd.DataFrame:
    """域内每个 innercode 的 [ipo, delist] 与元信息。

    ipo/delist 优先取静态 `listeddate`/`delistingdate`, 缺失时回退
    `1101 上市状态变更` 事件流的 `effectivedate` (该字段 100% 覆盖)。
    """
    frame = basic.copy()
    frame["secucode"] = frame["secucode"].map(_norm_ticker)
    frame = frame[
        frame["secucategory"].isin(UNIVERSE_CATEGORIES)
        & frame["secumarket"].isin(MAIN_BOARD_MARKETS)
    ]
    if frame.empty:
        raise MatrixBuildError("gild 美股域为空: secucategory/secumarket 过滤后无记录")

    state = changes[changes["eventtype"] == EVENTTYPE_LISTING_STATE].copy()
    state["effectivedate"] = pd.to_datetime(state["effectivedate"], errors="coerce")
    listed_ev = (
        state[state["afterchange"] == STATE_LISTED]
        .groupby("innercode")["effectivedate"].min()
    )
    delist_ev = (
        state[state["afterchange"] == STATE_TERMINATED]
        .groupby("innercode")["effectivedate"].max()
    )

    frame["listeddate"] = pd.to_datetime(frame["listeddate"], errors="coerce")
    frame["delistingdate"] = pd.to_datetime(frame["delistingdate"], errors="coerce")
    frame["ipo"] = frame["listeddate"].fillna(frame["innercode"].map(listed_ev))
    frame["delist"] = frame["delistingdate"].fillna(frame["innercode"].map(delist_ev))
    frame["isin_key"] = (
        frame["isin"].astype("string").str.strip().replace({"": pd.NA})
        .fillna("ic:" + frame["innercode"].astype(str))
    )
    return frame.reset_index(drop=True)


def resolve_ticker_intervals(
    universe: pd.DataFrame, changes: pd.DataFrame
) -> pd.DataFrame:
    """(ticker, start, end, innercode) 区间表 —— ticker 转换字典的本体。

    `1201 证券代码变更` 把每个 innercode 切成若干 ticker 段: 第 i 个事件的
    `afterchange` 自 `effectivedate` 起生效, 直到下一个事件; 首个事件之前用
    `beforechange` (若有); 末段延伸到 delist。整体被 [ipo, delist] 夹住。
    """
    ticker_ev = changes[
        (changes["eventtype"] == EVENTTYPE_TICKER_CHANGE)
        & changes["afterchange"].notna()
    ].copy()
    ticker_ev["effectivedate"] = pd.to_datetime(ticker_ev["effectivedate"], errors="coerce")
    ticker_ev = ticker_ev.dropna(subset=["effectivedate"]).sort_values("effectivedate")
    by_code = {code: group for code, group in ticker_ev.groupby("innercode")}

    rows: list[dict[str, object]] = []
    for record in universe.itertuples(index=False):
        low = record.ipo if pd.notna(record.ipo) else FAR_PAST
        high = record.delist if pd.notna(record.delist) else FAR_FUTURE
        group = by_code.get(record.innercode)
        if group is None or group.empty:
            if record.secucode:
                rows.append(
                    {"ticker": record.secucode, "start": low, "end": high,
                     "innercode": record.innercode, "isin_key": record.isin_key}
                )
            continue
        dates = list(group["effectivedate"])
        afters = [_norm_ticker(x) for x in group["afterchange"]]
        first_before = _norm_ticker(group["beforechange"].iloc[0])
        if first_before:
            end = min(dates[0], high)
            if low <= end:
                rows.append(
                    {"ticker": first_before, "start": low, "end": end,
                     "innercode": record.innercode, "isin_key": record.isin_key}
                )
        for index, (start, ticker) in enumerate(zip(dates, afters)):
            if not ticker:
                continue
            stop = dates[index + 1] if index + 1 < len(dates) else high
            lo, hi = max(start, low), min(stop, high)
            if lo <= hi:
                rows.append(
                    {"ticker": ticker, "start": lo, "end": hi,
                     "innercode": record.innercode, "isin_key": record.isin_key}
                )
    intervals = pd.DataFrame(rows)
    if intervals.empty:
        raise MatrixBuildError("ticker 区间表为空")
    return intervals


def collapse_ticker_intervals(
    intervals: pd.DataFrame, axis_end: pd.Timestamp | None = None
) -> pd.DataFrame:
    """同 ticker 的段按**时间接续性**分链, **全部链都保留** —— 不丢任何数据。

    用户 2026-09-03 三条裁定合起来就是本函数:
      ① "ticker 一样就应该拼接, ipo date 以最早为准; ticker 不一样则是两条序列"
      ② "同 ticker 拼接一定要在两段确实是同一个公司的前提下才能由 CR 泛化"
      ③ "ticker 空置后被无关公司复用的也不要取最长链, 而是一个 ticker 有两套 ipo 和
         delist 信息, 在逐 bar 回测和构建 factor 时按照 PIT 信息来取对应信息"

    所以: 间隔 <= CONTIGUITY_DAYS 判为同一公司行为的交接 → 拼成一条链; 间隔更大判为
    ticker 空置后被无关公司复用 → 断成两条链, **两条都留**。ipo/delist 因此不是静态
    单值, 而是**逐 bar** 的 (见 build_universe_views): 每个 bar 携带当日所在链的
    ipo/delist, 消费端按 PIT 取。`ipo_date` 在两条链交界处发生跳变, 这就是主体切换的
    信号 —— 跨该边界计算收益是错的, 消费端须自行按此判断。

    gild 无可靠同公司字段 (companycode / isin 在 CR、STRR、ABX 上全不同; cap_events
    的 related*innercode 全表 0 条非空), 时间接续性是唯一可观测证据, 实测把两类完全
    分开 (349 对相邻段: 交接侧 CR 0 天 · HEXO 0 · WTW 0 · STRR 14; 复用侧 ABX 2,554 ·
    AGC 827 · ADPT 780 · GOLD 207)。
    """
    merged = (
        intervals.groupby(["ticker", "isin_key"], as_index=False)
        .agg(start=("start", "min"), end=("end", "max"),
             innercode=("innercode", "last"))
        .sort_values(["ticker", "start"])
        .reset_index(drop=True)
    )
    tolerance = pd.Timedelta(days=CONTIGUITY_DAYS)
    chains: list[dict[str, object]] = []
    for ticker, group in merged.groupby("ticker", sort=False):
        current: dict[str, object] | None = None
        for record in group.itertuples(index=False):
            if current is None:
                current = {"ticker": ticker, "start": record.start,
                           "end": record.end, "innercode": record.innercode}
                continue
            if record.start - current["end"] <= tolerance:
                current["end"] = max(current["end"], record.end)
                current["innercode"] = record.innercode
            else:
                chains.append(current)
                current = {"ticker": ticker, "start": record.start,
                           "end": record.end, "innercode": record.innercode}
        if current is not None:
            chains.append(current)

    frame = pd.DataFrame(chains)
    if frame.empty:
        raise MatrixBuildError("ticker 链表为空")
    frame = frame.sort_values(["ticker", "start"]).reset_index(drop=True)
    frame["chain_index"] = frame.groupby("ticker").cumcount()
    frame.attrs["chains_total"] = int(len(frame))
    frame.attrs["multi_chain_tickers"] = int(
        (frame.groupby("ticker").size() > 1).sum()
    )
    return frame



def _trading_dates(calendar: pd.DataFrame) -> pd.DatetimeIndex:
    frame = calendar
    if isinstance(frame.index, pd.MultiIndex):
        levels = [name for name in frame.index.names if name != "biz_date"]
        frame = frame.droplevel(levels) if levels else frame
    index = pd.DatetimeIndex(frame.index).normalize()
    if index.has_duplicates or not index.is_monotonic_increasing:
        raise MatrixBuildError(f"{_CALENDAR} 日期轴必须唯一且单调")
    return index


def build_universe_views(
    basic: pd.DataFrame, changes: pd.DataFrame, calendar: pd.DataFrame
) -> dict[str, pd.DataFrame]:
    """一次产出掩码 + 三张静态表。"""
    universe = resolve_universe(basic, changes)
    dates = _trading_dates(calendar)
    intervals = collapse_ticker_intervals(
        resolve_ticker_intervals(universe, changes), axis_end=dates[-1]
    )
    if len(intervals) < MIN_UNIVERSE_SYMBOLS:
        raise MatrixBuildError(f"gild 美股 ticker 域过小: {len(intervals)}")
    tickers = sorted(intervals["ticker"].unique())
    column_pos = {ticker: index for index, ticker in enumerate(tickers)}
    date_values = dates.to_numpy("datetime64[ns]")

    active = np.zeros((len(dates), len(tickers)), dtype=bool)
    meta = universe.set_index("innercode")
    category = np.full(len(tickers), np.nan)

    # ★ ipo/delist 是**逐 bar** 的, 不是静态单值 (用户 2026-09-03 裁定: "一个 ticker 有
    #   两套 ipo 和 delist 信息, 在逐 bar 回测和构建 factor 时按照 PIT 信息来取对应
    #   信息")。ABX 上 Barrick [1987-2019] 与 Abacus Global [2025-12-] 两条链都保留,
    #   各自的 bar 携带各自的 ipo/delist。以 float32 "距 1970-01-01 的天数"存储:
    #   float32 对 <= 16.7M 的整数精确, 而天数量级只有 2 万; datetime64 的日度全轴矩阵
    #   会到 1GB 量级, 且 NaT 在 parquet 往返中不稳。缺失为 NaN。
    ipo_days = np.full((len(dates), len(tickers)), np.nan, dtype="float32")
    delist_days = np.full((len(dates), len(tickers)), np.nan, dtype="float32")
    chain_index = np.full((len(dates), len(tickers)), np.nan, dtype="float32")
    EPOCH = np.datetime64("1970-01-01", "D")

    for record in intervals.itertuples(index=False):
        col = column_pos[record.ticker]
        lo = np.searchsorted(date_values, np.datetime64(record.start), side="left")
        hi = np.searchsorted(date_values, np.datetime64(record.end), side="right")
        if hi <= lo:
            continue
        active[lo:hi, col] = True
        ipo_days[lo:hi, col] = float(
            (np.datetime64(pd.Timestamp(record.start), "D") - EPOCH).astype("int64")
        )
        if pd.Timestamp(record.end) < FAR_FUTURE:
            delist_days[lo:hi, col] = float(
                (np.datetime64(pd.Timestamp(record.end), "D") - EPOCH).astype("int64")
            )
        chain_index[lo:hi, col] = float(record.chain_index)
        row = meta.loc[record.innercode] if record.innercode in meta.index else None
        if row is not None:
            category[col] = float(row["secucategory"])

    index = pd.MultiIndex.from_arrays([dates, dates], names=["ann_date", "biz_date"])
    snapshot = pd.Index([dates[-1]], name="snapshot")
    columns = pd.Index(tickers, name="symbol")
    return {
        "gild_us_eq_stock_1d_is_active": pd.DataFrame(
            active.astype("float32"), index=index, columns=columns
        ),
        "gild_us_eq_stock_1d_ipo_days": pd.DataFrame(
            ipo_days, index=index, columns=columns
        ),
        "gild_us_eq_stock_1d_delist_days": pd.DataFrame(
            delist_days, index=index, columns=columns
        ),
        "gild_us_eq_stock_1d_chain_index": pd.DataFrame(
            chain_index, index=index, columns=columns
        ),
        "gild_us_eq_stock_static_secu_category": pd.DataFrame(
            [category], index=snapshot, columns=columns
        ).astype("float32"),
    }


_UNIVERSE_LIMITATIONS = (
    "NON_PIT 当前快照: `secucategory` / `listedstate` / ipo / delist 均取聚源最新状态, "
    "不得回填为历史时点的证券身份。研究中作固定 universe 用。",
    "★ 同 ticker 的段按**时间接续性**分链 (间隔 <= 30 天判交接并拼接, 更大判空置后复用"
    "而断链, 多链取跨度最长): 拼接需要同公司证据, 不能只看 ticker 相同 (用户 2026-09-03)。"
    "gild 无可靠同公司字段 —— companycode / isin 在 CR、STRR、ABX 上全都不同, "
    "cap_events 的 related*innercode 全表 0 条非空。**接续性是代理证据不是直接证据**: "
    "紧邻交接的两段若确属无关公司 (罕见但可能), 会被误拼成一列, 该列收益在交接处含一次"
    "主体切换; 反之公司行为若跨越 30 天以上停牌 (如长期停牌后复牌换名) 会被误断。",
    "被断链丢弃的那些段可在 `gild_us_eq_stock_ticker_lineage` 里按 innercode / isin_key "
    "追溯 —— 该表是**未收束**的原始区间。",
    "先前两版都有缺陷, 已废弃: ① 按 ISIN 分组取最长段 —— CR 因此只剩 [→2023-04-04] "
    "丢掉分拆后 Crane Company 那段; ② 同 ticker 无条件并集 —— 会把 ABX 上相隔 2,554 天"
    "的 Barrick 与 Abacus Global 拼成一列。",
    "静态 ipo 覆盖率在有行情的域内为 91.9%, delist 在**已终止**标的内为 100% "
    "(未终止者无退市日属正确); 全域看 ipo 45.9% / delist 25.3%, 因为含大量 1960-2000 "
    "年代早已消失的证券。缺 ipo 者区间左端退化为轴起点。",
    "OTC 时期不在本域 —— 聚源把 OTC 记为独立 innercode (secumarket=460) 且多用 F 后缀"
    "外国股代码 (CYTO vs CYTOF)。这正是本域相对 FMP `ipoDate` 的核心优势。",
    "聚源事件表 `1201 证券代码变更` 的 `beforechange` 仅 65.6% 非空, 首段 ticker 缺失时"
    "该段不进区间表 (宁可漏收不可错收)。",
)


class GildUsEqStockUniverseMatrix(BaseMatrix):
    """美股主板普通股+ADR 域: 日度掩码 + ipo/delist/类别静态表。"""

    matrix_name = "gild_us_eq_stock_1d_is_active"
    source = "gild"
    author = "panyue"
    form = "OTV"
    matrix_source = (
        "gild.us_eq_stock_basicinfo (US_SecuMain) + us_eq_stock_secu_changes "
        "(1101 上市状态变更 / 1201 证券代码变更)"
    )
    transform_desc = (
        "secucategory==74 普通股 ∩ secumarket∈{76,77,78} 主板; "
        "按 ticker 变更事件切段并用 [ipo, delist] 夹住; 同 ISIN 段合并, 真复用取最长段"
    )
    derivation = "source_normalized"
    owner_code = "matrix/gild/us_eq_stock_universe.py"
    rebuild_hint = (
        "先确保 .data/raw/gild/us_eq_stock_{basicinfo,secu_changes} 与 "
        f"{_CALENDAR} 就绪, 再 build 任一声明产出名; 四个产出同源, 必须一起重建"
    )
    scope = "美股主板普通股; **FMP 价格清洗的身份与时序权威源**"
    adjusted = "not applicable"
    frequency = "1d"
    known_limitations = _UNIVERSE_LIMITATIONS
    outputs = (
        MatrixOutput(
            "gild_us_eq_stock_1d_is_active",
            md_overrides={
                "transform_desc": "1/0 日度掩码 = 该 ticker 在该日属于域内某个主体的有效期",
                "extract_snippet": (
                    "ticker 区间 = 1201 事件切段 ∩ [ipo, delist]; "
                    "同 ISIN 合并 (换所), 不同 ISIN 取最长段 (复用)"
                ),
            },
        ),
        MatrixOutput(
            "gild_us_eq_stock_1d_ipo_days",
            md_overrides={
                "transform_desc": (
                    "★ **逐 bar PIT** 上市日, 以距 1970-01-01 的天数存 (float32 对该量级"
                    "精确)。同 ticker 多条链时每个 bar 携带**当日所在链**的上市日 —— "
                    "ABX 上 Barrick 段的 bar 给 1987-02-25, Abacus 段的 bar 给 2025-12-30"
                ),
                "extract_snippet": (
                    "回测用: 组合建仓可用起点。**该值在两条链交界处跳变, 即主体切换信号 —— "
                    "跨该边界计算收益是错的**"
                ),
            },
        ),
        MatrixOutput(
            "gild_us_eq_stock_1d_delist_days",
            md_overrides={
                "transform_desc": (
                    "★ **逐 bar PIT** 终止日 (天数); 当日所在链未终止则 NaN"
                ),
                "extract_snippet": "回测用: 持仓强制清算日; 与 is_active 右边界严格一致",
            },
        ),
        MatrixOutput(
            "gild_us_eq_stock_1d_chain_index",
            md_overrides={
                "transform_desc": (
                    "当日所在链的序号 (同 ticker 内自 0 递增)。**链号变化 = 该 ticker 换了"
                    "主体**, 是判断能否跨 bar 算收益的最直接信号"
                ),
                "extract_snippet": "配合 gild_us_eq_stock_ticker_lineage 可查回具体 innercode",
            },
        ),
        MatrixOutput(
            "gild_us_eq_stock_static_secu_category",
            md_overrides={
                "transform_desc": "聚源证券类别码; 本域恒为 74=普通股",
                "extract_snippet": "域内只含 74 普通股; 55 优先股 / 62 ETF / 75 ADR / 207 权证等均在域外",
            },
        ),
    )
    dependencies = (
        MatrixDependency(ref=_BASIC_RAW, ref_type="raw", fields=_BASIC_FIELDS),
        MatrixDependency(ref=_CHANGE_RAW, ref_type="raw", fields=_CHANGE_FIELDS),
        MatrixDependency(ref=_CALENDAR, ref_type="matrix", fields=("is_open",)),
    )

    def _raw_dependency(self, ref: str) -> MatrixDependency:
        """按 ref 取依赖, 不用下标 —— 依赖顺序变动过一次就会静默错位。"""
        for dep in self.dependencies:
            if dep.ref == ref:
                return dep
        raise MatrixBuildError(f"未声明 {ref} 依赖")

    def build(self, ctx):
        return build_universe_views(
            ctx.load_raw(self._raw_dependency(_BASIC_RAW), loader=_BASIC_LOADER),
            ctx.load_raw(
                self._raw_dependency(_CHANGE_RAW),
                loader=_CHANGE_LOADER,
                date_col="effectivedate",
            ),
            ctx.load_matrix(_CALENDAR, keep_ann=True),
        )


class GildUsEqStockTickerLineageMatrix(BaseMatrix):
    """ticker 转换字典 (长表): 一行一个 (ticker, 有效区间, 永久实体 ID)。"""

    matrix_name = "gild_us_eq_stock_ticker_lineage"
    source = "gild"
    author = "panyue"
    form = "event"
    matrix_source = "gild.us_eq_stock_secu_changes 1201 证券代码变更 + us_eq_stock_basicinfo"
    transform_desc = (
        "长表: ticker / start / end / innercode / isin_key。**未**做同 ISIN 合并与"
        "复用取舍 —— 保留全部原始区间, 供追溯被掩码丢弃的那些段"
    )
    derivation = "source_normalized"
    owner_code = "matrix/gild/us_eq_stock_universe.py"
    rebuild_hint = "与 gild_us_eq_stock_1d_is_active 同源, 一起重建"
    scope = "美股主板普通股的 ticker 血统全表"
    adjusted = "not applicable"
    frequency = "event"
    known_limitations = (
        "本表是**未收束**的原始区间: 同一 ticker 可有多段 (换交易所或被不同主体复用)。"
        "掩码 `gild_us_eq_stock_1d_is_active` 是收束后的结果, 两者行数不同属正常。",
        "实测某些实体改名 5 次 (AQU→KBSF→LLL→JXJT→JXG), 血统需按 innercode 串联而非 ticker。",
        "`beforechange` 仅 65.6% 非空, 首段 ticker 缺失时不进本表。",
        "区间端点被 [ipo, delist] 夹住; 缺 ipo 者左端为 1900-01-01, 未退市者右端为 2100-01-01。",
    )
    dependencies = (
        MatrixDependency(ref=_BASIC_RAW, ref_type="raw", fields=_BASIC_FIELDS),
        MatrixDependency(ref=_CHANGE_RAW, ref_type="raw", fields=_CHANGE_FIELDS),
    )

    def _raw_dependency(self, ref: str) -> MatrixDependency:
        for dep in self.dependencies:
            if dep.ref == ref:
                return dep
        raise MatrixBuildError(f"未声明 {ref} 依赖")

    def build(self, ctx):
        basic = ctx.load_raw(self._raw_dependency(_BASIC_RAW), loader=_BASIC_LOADER)
        changes = ctx.load_raw(
            self._raw_dependency(_CHANGE_RAW),
            loader=_CHANGE_LOADER,
            date_col="effectivedate",
        )
        universe = resolve_universe(basic, changes)
        intervals = resolve_ticker_intervals(universe, changes)
        return intervals.sort_values(["ticker", "start"]).reset_index(drop=True)


__all__ = [
    "GildUsEqStockTickerLineageMatrix",
    "GildUsEqStockUniverseMatrix",
    "build_universe_views",
    "collapse_ticker_intervals",
    "resolve_ticker_intervals",
    "resolve_universe",
]
