"""聚源美股 chain 轴总市值 (as-traded, 美元)。

## 用途 (us_rnn_research SPEC 0.1.0, 用户 2026-09-07 裁定)

`us_rnn_research` 在 abcm 的 6 通道量价底座上追加第 7 通道 **规模 (log 市值截面 zscore)**,
用来给 RNN 打分器提供量价形态之外的截面规模信息。本 matrix 只出 **市值这个事实**,
log / 截面 zscore / 缺失填 0 等表示口径全部放在消费侧 (`train_rnn.cmd_build_pack`),
与 "matrix 不做业务的事" 的分工一致 (同 `us_eq_stock_liquidity.py` 的 ADV252)。

## 口径

    market_cap(t, i) = US_DailyQuote.MarketCap  =  as-traded close × 总股本

**未复权**: 市值衡量的是当日真实市场规模, 复权价会把历史市值整体缩放, 反而失真。
故与 `gild_us_eq_stock_1d_close` (同为 as-traded) 同源, 而不是与消费层的复权价同源。

实测 `|marketcap − close × shareost| / marketcap` 的中位为 **0**、p99 为 **2e-16**
(2012 / 2019 / 2024 三年各 55 万~130 万行), 即源表市值就是二者乘积、无独立信息;
异常因而全部来自 `shareost`, 清洗门也据此设在股本侧。

## 覆盖率随年代衰减 (与 adj_factor 同型, 消费前必读)

| 年份 | 市值非空率 | 缺失形态 |
|---|---|---|
| 2005 | 55.2% | — |
| 2010 | 55.7% | — |
| 2012 | 55.4% | 整只链全缺 43.6% / 全有 55.4% / 部分缺仅 1.0% |
| 2015 | 60.2% | — |
| 2019 | 85.5% | 全缺 12.4% / 全有 78.0% |
| 2022 | 98.7% | — |
| 2025 | 100.0% | — |

关键性质: 缺失是 **"整只链全年一格都没有"**, 不是零星缺格 (2012 年部分缺的链只占 1.0%)。
消费端若按 0 填充, 0 会同时编码 "小票" 与 "老数据缺失" 两件事 —— 该风险由消费侧 SPEC
显式记录并监控, 本 matrix 只如实出 NaN。

## 清洗: 量级门 + 瞬态 despike (两者互补, 缺一不可)

源表市值 ≡ `close × shareost` (见上), 故所有异常都在**股本侧**, 判据也全部设在股本侧。
不设市值上限门 —— 实测市值 > 4e12 的 641 个 stock-day 里, AAPL/GOOG/GOOGL/MSFT/NVDA 全是
**真实的** (2025-26 年这些公司确实到 4-5 万亿), 上限门会误伤真实巨头。

| 判据 | 抓什么 | 全库命中 |
|---|---|---|
| 量级门 `shareost > 5e10` | **端点**错误 (序列首尾, 无邻域可比) | **2** 条 (全部是 XRX!ZA) |
| 瞬态 despike | **中间**错误 (偏离前后邻域而前后邻域彼此一致) | **63** 条 / 33 个标的 |

样本基数 19,180,379 个有股本的普通股 stock-day / 7,878 个 innercode。

**为什么两者不能互相取代**: XRX!ZA 的 2 条恰好落在它自己序列的最末两天 (2019-08-02 / 08-05),
没有后邻域, despike 结构性地抓不到; 而 63 条瞬态错误的绝对量级都在正常范围内 (最大 2.7e9),
量级门同样抓不到。

**despike 判据** (与 `us_eq_stock_quote.py` 的 `despike_factor` 同一思想): 真实股本变动
(增发/回购/拆股) **有持续性且不回弹**, 数据错误是**瞬态**的 —— 所以"偏离前后邻域、而前后邻域
彼此一致"的值必是坏值。用前后各 5 个有效值的中位数做邻域估计, 故连续数日的坏值也能识别。
chain 缝合处 (旧主体末日 → 新主体首日) 的股本跳变是真实的, 但那里**前后邻域彼此不一致**,
故不会被误判。

**已知的批量事故**: 2020-05-20~22 三天有 7 只票 (CVLG/CRDF/ADC/WTER/OIG/LRMR/TMBR) 集中跳变
(比值 23~141 倍), 不是各自独立的错误, 而是 gild 那几天的股本快照整体出问题。

## 股本的时点性

`shareost` 逐年有 4~7 个不同取值 (全年恒定的链只占 6~11%), 说明它是随增发/回购/拆股
变动的时序量, 不是 "当前股本回填全历史"。但 gild 是否在股本调整时回溯修正历史行,
本地无历史快照可判 —— 见 known_limitations ③。
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from quant_core.matrix import BaseMatrix, MatrixBuildError, MatrixDependency, MatrixOutput
from matrix.gild.us_eq_stock_chain import resolve_identity_chains, trading_day_axis

_QUOTE_RAW = ".data/raw/gild_legacy/us_eq_stock_quote_1d"
_BASIC_RAW = ".data/raw/gild_legacy/us_eq_stock_basicinfo"
_REL_RAW = ".data/raw/gild_legacy/us_eq_stock_code_rel"

# close 不进产出, 但 chain 缝合的 segment_stats 需要它算端点价/稳健波动率 ——
# 少这一列会得到与 gild_us_eq_stock_1d_close 不同的 chain 轴。
_QUOTE_FIELDS = ("innercode", "tradingday", "close", "marketcap", "shareost")
_BASIC_FIELDS = (
    "innercode", "secucode", "engname", "companycode", "isin",
    "secucategory", "secumarket",
)
_REL_FIELDS = ("innercode", "codedefine", "relatedinnercode")

_HISTORY_LOADER = {"type": "ParquetPartitionLoader", "mode": "full_history"}
_SNAPSHOT_LOADER = {"type": "ParquetPartitionLoader", "mode": "full_snapshot"}

# 清洗门 —— 实测标定, 见模块头 "口径"
# 市值下限: 2012/2019/2025 分别有 36/14/10 条 < 1e5 (占 0.0065% / 0.0014% / 0.0008%),
# 而 p0.001 分位在 1.2e6~2.3e6, 故 1e5 只切垃圾不伤真实微盘。
MARKET_CAP_FLOOR = 1e5
# 股本上限: 真实最大是 NVDA 2024 拆股后的 2.46e10 股, 留 2 倍余量。
# 唯一命中者是 XRX!ZA 的 2 个交易日 (2019-08-02 / 08-05, shareost=2.208e11 → 市值 6.75e12,
# 超当年 Apple 5 倍); 该票 2019 年其余日子的股本 2.269e8 完全正确且被保留 —— 它是 1961 年
# 上市的 NYSE 普通股 (旧 Xerox Corp.), 2019 年因重组为 Xerox Holdings 而终止, 身份无问题。
SHARES_OUT_CEIL = 5e10

# 瞬态 despike (见模块头): 前后各 5 个有效值取中位数做邻域估计
DESPIKE_WINDOW = 5
DESPIKE_JUMP = float(np.log(3.0))        # 自身偏离邻域 > 3 倍
DESPIKE_NEIGH_TOL = float(np.log(1.5))   # 前后邻域彼此一致 < 1.5 倍
MIN_CHAINS = 8_000        # 链总数下限, 与 us_eq_stock_quote.py 同口径, fail-closed
MIN_COVERED_CHAINS = 3_000  # 近一年逐日有值链数中位下限; 2025 实测 5,529 只中 ~100% 有值


def despike_shares(wide: pd.DataFrame) -> tuple[pd.DataFrame, int]:
    """标出股本的瞬态坏值 —— 偏离前后邻域、而前后邻域彼此一致。

    返回 (spike 掩码, 命中数)。真实股本变动有持续性 (前后邻域不一致), 故与坏值天然可分;
    chain 缝合处的主体切换同理不会被误判。
    """
    log_shares = np.log(wide.where(wide > 0))
    prev_median = log_shares.shift(1).rolling(
        DESPIKE_WINDOW, min_periods=2
    ).median()
    reversed_log = log_shares.iloc[::-1]
    next_median = (
        reversed_log.shift(1).rolling(DESPIKE_WINDOW, min_periods=2)
        .median().iloc[::-1]
    )
    spurious = (
        ((log_shares - prev_median).abs() > DESPIKE_JUMP)
        & ((log_shares - next_median).abs() > DESPIKE_JUMP)
        & ((prev_median - next_median).abs() < DESPIKE_NEIGH_TOL)
    )
    spurious = spurious.fillna(False) & log_shares.notna()
    return spurious, int(spurious.to_numpy().sum())


def build_market_cap_views(
    quote: pd.DataFrame,
    basic: pd.DataFrame,
    code_rel: pd.DataFrame,
) -> dict[str, pd.DataFrame]:
    """落到 chain_id 轴的 as-traded 总市值。"""
    segments, _ = resolve_identity_chains(basic, quote, code_rel)
    if segments.chain_id.nunique() < MIN_CHAINS:
        raise MatrixBuildError(f"gild 美股 chain 域过小: {segments.chain_id.nunique()}")

    dates = pd.DatetimeIndex(trading_day_axis(quote))
    chains = sorted(segments.chain_id.unique())

    frame = quote[quote.innercode.isin(segments.innercode)].copy()
    frame["tradingday"] = pd.to_datetime(frame["tradingday"], errors="coerce")
    frame["chain_id"] = frame.innercode.map(segments.set_index("innercode").chain_id)
    frame = frame.dropna(subset=["tradingday", "chain_id"])
    frame = frame[frame.tradingday.isin(dates)]

    cap = pd.to_numeric(frame["marketcap"], errors="coerce")
    shares = pd.to_numeric(frame["shareost"], errors="coerce")
    # 量级门 (端点错误): 见模块头 "清洗"
    frame["market_cap"] = cap.where(
        (cap >= MARKET_CAP_FLOOR) & (~(shares > SHARES_OUT_CEIL))
    )
    frame["shares_out"] = shares.where(~(shares > SHARES_OUT_CEIL))

    # 链内区间零重叠 (chain 模块 B1/B6 保证), 故 (chain_id, day) 唯一, "last" 不丢数据。
    def _pivot(column: str) -> pd.DataFrame:
        return frame.pivot_table(
            index="tradingday", columns="chain_id", values=column, aggfunc="last"
        ).reindex(index=dates, columns=chains)

    wide = _pivot("market_cap")
    # 瞬态 despike (中间错误): 判据在股本侧, 掩码施加到市值上 —— 市值 ≡ close × shareost,
    # 直接对市值 despike 会把真实的价格暴涨误判成坏值。
    spike, n_spike = despike_shares(_pivot("shares_out"))
    wide = wide.mask(spike.reindex(index=wide.index, columns=wide.columns, fill_value=False))
    print(f"[gild market_cap] 瞬态股本跳变置空: {n_spike} stock-day")

    finite = np.isfinite(wide.to_numpy())
    if finite.sum() == 0:
        raise MatrixBuildError("market_cap 全空")
    per_day = finite.sum(axis=1)
    recent_median = int(np.median(per_day[-252:]))
    if recent_median < MIN_COVERED_CHAINS:
        raise MatrixBuildError(
            f"近一年逐日有市值链数中位过低: {recent_median} < {MIN_COVERED_CHAINS}"
        )
    print(
        f"[gild market_cap] {wide.shape}, 有值 stock-day {int(finite.sum()):,}, "
        f"近一年逐日有值中位 {recent_median}, 全历史有值中位 {int(np.median(per_day))}"
    )

    index = pd.MultiIndex.from_arrays([dates, dates], names=["ann_date", "biz_date"])
    columns = pd.Index(chains, name="symbol")
    return {
        "gild_us_eq_stock_1d_market_cap": pd.DataFrame(
            wide.to_numpy(dtype="float32"), index=index, columns=columns
        )
    }


class GildUsEqStockMarketCapMatrix(BaseMatrix):
    """chain 轴 as-traded 总市值 (美元), us_rnn_research 规模通道的事实输入。"""

    matrix_name = "gild_us_eq_stock_1d_market_cap"
    source = "gild"
    author = "panyue"
    form = "OTV"
    matrix_source = (
        "gild.us_eq_stock_quote_1d (US_DailyQuote.MarketCap / .ShareOST) + "
        "us_eq_stock_{basicinfo,code_rel} (chain_id 身份缝合)"
    )
    transform_desc = (
        "as-traded 总市值 (= 未复权收盘价 × 总股本, 源表直给); "
        f"市值 < {MARKET_CAP_FLOOR:.0e} 或 总股本 > {SHARES_OUT_CEIL:.0e} 置 NaN (端点错误), "
        "另按股本的瞬态 despike 置空 63 stock-day (中间错误); "
        "innercode 经 chain 缝合落到与 gild_us_eq_stock_1d_close 相同的 chain_id 轴"
    )
    derivation = "source_normalized"
    owner_code = "matrix/gild/us_eq_stock_market_cap.py"
    rebuild_hint = (
        "先确保 .data/raw/gild_legacy/us_eq_stock_{quote_1d,basicinfo,code_rel} 就绪, "
        "再 build; 与 gild_us_eq_stock_1d_close 同轴同源, 换 raw 水位时两者应一起重建"
    )
    scope = "美股主板普通股 chain 轴日度总市值 1990-2026; 供 us_rnn_research 规模通道与市值分层诊断"
    adjusted = "未复权 (as-traded) —— 市值是当日真实市场规模, 复权会把历史市值整体缩放"
    frequency = "1d"
    known_limitations = (
        "① **覆盖率随年代衰减**: 2005/2010 约 55%、2015 60%、2019 85.5%、2022 98.7%、"
        "2025 100%; 且缺失形态是 **整只链全年全缺** (2012 年全缺链 43.6%, 部分缺仅 1.0%), "
        "不是零星缺格。任何跨 2019 年前的截面研究必须先看当年覆盖率, 不能默认全池可得。",
        "② **市值不是独立事实**: 实测 |marketcap − close×shareost|/marketcap 中位 0 / p99 2e-16, "
        "源表市值就是二者乘积。故它与 as-traded close 完全共线, 增量只来自股本维度; "
        "与复权价序列做特征时, 只有 **截面规模** 是新信息, 时序变化 ≈ 价格变化。",
        "③ **股本的回溯修正不可判**: shareost 逐年有 4~7 个取值 (全年恒定的链仅 6~11%), "
        "是真实时序量; 但本地无历史快照, 无法证明 gild 在股本调整时没有回溯修正历史行。"
        "若存在回溯, 市值会带轻微前视 —— 消费端应把它当 **弱 PIT** 处理。",
        "④ **股本异常用两道互补的门**: (a) 量级门 `shareost > 5e10` 抓**端点**错误 —— 全库仅 "
        "**2 条**, 都是 XRX!ZA 的 2019-08-02/08-05 (2.208e11 股 → 市值 6.75e12); 该票其余日子的 "
        "股本 2.269e8 正确且保留。(b) 瞬态 despike 抓**中间**错误 —— 全库 **63 条 / 33 个标的**。"
        "两者不可互相取代: XRX!ZA 那 2 条在序列最末两天、无后邻域, despike 结构性抓不到; "
        "而 63 条瞬态错误的绝对量级都正常 (最大 2.7e9), 量级门抓不到。基数 19,180,379 stock-day。"
        "**不设市值上限门** —— 市值 > 4e12 的 641 个 stock-day 里 AAPL/GOOG/GOOGL/MSFT/NVDA 全是真的。",
        "⑥ **已知批量事故**: 2020-05-20~22 三天 7 只票 (CVLG/CRDF/ADC/WTER/OIG/LRMR/TMBR) 集中 "
        "股本跳变 (23~141 倍), 是 gild 那几天股本快照的整体故障而非独立错误; 已被 despike 覆盖。",
        "⑤ **1990-1999 覆盖稀薄** (继承 gild 美股行情的共性局限), 早期截面规模分位样本基数小。",
    )
    outputs = (
        MatrixOutput(
            "gild_us_eq_stock_1d_market_cap",
            md_overrides={
                "transform_desc": "as-traded 总市值 (美元), 未复权; 清洗门在股本侧",
                "extract_snippet": (
                    "规模通道示例 (us_rnn_research): log(market_cap) 后按日做截面 zscore; "
                    "缺失 (2019 年前近半标的整只缺) 的处理口径由消费侧 SPEC 声明"
                ),
            },
        ),
    )
    dependencies = (
        MatrixDependency(ref=_QUOTE_RAW, ref_type="raw", fields=_QUOTE_FIELDS),
        MatrixDependency(ref=_BASIC_RAW, ref_type="raw", fields=_BASIC_FIELDS),
        MatrixDependency(ref=_REL_RAW, ref_type="raw", fields=_REL_FIELDS),
    )

    def build(self, ctx):
        def dep(ref: str) -> MatrixDependency:
            for item in self.dependencies:
                if item.ref == ref:
                    return item
            raise MatrixBuildError(f"未声明 {ref} 依赖")

        quote = ctx.load_raw(
            dep(_QUOTE_RAW),
            loader={**_HISTORY_LOADER, "select_columns": list(_QUOTE_FIELDS)},
            date_col="tradingday",
        )
        basic = ctx.load_raw(dep(_BASIC_RAW), loader=_SNAPSHOT_LOADER)
        code_rel = ctx.load_raw(dep(_REL_RAW), loader=_SNAPSHOT_LOADER)
        return build_market_cap_views(quote, basic, code_rel)
