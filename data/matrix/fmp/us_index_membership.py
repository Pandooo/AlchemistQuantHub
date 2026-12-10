"""美股指数成分掩码 (S&P 500 / NASDAQ 100) —— FMP 名单投影到 gild chain 轴。

## 为什么需要

`us_rnn_research` r1 的因子 RankIC +0.107 但可交易的多头超额只有 +0.75%/年,
诊断显示 alpha 集中在低价微盘 (空头端股价中位 $1.97)。要回答「因子在**大盘可交易域**
还剩多少」, 就需要真实的指数成分名单 —— 而 gild 侧美股指数成分 (`US_ConceptComponent`)
至今未搬运, FMP 侧则两个域的历史成分都有。

## 数据来源与重建方式

| 域 | 源表 | 重建方式 |
|---|---|---|
| S&P 500 | `us_sp500_constituent` | 该表**直接给完整名单快照** (`members` 逗号分隔), 1957 起 941 个快照, 2019-06 后 96 个、间隔中位 22 天; 快照间前向填充 |
| NASDAQ 100 | `us_nasdaq100_constituent` (当前 102 只) + `us_nasdaq100_constituent_change` (444 条变动, 1985 起) | **反向回溯**: 从当前快照出发按日期倒序回放变动 —— 某日"加入"的在该日之前不在, "移除"的在该日之前在 |

## ★★ NDX 域的三条硬约束 (消费前必读)

**① 2015 年前禁止用于分域回测。** 反向回放只能补回被 `removedTicker` 记录过的名字, 早年退出
且再没回来的成分永远补不回 —— 逐年成分数 1995=24.6 / 2000=38.2 / 2010=80.0 / 2015=92.9
(真实 NDX 恒为 100), 且**留下的都是长寿幸存者**: 2000 年标记的名字里 83% 十年后仍在册
(真实十年换手约淘汰一半)。早期截面是一个规模只有真实指数 20%-90% 的有偏子集, 用它回测会**高估**收益。

**② 2026-09-08 修复过一次档期错位, 此前落盘的结果全部作废。** 旧实现把快照键 D 装成
「D 生效**之前**」的名单再前向填充, 令 2018-2021 **每一个交易日**的名单都错 (日均错配 3.2%-7.1%);
最典型的后果是 AMD (2018-12-24 生效) 在旧掩码里**整个 2019 年只有 27 天在域内**, 修复后为 252 天。
修复后变动事件对账命中率 29.4% → **96.9%**。任何 2026-09-08 之前用该域出的结论都需重算。

**③ 该域是「NDX 100 ∩ 可建模池」≈ 94 只, 不是 NASDAQ-100 本身。** NDX 方法论明确**允许 ADR**,
而 gild universe 按设计排除 ADR (secucategory 75) → ASML/AZN/BIDU/JD/NTES/PDD/TCOM/ARM
系统性缺席约 8-10 只。这是方法论层面的必然缺口, **修实现 bug 也消不掉**。
域内超额 ≠ 指数超额。

修复后的 NDX 名单规模: 2019=94.1 / 2020=95.6 / 2021=94.0 (旧版分别虚高到 96.0/97.1/97.4,
虚高来自同日多条变动记录被并集时纳入方与剔除方同时置 1)。

## ticker → chain_id 的两级区间匹配

FMP 用 ticker, 本平台美股列键是 gild `chain_id`。**必须带日期做区间匹配** (abcm SPEC §5.0
消费纪律): 同一 ticker 可先后属于不同主体 (退市复用 / 借壳)。

    (ticker, date) --gild_us_eq_stock_ticker_lineage--> innercode
                   --gild_us_eq_stock_chain_lineage---> chain_id

ticker 归一化: 大写 + `-` → `.` (FMP 写 `BRK-B`, gild 写 `BRK.B`)。

## ★ 已知覆盖缺口 (消费前必读)

| 域 | 命中率 | 未命中 | 性质 |
|---|---:|---|---|
| S&P 500 | **96.85%** (逐快照中位 97.03%, 最低 93.48%) | APC / STI / LLL / CBOE / SMCI / VMRK | 前三个是 2019 年被并购退市 (Anadarko→Oxy / SunTrust→Truist / L3→L3Harris); **CBOE 是已知边界缺口** —— 它在自家 Cboe BZX (market 500) 挂牌, 不在 gild 三大主板域内, 用户 2026-09-04 裁定不补 |
| NASDAQ 100 | **91.11%** | ASML / AZN / BIDU / JD / NTES / PDD / TCOM / ARM / SMCI / VTRS / SPCX / VSNT | **绝大多数是 ADR / 外国公司** —— gild universe 按设计排除 ADR (secucategory 75)。故本 matrix 的 NDX 域实为 **「NDX 100 ∩ 可建模池」≈ 92 只** |

**这不是随机缺失**: NDX 侧缺的系统性地是外国公司, 域内结论只适用于 NDX 中的美国本土标的。
任何基于本 matrix 的域内收益/超额, 都不等于该指数本身的表现。

## 与指数基准的关系

本 matrix 只给**成分掩码** (哪些标的在域内), 不给指数点位。指数点位在
`fmp_global_benchmark_eod_1d_close` (`^GSPC` / `^IXIC`, 价格指数) 与
`fmp_global_benchmark_dividend_adjusted_eod_1d_close` (仅 `^IXIC` 全收益)。
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from quant_core.matrix import BaseMatrix, MatrixBuildError, MatrixDependency, MatrixOutput

_SP500_RAW = ".data/raw/fmp/us_sp500_constituent"
_NDX_CUR_RAW = ".data/raw/fmp/us_nasdaq100_constituent"
_NDX_CHG_RAW = ".data/raw/fmp/us_nasdaq100_constituent_change"
_TICKER_LINEAGE = "gild_us_eq_stock_ticker_lineage"
_CHAIN_LINEAGE = "gild_us_eq_stock_chain_lineage"
_AXIS = "gild_us_eq_stock_1d_close"

_SNAPSHOT_LOADER = {"type": "ParquetPartitionLoader", "mode": "full_snapshot"}

MIN_SP500_MEMBERS = 400        # 逐日成分数下限, 低于此视为上游异常 (fail-closed)
MIN_NDX_MEMBERS = 70

# NDX 变动事件对账命中率下限 (fail-closed)。2026-09-08 修复档期错位后实测 **96.9%**
# (449 事件对齐 435); 错位版本只有 **29.4%**, 故 0.90 既能拦住任何档期回归,
# 又给源层缺陷留了余量 —— 剩余 3% 主要是 FMP 把历史 ticker 改写成今日身份
# (如 2019 年的 MYL 被写成 2020 年才成立的 VTRS), 属源缺陷, 本层修不掉。
MIN_NDX_ALIGN_RATE = 0.90


def normalize_ticker(value: object) -> str:
    """大写 + `-` → `.`; FMP 写 `BRK-B`, gild 写 `BRK.B`。"""
    text = "" if value is None else str(value).strip().upper()
    if text in {"NONE", "NAN", "<NA>", ""}:
        return ""
    return text.replace("-", ".")


def _interval_frame(frame: pd.DataFrame, cols: tuple[str, ...]) -> pd.DataFrame:
    out = frame[list(cols)].copy()
    for c in ("start", "end"):
        out[c] = pd.to_datetime(out[c], errors="coerce")
    return out.dropna(subset=["start", "end"])


def tickers_to_chain(
    pairs: pd.DataFrame, ticker_lineage: pd.DataFrame, chain_lineage: pd.DataFrame
) -> pd.DataFrame:
    """`pairs[ticker, date]` → `[ticker, date, chain_id]`, 两级区间匹配。"""
    tl = _interval_frame(ticker_lineage, ("ticker", "innercode", "start", "end"))
    tl["ticker"] = tl["ticker"].map(normalize_ticker)
    cl = _interval_frame(chain_lineage, ("innercode", "chain_id", "start", "end"))

    df = pairs.copy()
    df["ticker"] = df["ticker"].map(normalize_ticker)
    df = df[df["ticker"] != ""]
    step = df.merge(tl, on="ticker", how="inner")
    step = step[(step.date >= step.start) & (step.date <= step.end)]
    step = step.drop(columns=["start", "end"]).merge(cl, on="innercode", how="inner")
    step = step[(step.date >= step.start) & (step.date <= step.end)]
    return step.drop_duplicates(["ticker", "date"])[["ticker", "date", "chain_id"]]


def sp500_snapshots(raw: pd.DataFrame) -> list[tuple[pd.Timestamp, set[str]]]:
    """`members` 逗号分隔的完整名单快照 → [(日期, {ticker})]。"""
    frame = raw.dropna(subset=["members"]).copy()
    frame["date"] = pd.to_datetime(frame["date"], errors="coerce")
    frame = frame.dropna(subset=["date"]).sort_values("date")
    out = []
    for row in frame.itertuples(index=False):
        members = {normalize_ticker(t) for t in str(row.members).split(",")}
        members.discard("")
        if members:
            out.append((row.date, members))
    if not out:
        raise MatrixBuildError("S&P500 名单快照为空")
    return out


def ndx_snapshots(current: pd.DataFrame, changes: pd.DataFrame) -> list[tuple[pd.Timestamp, set[str]]]:
    """当前快照 + 变动记录 → 回溯出**每个变动日生效之后**的名单。

    某日 `symbol` 加入 → 该日之前**不在**; 某日 `removedTicker` 移除 → 该日之前**在**。

    ★ 快照语义 (2026-09-08 修正): 键 D 装的是「D 当天变动**生效之后**」的名单, 与
    `_membership_panel` 的前向填充 (`searchsorted(side="right") - 1`, 即"D 及其之后沿用 D 的
    快照") 恰好吻合。

    原实现有两处语义错误, 实测令 **2018-2021 每一个交易日的名单都是错的**:

    1. `append` 写在撤销**之后**, 键 D 装的是「D 生效**之前**」的名单 → 整体晚一个完整档期。
       实测剔除事件 188 条中 **0 条**在真实生效日翻转, 滞后中位 56 天、p90 212 天。
    2. 逐条 `append` 使同一变动日的多条记录共用一个 date, 在 `_membership_panel` 的
       `groupby.apply(set)` 处被**并集** → 该日纳入方与剔除方同时置 1 (成分数虚增到 100-101),
       且该日第一条被处理的纳入名会被整档期抹掉 —— AMD (2018-12-24 生效) 因此缺席**整个 2019 年**,
       而它是 2019 年 NDX 涨幅最大的标的之一。

    修法: 按变动日**分组**降序回放, 每组「先记录、再整组撤销」。分组同时保证键唯一,
    并集问题随之消失 (返回前有唯一性断言兜底)。
    """
    members = {normalize_ticker(t) for t in current.get("symbol", [])}
    members.discard("")
    if not members:
        raise MatrixBuildError("NDX100 当前快照为空")
    as_of = pd.to_datetime(current["as_of_date"].iloc[0], errors="coerce")
    if pd.isna(as_of):
        raise MatrixBuildError("NDX100 当前快照缺 as_of_date")

    chg = changes.copy()
    chg["date"] = pd.to_datetime(chg["date"], errors="coerce")
    chg = chg.dropna(subset=["date"])

    # 降序分组回放: 初始 members = as_of 名单 = 最后一个变动日生效之后的状态。
    # 每轮进入时 members 恰是「当前变动日生效之后」的状态, 故先记录再撤销。
    snaps = [(as_of, set(members))]
    days = sorted(pd.DatetimeIndex(chg["date"].unique()), reverse=True)
    for day in days:
        snaps.append((day, set(members)))
        for row in chg[chg["date"] == day].itertuples(index=False):
            added, removed = normalize_ticker(row.symbol), normalize_ticker(row.removedTicker)
            if added:
                members.discard(added)
            if removed:
                members.add(removed)
    # 最早变动日**之前**的状态: 补一个哨兵键, 否则早于首个变动日的交易日会全 0。
    if days:
        snaps.append((days[-1] - pd.Timedelta(days=1), set(members)))

    keys = [d for d, _ in snaps]
    if len(keys) != len(set(keys)):
        raise MatrixBuildError("NDX100 快照键重复 —— 同一变动日产生了多个快照, 会在前向填充处被并集")
    return sorted(snaps, key=lambda item: item[0])


def assert_change_alignment(
    panel: pd.DataFrame,
    changes: pd.DataFrame,
    ticker_lineage: pd.DataFrame,
    chain_lineage: pd.DataFrame,
    *,
    label: str,
    min_hit_rate: float,
) -> dict:
    """fail-closed 对账门: 逐变动事件断言掩码在**真实生效日**发生了翻转。

    为什么必须单独有这道门 —— `min_members` 只看逐日成分**总数**, 而档期错位
    (纳入方晚到、剔除方赖着不走) **不改变每日总数**, 对它完全免疫。
    2026-09-08 之前那个把 2018-2021 全部日期都算错的 bug, 就是这样活下来的。

    判据: 对每条变动记录, 取生效日 D 在交易日历上的落点 t (D 非交易日则取其后第一个),
    要求 `panel[t-1] == 0 且 panel[t] == 1` (纳入) / `panel[t-1] == 1 且 panel[t] == 0` (剔除)。
    ticker 映射不到 chain、D 落在数据区间外的记录**不计入分母** (那是覆盖问题, 非错位)。
    """
    dates = pd.DatetimeIndex(panel.index.get_level_values("biz_date"))
    col_index = {c: i for i, c in enumerate(panel.columns)}
    values = panel.to_numpy(dtype="float32") > 0.5

    chg = changes.copy()
    chg["date"] = pd.to_datetime(chg["date"], errors="coerce")
    chg = chg.dropna(subset=["date"])

    events = []   # (ticker, 生效日, 期望方向) —— 1=纳入(0→1), 0=剔除(1→0)
    for row in chg.itertuples(index=False):
        for raw_t, want in ((row.symbol, 1), (row.removedTicker, 0)):
            t = normalize_ticker(raw_t)
            if t:
                events.append((t, row.date, want))
    if not events:
        raise MatrixBuildError(f"{label}: 变动表为空, 无法对账")

    pairs = pd.DataFrame(events, columns=["ticker", "date", "want"]).drop_duplicates()
    hit = tickers_to_chain(pairs[["ticker", "date"]].drop_duplicates(), ticker_lineage, chain_lineage)
    chain_of = {(r.ticker, r.date): r.chain_id for r in hit.itertuples(index=False)}

    checked = ok = 0
    failures: list[str] = []
    for ticker, day, want in pairs.itertuples(index=False, name=None):
        chain = chain_of.get((ticker, day))
        if chain is None:
            continue                       # ticker→chain 映射不到 (ADR 等), 属覆盖缺口
        col = col_index.get(chain)
        if col is None:
            continue
        t = int(np.searchsorted(dates.to_numpy(), np.datetime64(day), side="left"))
        if t <= 0 or t >= len(dates):
            continue                       # 生效日落在行情区间外
        checked += 1
        before, after = bool(values[t - 1, col]), bool(values[t, col])
        if (not before and after) if want == 1 else (before and not after):
            ok += 1
        elif len(failures) < 20:
            failures.append(
                f"{ticker}@{pd.Timestamp(day).date()} 期望{'纳入' if want else '剔除'}"
                f" 实测 {int(before)}→{int(after)}"
            )

    rate = ok / checked if checked else 0.0
    audit = {"events_checked": checked, "events_aligned": ok, "hit_rate": round(rate, 4)}
    print(f"[{label}] 变动对账 {audit}")
    if checked and rate < min_hit_rate:
        raise MatrixBuildError(
            f"{label}: 变动事件对账命中率 {rate:.1%} < {min_hit_rate:.0%} "
            f"({ok}/{checked}) —— 成分档期与真实生效日错位。样例: {'; '.join(failures[:8])}"
        )
    return audit


def _membership_panel(
    snapshots: list[tuple[pd.Timestamp, set[str]]],
    ticker_lineage: pd.DataFrame,
    chain_lineage: pd.DataFrame,
    dates: pd.DatetimeIndex,
    chains: list[str],
    *,
    label: str,
    min_members: int,
) -> tuple[pd.DataFrame, dict]:
    """快照 → 逐日 0/1 掩码 (快照间前向填充)。"""
    pairs = pd.DataFrame(
        [(t, d) for d, members in snapshots for t in members], columns=["ticker", "date"]
    ).drop_duplicates()
    hit = tickers_to_chain(pairs, ticker_lineage, chain_lineage)
    coverage = len(hit) / max(len(pairs), 1)
    missing = sorted(set(pairs.ticker.map(normalize_ticker)) - set(hit.ticker))

    by_date = hit.groupby("date").chain_id.apply(set).to_dict()
    col_index = {c: i for i, c in enumerate(chains)}
    panel = np.zeros((len(dates), len(chains)), dtype=np.float32)

    snap_dates = sorted(by_date)
    if not snap_dates:
        raise MatrixBuildError(f"{label}: 无任何 ticker 命中 chain 轴")
    # 每个交易日取「不晚于它的最近一次快照」—— 快照间成分不变
    # 两侧都必须是 datetime64 —— list[Timestamp] 经 np.array 会变成 object 数组,
    # searchsorted 在 object 与 datetime64 之间比较会 TypeError
    snap_np = pd.DatetimeIndex(snap_dates).to_numpy()
    pos = np.searchsorted(snap_np, dates.to_numpy(), side="right") - 1
    for row, p in enumerate(pos):
        if p < 0:
            continue
        for chain in by_date[snap_dates[p]]:
            idx = col_index.get(chain)
            if idx is not None:
                panel[row, idx] = 1.0

    counts = panel.sum(axis=1)
    # ★ 门只在**近年**判定: FMP 名单回溯到 1957/1985, 而 gild 美股行情自 1990 起、
    # 早年覆盖稀薄 (1990 年中位仅 382 只报价), 若按全历史取中位会被早期拖低而误触发
    # (实测全历史中位 365, 而 2020 年后是 480+)。
    by_year = pd.Series(counts, index=dates).groupby(dates.year).median()
    recent = by_year[by_year.index >= dates[-1].year - 2]
    if len(recent) and float(recent.median()) < min_members:
        raise MatrixBuildError(
            f"{label}: 近三年逐日成分数中位 {recent.median():.0f} < {min_members}, 疑似上游异常"
        )
    live = counts[counts > 0]
    audit = {
        "snapshots": len(snapshots),
        "ticker_date_pairs": int(len(pairs)),
        "chain_coverage": round(float(coverage), 4),
        "missing_tickers": missing[:30],
        "n_missing": len(missing),
        "median_members_per_day": int(np.median(live)) if live.size else 0,
        "first_covered_day": str(dates[counts > 0][0].date()) if (counts > 0).any() else None,
        "members_by_year": {int(y): int(v) for y, v in by_year.items() if y >= 2015},
    }
    print(f"[{label}] {audit}")
    index = pd.MultiIndex.from_arrays([dates, dates], names=["ann_date", "biz_date"])
    return pd.DataFrame(panel, index=index, columns=pd.Index(chains, name="symbol")), audit


class FmpUsIndexMembershipMatrix(BaseMatrix):
    """S&P 500 / NASDAQ 100 成分掩码 (日 × chain_id, 1=当日在该指数内)。"""

    matrix_name = "fmp_us_eq_index_1d_sp500_member"
    source = "fmp"
    author = "panyue"
    form = "OTV"
    matrix_source = (
        "fmp.us_sp500_constituent (完整名单快照) + "
        "fmp.us_nasdaq100_constituent + us_nasdaq100_constituent_change (当前+变动, 反向回溯) + "
        "gild_us_eq_stock_{ticker,chain}_lineage (ticker→chain_id 两级区间匹配)"
    )
    transform_desc = (
        "名单快照 → ticker 归一化 (大写, '-'→'.') → 按日期做 ticker→innercode→chain_id "
        "两级区间匹配 → 逐交易日 0/1 掩码 (快照间前向填充); 落到与 "
        "gild_us_eq_stock_1d_close 完全相同的日期轴与 chain 轴"
    )
    derivation = "source_normalized"
    owner_code = "data/matrix/fmp/us_index_membership.py"
    rebuild_hint = (
        "先确保 .data/raw/fmp/us_{sp500_constituent,nasdaq100_constituent,"
        "nasdaq100_constituent_change} 与 gild_us_eq_stock_{ticker,chain}_lineage / "
        "gild_us_eq_stock_1d_close 就绪; 两个产出同源, 一起重建"
    )
    scope = "美股两大指数成分掩码 (与 gild 价格轴同轴); 供大盘可交易域的因子分域评价"
    adjusted = "不适用 (0/1 掩码)"
    frequency = "1d"
    known_limitations = (
        "① **S&P500 命中 96.85%** (逐快照中位 97.03%, 最低 93.48%): 未命中 APC / STI / LLL "
        "(2019 年被并购退市)、**CBOE** (在自家 Cboe BZX 挂牌, 不在 gild 三大主板域内, "
        "用户 2026-09-04 裁定不补)、SMCI / VMRK。",
        "② **★ NDX100 命中仅 91.11%, 且缺失是系统性的**: 未命中的 ASML/AZN/BIDU/JD/NTES/PDD/"
        "TCOM/ARM 等绝大多数是 **ADR / 外国公司**, 而 gild universe 按设计排除 ADR。"
        "故本 matrix 的 NDX 域实为 **「NDX 100 ∩ 可建模池」≈ 92 只**, "
        "**域内结论只适用于 NDX 中的美国本土标的, 不等于该指数本身的表现**。",
        "③ **S&P500 名单是快照制**: 2019-06 后 96 个快照、间隔中位 22 天 (最大 91 天), "
        "快照之间按前向填充处理 —— 期内的实际成分调整最多滞后到下一个快照日才反映。",
        "④ **NDX100 靠反向回溯**: 从 2026-09-05 的当前快照倒推 444 条变动记录。"
        "若变动记录有遗漏, 越往早期偏差越大; 2019 年后回溯出的名单规模中位 102 "
        "(范围 101-104, 含双重股权类别) 与实际相符。",
        "⑤ 只出成分掩码, **不出指数点位** —— 点位在 fmp_global_benchmark_eod_1d_close "
        "(^GSPC/^IXIC 价格指数) 与 ..._dividend_adjusted_... (仅 ^IXIC 全收益)。",
    )
    outputs = (
        MatrixOutput(
            "fmp_us_eq_index_1d_sp500_member",
            md_overrides={
                "transform_desc": "S&P 500 成分掩码 (1=当日在成分内), 源自完整名单快照",
                "extract_snippet": "域内评价: score.where(member == 1) 后再做分组/Top-N",
            },
        ),
        MatrixOutput(
            "fmp_us_eq_index_1d_ndx100_member",
            md_overrides={
                "transform_desc": "NASDAQ 100 成分掩码, 由当前快照反向回溯变动记录重建",
                "extract_snippet": (
                    "★ 实为「NDX 100 ∩ 可建模池」≈ 92 只 —— ADR 成分 (ASML/AZN/BIDU/JD/PDD 等) "
                    "被 gild universe 按设计排除, 见 known_limitations ②"
                ),
            },
        ),
    )
    dependencies = (
        MatrixDependency(ref=_SP500_RAW, ref_type="raw", fields=("date", "members")),
        MatrixDependency(ref=_NDX_CUR_RAW, ref_type="raw", fields=("symbol", "as_of_date")),
        MatrixDependency(
            ref=_NDX_CHG_RAW, ref_type="raw", fields=("date", "symbol", "removedTicker")
        ),
        MatrixDependency(ref=_TICKER_LINEAGE, ref_type="matrix",
                         fields=("ticker", "innercode", "start", "end")),
        MatrixDependency(ref=_CHAIN_LINEAGE, ref_type="matrix",
                         fields=("innercode", "chain_id", "start", "end")),
        MatrixDependency(ref=_AXIS, ref_type="matrix", fields=("close",)),
    )

    def build(self, ctx):
        def dep(ref: str) -> MatrixDependency:
            for item in self.dependencies:
                if item.ref == ref:
                    return item
            raise MatrixBuildError(f"未声明 {ref} 依赖")

        sp_raw = ctx.load_raw(dep(_SP500_RAW), loader=_SNAPSHOT_LOADER)
        ndx_cur = ctx.load_raw(dep(_NDX_CUR_RAW), loader=_SNAPSHOT_LOADER)
        ndx_chg = ctx.load_raw(dep(_NDX_CHG_RAW), loader=_SNAPSHOT_LOADER)
        ticker_lineage = ctx.load_matrix(_TICKER_LINEAGE)
        chain_lineage = ctx.load_matrix(_CHAIN_LINEAGE)
        axis = ctx.load_matrix(_AXIS, keep_ann=True)

        if isinstance(axis.index, pd.MultiIndex):
            dates = pd.DatetimeIndex(axis.index.get_level_values("biz_date")).normalize()
        else:
            dates = pd.DatetimeIndex(axis.index).normalize()
        dates = dates.drop_duplicates().sort_values()
        chains = [str(c) for c in axis.columns]

        sp_panel, _ = _membership_panel(
            sp500_snapshots(sp_raw), ticker_lineage, chain_lineage, dates, chains,
            label="sp500", min_members=MIN_SP500_MEMBERS,
        )
        ndx_panel, _ = _membership_panel(
            ndx_snapshots(ndx_cur, ndx_chg), ticker_lineage, chain_lineage, dates, chains,
            label="ndx100", min_members=MIN_NDX_MEMBERS,
        )
        # ★ NDX 是**反向回放**重建的 (S&P500 直接有名单快照, 不需要), 档期错位不改变逐日
        # 成分总数, min_members 门对它完全免疫 —— 必须逐事件对账。
        assert_change_alignment(
            ndx_panel, ndx_chg, ticker_lineage, chain_lineage,
            label="ndx100", min_hit_rate=MIN_NDX_ALIGN_RATE,
        )
        return {
            "fmp_us_eq_index_1d_sp500_member": sp_panel,
            "fmp_us_eq_index_1d_ndx100_member": ndx_panel,
        }
