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

_BASIC_RAW = ".data/raw/gild_legacy/us_eq_stock_basicinfo"
_CHANGE_RAW = ".data/raw/gild_legacy/us_eq_stock_secu_changes"

_BASIC_LOADER = {"type": "ParquetPartitionLoader", "mode": "full_snapshot"}
_CHANGE_LOADER = {"type": "ParquetPartitionLoader", "mode": "full_history"}

# 退市公告命中链数下限 (fail-closed): 实测 3052 条, 低于此值说明 innercode→chain
# 映射断裂或上游事件缺失 —— 静默少剔比多剔更危险 (会把已退市标的留在 universe)。
MIN_DELIST_CHAINS = 2000

_BASIC_FIELDS = (
    "innercode", "secucode", "engname", "secucategory", "secumarket",
    "listeddate", "delistingdate", "listedstate", "isin", "companycode",
)
_CHANGE_FIELDS = (
    "innercode", "secucode", "eventtype", "beforechange", "afterchange", "effectivedate",
    "infopubldate",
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
    单值, 而是**逐 bar** 的 (chain 轴版见 us_eq_stock_quote.py): 每个 bar 携带当日所在链的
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




# ─────────────────────────────────────────────────────────────────────────────
# SPEC 0.4.0 (2026-09-04) 退役: 原 `GildUsEqStockUniverseMatrix` (ticker 轴的
# is_active / ipo_days / delist_days / chain_index / secu_category) 已删除。
#
# 原因: ticker 轴上一列可能承载多个主体 (退市后复用、借壳), 只能靠逐 bar 的
# `chain_index` 提示消费端"这里换人了" —— 价格与掩码仍挤在同一列, 跨主体算收益
# 全靠消费端自觉。chain 轴 (见 `matrix/gild/us_eq_stock_quote.py` 的
# `GildUsEqStockChainUniverseMatrix`) 一列一主体, 该风险在结构上消失。
#
# 同名产出 `gild_us_eq_stock_1d_is_active` 等已由 chain 轴版接管, **列键含义已变**;
# 按 ticker 消费旧版的 `matrix/fmp/us_acs_*` 清洗链同步退役 (SPEC §5.x)。
#
# 本模块保留的部分仍在服役: `resolve_universe` / `resolve_ticker_intervals` /
# `_norm_ticker` 是 **ticker → chain_id 历史映射**的唯一正确路径 (命中 99.67%,
# 只按当前 secucode 匹配仅 87.96%), 由 `gild_vs_fmp_backtest.py` 与成分股翻译消费;
# `GildUsEqStockTickerLineageMatrix` 是其物化载体。
# ─────────────────────────────────────────────────────────────────────────────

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



def build_delist_announce_view(
    changes: pd.DataFrame, lineage: pd.DataFrame
) -> pd.DataFrame:
    """`1101 上市→终止` 事件 → chain 轴的退市公告日静态表 (1xN)。

    公告日缺失时以 `effectivedate` 兜底 —— 语义统一为「已知将退市的最早时点」。
    同链多次退市事件取最早, 保守剔除。
    """
    EPOCH = np.datetime64("1970-01-01", "D")
    if "chain_id" not in lineage.columns or "innercode" not in lineage.columns:
        raise MatrixBuildError("chain_lineage 缺 chain_id / innercode 列")
    chains = sorted(lineage["chain_id"].astype(str).unique())

    frame = changes.copy()
    for col in ("eventtype", "beforechange", "afterchange"):
        if col not in frame.columns:
            raise MatrixBuildError(f"secu_changes 缺 {col} 列")
    delist = frame[
        (pd.to_numeric(frame["eventtype"], errors="coerce") == 1101)
        & (frame["beforechange"].astype(str) == "上市")
        & (frame["afterchange"].astype(str) == "终止")
    ].copy()
    if delist.empty:
        raise MatrixBuildError("未找到任何「上市→终止」事件, 上游 secu_changes 异常")

    pub = pd.to_datetime(delist.get("infopubldate"), errors="coerce")
    eff = pd.to_datetime(delist["effectivedate"], errors="coerce")
    delist["cut"] = pub.fillna(eff)
    n_fallback = int(pub.isna().sum())
    delist = delist.dropna(subset=["cut"])

    i2c = dict(
        zip(
            pd.to_numeric(lineage["innercode"], errors="coerce").astype("Int64"),
            lineage["chain_id"].astype(str),
            strict=True,
        )
    )
    delist["chain_id"] = pd.to_numeric(delist["innercode"], errors="coerce").astype("Int64").map(i2c)
    hit = delist.dropna(subset=["chain_id"])
    per_chain = hit.groupby("chain_id")["cut"].min()          # 同链多次取最早
    n_hit = int(per_chain.size)
    if n_hit < MIN_DELIST_CHAINS:
        raise MatrixBuildError(
            f"退市公告命中链数过少: {n_hit} < {MIN_DELIST_CHAINS}; "
            "疑似 innercode→chain 映射断裂或上游事件缺失"
        )

    aligned = per_chain.reindex(chains)
    days = np.array(
        [
            np.nan
            if pd.isna(v)
            else float((np.datetime64(pd.Timestamp(v), "D") - EPOCH).astype("int64"))
            for v in aligned
        ],
        dtype="float32",
    )
    print(
        f"[delist_announce] 链 {len(chains)} 列, 有退市公告 {n_hit}, "
        f"公告日缺失回退 effectivedate {n_fallback} 条"
    )
    snapshot = pd.Index([pd.Timestamp(hit["cut"].max())], name="snapshot")
    return pd.DataFrame([days], index=snapshot, columns=pd.Index(chains, name="symbol"))


class GildUsEqStockDelistAnnounceMatrix(BaseMatrix):
    """chain 轴的**退市公告日**静态表 —— universe 剔除"即将退市"标的的事实源。

    与既有 `gild_us_eq_stock_static_delist_days` 的区别 (二者不可混用):

    | matrix | 语义 | 用途 |
    |---|---|---|
    | `static_delist_days` | 链的**最晚交易日** (有价格的最后一天) | 划支持区间 |
    | 本表 `static_delist_announce_days` | `1101 上市状态变更`(上市→终止) 的**信息发布日** | PIT 剔除即将退市标的 |

    ★ 已实测的两条限制, 消费前必读:

    1. **公告几乎没有提前量** —— 生效日 − 公告日的分位: 5%/25%/50% 均为 **0 天**,
       75% 为 1 天, 95% 为 9 天; 7138 条有公告日的记录里 3677 条 (51%) 公告即生效当日,
       另有 45 条公告晚于生效。gild 记的是**上市状态变更的最终生效**, 不是交易所的
       退市预警 (deficiency notice)。故本表能做到「公告日起剔除」, 做不到「提前 N 天预警」。
    2. **公告日缺失 10.1%** (798 / 7936) —— 本表按 `infopubldate.fillna(effectivedate)`
       兜底, 使掩码语义统一为「已知将退市的最早时点」。分年覆盖率: 2018-2023 为 76%-88%,
       2024 起 96%-99%。

    ★ **不得用「退市生效日前 N 个交易日」反推剔除** —— 那用了当时不可知的信息, 是前视。
    """

    matrix_name = "gild_us_eq_stock_static_delist_announce_days"
    source = "gild"
    author = "panyue"
    form = "OTV"
    matrix_source = "gild.us_eq_stock_{secu_changes,basicinfo}"
    transform_desc = (
        "chain 轴静态表 (1xN, 列轴与 gild_us_eq_stock_1d_is_active 一致); "
        "值 = 该链最早一次「上市→终止」事件的信息发布日 (距 1970-01-01 天数); "
        "无退市记录的在市链为 NaN"
    )
    derivation = "source_normalized"
    owner_code = "matrix/gild/us_eq_stock_universe.py"
    rebuild_hint = "依赖 gild_us_eq_stock_chain_lineage 的 chain 轴; 后者重建后本表须一并重建"
    scope = "美股主板普通股; universe 的退市剔除掩码"
    adjusted = "not applicable"
    frequency = "static"
    known_limitations = (
        "★ 公告提前量中位数 = 0 天 (51% 的记录公告即生效当日) —— 本表只能实现"
        "「公告日起剔除」, 无法实现「提前预警」; gild 记的是上市状态变更的最终生效, "
        "不是交易所 deficiency notice。",
        "公告日缺失 10.1% (798/7936), 已按 effectivedate 兜底; "
        "分年覆盖率 2018-2023 仅 76%-88%, 2024 起 96%-99%。",
        "★ 严禁用「退市生效日前 N 个交易日」反推剔除 —— 当时不可知, 属前视。",
        "同一链有多次「上市→终止」事件时取**最早**一次 (保守: 尽早剔除)。",
    )
    outputs = (
        MatrixOutput(
            "gild_us_eq_stock_static_delist_announce_days",
            md_overrides={
                "transform_desc": "退市公告日 (距 1970-01-01 天数); NaN = 无退市记录"
            },
        ),
    )
    dependencies = (
        MatrixDependency(ref=_CHANGE_RAW, ref_type="raw", fields=_CHANGE_FIELDS),
        MatrixDependency(ref="gild_us_eq_stock_chain_lineage", ref_type="matrix"),
    )

    def _raw_dependency(self, ref: str) -> MatrixDependency:
        for dep in self.dependencies:
            if dep.ref == ref:
                return dep
        raise MatrixBuildError(f"未声明 {ref} 依赖")

    def build(self, ctx):
        changes = ctx.load_raw(
            self._raw_dependency(_CHANGE_RAW),
            loader=_CHANGE_LOADER,
            date_col="effectivedate",
        )
        lineage = ctx.load_matrix("gild_us_eq_stock_chain_lineage")
        return build_delist_announce_view(changes, lineage)


__all__ = [
    "GildUsEqStockDelistAnnounceMatrix",
    "GildUsEqStockTickerLineageMatrix",
    "build_delist_announce_view",
    "collapse_ticker_intervals",
    "resolve_ticker_intervals",
    "resolve_universe",
]
