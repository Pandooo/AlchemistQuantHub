"""聚源美股日行情 → 原始 OHLCV + 复权因子 (chain_id 身份轴)。

## 为什么从 FMP 换到 gild (用户 2026-09-04 裁定)

同 5,581 只、同 1,670 日、同非重叠持有期的对等实测 (gild **未清洗** vs FMP **已清洗**):

| 指标 | gild | FMP |
|---|---|---|
| 5 日持有 \\|r\\|>1000% | 17.7 ppm | 41.3 ppm |
| 20 日持有 \\|r\\|>1000% | 71.3 ppm | 121.7 ppm |
| 20 日持有 \\|r\\|>10000% | **3.0 ppm** | **16.0 ppm** |
| 20 日 max | +10,679% | +66,154% |

定点证据更硬 —— 击垮回测的 10 只在 gild 里日收益全部正常: SQBG +96.6% (FMP 持有期
+117,435%) · JE +99.3% (+66,154%) · ZSAN +38.6% (+35,821%) · PEI +48.2% (+20,481%)。
gild 正确中性化了那些 FMP 登记比例与价格矛盾的反向拆股。

gild 自身的缺陷是**局部且可判**的 (见 known_limitations), 而 FMP 的缺陷是**结构性**的:
未调整的拆股台阶与正常价格无法用阈值区分。

## 列键是 chain_id, 不是 ticker

判据与实测见 `matrix/gild/us_eq_stock_chain.py` 模块头。一句话: ticker 会变会复用,
ISIN 会把 SPAC 借壳合并且有 36 处区间重叠撞码, companycode 同样合并借壳 —— 只有
innercode 在**区分性**上不出错, 其连续性缺口由该模块的缝合层补上
(9,775 innercode → 9,574 chain, 链内零重叠)。

## 复权口径 (用户 2026-09-04 裁定: "使用前复权价和原始价格来计算复权因子")

    adj_factor = 前复权收盘价 (rehabilitype=1) / 原始收盘价

依据是 raw README 记录的两条硬限制:
1. **type=2 后复权因子噪声是 type=1 的 7.9 倍** (0.1333% vs 0.0169%) → 日频收益用 type=1
2. type=1 的**价格绝对水平非 PIT 安全** (含未来分红), 但**收益率安全** → 本 matrix 只出
   原始价 + 因子两个事实, 复权价由消费层现算 (SPEC 0.3.37: 复权在消费层)

## 日期轴

用 gild 自身交易日 (1990-01-02 → 2026-09-02, 9,242 日), **不用 FMP 日历** —— 后者
2005 年才起, 会白扔 15 年历史。7 个休市日已按 100 只报价阈值剔除 (见 chain 模块)。

## 成交额

`turnovervalue` (万美元) 本次**不建** (用户 2026-09-04): 2020 年非空率 0%、2021 年 5.8%,
2022 年起才 93.6%→100%, 无法覆盖 2020-01-01 起的回测区间。其质量本身很好 (与
`volume × avgprice` 偏差中位 1.44e-06), 待需要时单独接。V 通道用 `volume` (100% 覆盖)。
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from quant_core.matrix import BaseMatrix, MatrixBuildError, MatrixDependency, MatrixOutput
from data.matrix.gild.us_eq_stock_chain import (
    PRICE_CEIL,
    PRICE_FLOOR,
    resolve_identity_chains,
    trading_day_axis,
)

_QUOTE_RAW = ".data/raw/gild/US_DailyQuote"
_ADJ_RAW = ".data/raw/gild/US_AdjustedDailyQuote"
_BASIC_RAW = ".data/raw/gild/US_SecuMain"
_REL_RAW = ".data/raw/gild/US_CodeRelationship"

_QUOTE_FIELDS = ("innercode", "tradingday", "open", "high", "low", "close", "volume")
_ADJ_FIELDS = ("innercode", "tradingday", "rehabilitype", "closeprice")
_BASIC_FIELDS = (
    "innercode", "secucode", "engname", "companycode", "isin",
    "secucategory", "secumarket",
)
_REL_FIELDS = ("innercode", "codedefine", "relatedinnercode")

_HISTORY_LOADER = {"type": "ParquetPartitionLoader", "mode": "full_history"}
_SNAPSHOT_LOADER = {"type": "ParquetPartitionLoader", "mode": "full_snapshot"}

FORWARD_ADJ = 1                 # rehabilitype: 1=前复权 (噪声为后复权的 1/7.9)
MIN_CHAINS = 8_000              # 链总数下限, 低于此值视为上游异常, fail-closed
# 可建模池下限 —— 池 = 链 ∩ 有复权价, 实测 7,335 / 9,574 (2,239 条缺 adj 覆盖,
# 多为 2019 年前退市)。取 6,000 作底: FMP 时代的可建模池是 6,053 (SPEC 0.3.38),
# 低于此说明 adj 覆盖塌了而不是正常年际波动。**不可与 MIN_CHAINS 共用一个阈值** ——
# 两者量级本就差 2,000 以上, 混用会把正常状态判成异常 (2026-09-04 实际踩到)。
MIN_MODELABLE = 6_000

DESPIKE_WINDOW = 5              # 前后各取 5 根算中位数
DESPIKE_TOL = float(np.log(1.5))

# 整链废弃判据 (用户 2026-09-04 裁定: "既然发现了就干掉")
STALE_RATE_MAX = 0.02           # C 类: 原始价动而复权价不动的天数占比上限
STALE_MIN_MOVES = 200           # 样本不足不判
EXTREME_LOG_RETURN = float(np.log(11.0))   # B 类: 复权日收益 |r|>1000% 即判定未复权拆股

_PRICE_FIELDS = {
    "gild_us_eq_stock_1d_open": "open",
    "gild_us_eq_stock_1d_high": "high",
    "gild_us_eq_stock_1d_low": "low",
    "gild_us_eq_stock_1d_close": "close",
    "gild_us_eq_stock_1d_volume": "volume",
    "gild_us_eq_stock_1d_adj_factor": "adj_factor",
}

_LIMITATIONS = (
    "① **哨兵价**: 源表存在 -9223372036.8548 (= -2^63/1e9, 实测 13 个 innercode 如 WHLR) "
    f"与 0 值, 已按 ({PRICE_FLOOR}, {PRICE_CEIL}) 量级门剔除 (占 0.131%);",
    "② **粘滞价**: 少数段存在长期卡在同一数值的收盘价 (如 GigCapital 88 天卡 3.07), "
    "量级门拦不住 —— 消费端若做极值判据请用 MAD 稳健统计, 勿用 std;",
    "③ adj_factor 仅在原始价与前复权价同日均有效时给出, 否则 NaN; "
    "前复权价含未来分红, 故**价格水平非 PIT 安全** —— 本 matrix 只出原始价与因子, "
    "复权价由消费层相乘现算, 价格水平类判据 (如价格门) 必须用原始价;",
    "③b **adj_factor 覆盖随年代衰减**: 1990-1999 仅约 1%, 2000-2018 约 63%, "
    "2019 87%, 2020 92%, 2023 起 99.5%。2020+ 有报价的 7,816 条 chain 里 438 条"
    "完全无复权数据, 88.4% 的 chain 覆盖率 ≥99%。做 2020 年前的回测须自行处理缺口;",
    "③c **缺陷链的 adj_factor 已整链置 NaN** (用户 2026-09-04 裁定 '既然发现了就干掉'): "
    "换到原表镜像 US_AdjustedDailyQuote 后两类合计 101 条 (C 类复权价陈旧 8 + B 类未复权"
    "拆股 95), 上一代是 36 条 —— 多出来的 65 条几乎全在旧 raw 里本来就没有复权数据 "
    "(1990-2018 覆盖率 1%~63%), 对既有产物的实际影响只有 1 条链: MGA (Magna "
    "International, 2000-2026, 6,687 根)。它命中 B 类是因为 2000-02-14 与 2008-11-03 "
    "两天的前复权收盘价是 0.1044 / 0.1277 这种坏点, 对数日收益 +3.8 / +5.0 —— 供应商"
    "复权数据的单日错值, 不是真拆股; 判据按整链废弃是保守失效。"
    "这些链的**原始 OHLCV 保留可用**, 只是拿不到复权价。"
    "⚠ **该剔除携带前视信息** —— 用全历史统计判缺陷再从全部历史剔除, 实盘不可能预知"
    "哪些标的的供应商复权数据会出问题, 故基于本因子的回测结果**偏乐观**; "
    "需无前视口径请用原始价 + dividend/cap_events 事件表自行重算 (实测 corr 0.9994-1.0000);",
    "④ 1990-1999 覆盖稀薄 (1990 年中位仅 382 只报价, 2000 年 2,319 只, 2026 年 7,015 只), "
    "早期截面做横截面研究需自行设最小样本门;",
    "⑤ 成交额未建 (2021 年前几乎全缺), V 通道为 volume;",
    "⑥ chain 缝合的漏检风险见 matrix/gild/us_eq_stock_chain.py 模块头 —— "
    "若某次断裂 companycode/ISIN/code_rel 三者皆变则漏缝, 表现为历史被截成两条链 (保守失效)。",
)


def _load_frames(ctx, matrix: BaseMatrix) -> dict[str, pd.DataFrame]:
    def dep(ref: str) -> MatrixDependency:
        for item in matrix.dependencies:
            if item.ref == ref:
                return item
        raise MatrixBuildError(f"未声明 {ref} 依赖")

    return {
        "quote": ctx.load_raw(
            dep(_QUOTE_RAW),
            loader={**_HISTORY_LOADER, "select_columns": list(_QUOTE_FIELDS)},
            date_col="tradingday",
        ),
        "adj": ctx.load_raw(
            dep(_ADJ_RAW),
            loader={**_HISTORY_LOADER, "select_columns": list(_ADJ_FIELDS)},
            date_col="tradingday",
        ),
        "basic": ctx.load_raw(dep(_BASIC_RAW), loader=_SNAPSHOT_LOADER),
        "code_rel": ctx.load_raw(dep(_REL_RAW), loader=_SNAPSHOT_LOADER),
    }


def _clean(series: pd.Series) -> pd.Series:
    values = pd.to_numeric(series, errors="coerce")
    return values.where((values > PRICE_FLOOR) & (values < PRICE_CEIL))


def despike_factor(wide: pd.DataFrame) -> pd.DataFrame:
    """剔除前复权表里的**瞬态坏值**。

    复权因子只在分红/拆股日阶跃, 且**永不回弹** —— 所以"偏离前后邻域、而前后邻域彼此
    一致"的值必是坏值, 与真实阶跃 (前后邻域不一致) 天然可分。用前后各 5 根的中位数做
    邻域估计, 故连续数日的坏值也能识别 (只要不超过窗口半数)。

    实测: gild 前复权表里 DFNS 的因子在 1000 与 0.0037 之间反复跳 (单日与连续两日都有),
    HIND 的复权价连续 3 日卡在同一数值。不修则制造 +369,309 倍的伪日收益 —— 这正是当初
    击垮 FMP 回测的同一类缺陷。修后 2020+ 日收益最大值从 369,309 降到 2,299,
    |r|>1000% 从 5.72 ppm 降到 3.39 ppm。
    """
    log_factor = np.log(wide.where(wide > 0))
    prev_median = log_factor.shift(1).rolling(DESPIKE_WINDOW, min_periods=2).median()
    reversed_log = log_factor.iloc[::-1]
    next_median = (
        reversed_log.shift(1).rolling(DESPIKE_WINDOW, min_periods=2).median().iloc[::-1]
    )
    spurious = (
        ((log_factor - prev_median).abs() > DESPIKE_TOL)
        & ((log_factor - next_median).abs() > DESPIKE_TOL)
        & ((prev_median - next_median).abs() < DESPIKE_TOL)
    )
    return wide.mask(spurious)


def drop_defective_chains(
    factor: pd.DataFrame, raw_close: pd.DataFrame
) -> tuple[pd.DataFrame, dict[str, list[str]]]:
    """整链废弃两类已确认会污染收益的缺陷 (用户 2026-09-04 裁定: "既然发现了就干掉")。

    ⚠ **本步骤携带前视信息** —— 用全历史统计判定某条链是否有缺陷, 再把它从**全部历史**
    中剔除, 等于在早期就用到了后来才能观察到的信息。用户明确接受这一代价:
    "不管怎么处理都有影响, 既然发现了就干掉, 虽然有一定前视信息, 但也是无奈之举,
    真实的策略落地都是有高估风险的"。故消费端须知: 用本 adj_factor 的回测结果**偏乐观**,
    实盘不可能预先知道哪些标的的供应商复权数据会出问题。原始 OHLCV **不受影响**,
    需要无前视口径时请自行用原始价 + 事件表重算复权。

    C 类 (复权价陈旧): 原始价变动而复权价不动的天数占比 > 2%。
      判据只能用这个 —— 不能用 σ(复权收益)/σ(原始收益), 原始价含拆股跳变会撑大分母,
      AAPL 因 2020 年 4:1 拆股该比值仅 0.53 却完全健康。实测命中 9 条:
      WSO.B / MOG.B / HVT.A / TAP.A (几乎不成交的双重股份类别) +
      MACK / CWBC / HIND / ACET / ICCT。

    B 类 (未复权拆股): 复权后仍有 |日收益| > 1000%。复权表根本没登记该次反向拆股,
      原始价台阶直接透传; cap_events 也修不了 (SPRB 登记 75:1 于 2025-08-07,
      实际跳变 ×14.8 于 2025-10-06, 比例与日期均不符)。实测命中 27 条, 除 WLL
      (Whiting 破产重组) 外全是日均成交额 $30k-$350k 的微盘。
    """
    adjusted = raw_close * factor
    moved = (raw_close.diff().abs() / raw_close.shift() > 5e-4) & adjusted.diff().notna()
    still = (adjusted.diff().abs() / adjusted.shift() < 1e-5) & moved
    moves = moved.sum(axis=0)
    stale_rate = (still.sum(axis=0) / moves.where(moves >= STALE_MIN_MOVES))
    stale = stale_rate[stale_rate > STALE_RATE_MAX].index

    log_return = np.log(adjusted.where(adjusted > 0)).diff()
    extreme = log_return.abs().max(axis=0)
    split = extreme[extreme > EXTREME_LOG_RETURN].index

    dropped = sorted(set(stale) | set(split))
    cleaned = factor.copy()
    cleaned[dropped] = np.nan
    return cleaned, {
        "stale": sorted(stale),
        "unadjusted_split": sorted(split),
        "dropped": dropped,
    }


def build_quote_views(
    quote: pd.DataFrame,
    adj: pd.DataFrame,
    basic: pd.DataFrame,
    code_rel: pd.DataFrame,
) -> dict[str, pd.DataFrame]:
    """落到 chain_id 轴的 OHLCV + adj_factor。"""
    segments, _ = resolve_identity_chains(basic, quote, code_rel)
    if segments.chain_id.nunique() < MIN_CHAINS:
        raise MatrixBuildError(f"gild 美股 chain 域过小: {segments.chain_id.nunique()}")

    dates = pd.DatetimeIndex(trading_day_axis(quote))
    chains = sorted(segments.chain_id.unique())

    frame = quote[quote.innercode.isin(segments.innercode)].copy()
    frame["tradingday"] = pd.to_datetime(frame["tradingday"], errors="coerce")
    frame["chain_id"] = frame.innercode.map(
        segments.set_index("innercode").chain_id
    )
    frame = frame.dropna(subset=["tradingday", "chain_id"])
    frame = frame[frame.tradingday.isin(dates)]

    for column in ("open", "high", "low", "close"):
        frame[column] = _clean(frame[column])
    frame["volume"] = pd.to_numeric(frame["volume"], errors="coerce").where(
        lambda s: s >= 0
    )

    forward = adj[adj["rehabilitype"].eq(FORWARD_ADJ)][
        ["innercode", "tradingday", "closeprice"]
    ].copy()
    forward["tradingday"] = pd.to_datetime(forward["tradingday"], errors="coerce")
    forward["closeprice"] = _clean(forward["closeprice"])
    frame = frame.merge(forward, on=["innercode", "tradingday"], how="left")
    frame["adj_factor"] = frame["closeprice"] / frame["close"]

    # 链内区间零重叠 (chain 模块 B1/B6 保证), 故 (chain_id, day) 唯一, "last" 不丢数据。
    wides = {
        name: frame.pivot_table(
            index="tradingday", columns="chain_id", values=column, aggfunc="last"
        ).reindex(index=dates, columns=chains)
        for name, column in _PRICE_FIELDS.items()
    }
    factor_key = "gild_us_eq_stock_1d_adj_factor"
    wides[factor_key], defects = drop_defective_chains(
        despike_factor(wides[factor_key]), wides["gild_us_eq_stock_1d_close"]
    )
    print(
        f"[gild quote] 废弃 adj_factor 的链: {len(defects['dropped'])} 条 "
        f"(复权价陈旧 {len(defects['stale'])} + 未复权拆股 {len(defects['unadjusted_split'])})"
    )

    index = pd.MultiIndex.from_arrays([dates, dates], names=["ann_date", "biz_date"])
    columns = pd.Index(chains, name="symbol")
    return {
        name: pd.DataFrame(
            wide.to_numpy(dtype="float32"), index=index, columns=columns
        )
        for name, wide in wides.items()
    }


class GildUsEqStockQuoteMatrix(BaseMatrix):
    """美股主板普通股: 原始 OHLCV + 前复权反推的复权因子, chain_id 身份轴。"""

    matrix_name = "gild_us_eq_stock_1d_close"
    source = "gild"
    author = "panyue"
    form = "OTV"
    matrix_source = (
        "gild.us_eq_stock_quote_1d (US_DailyQuote, 未复权) + "
        "gild.us_eq_stock_adj_quote_1d (US_AdjustedDailyQuote, rehabilitype=1 前复权) + "
        "us_eq_stock_{basicinfo,code_rel} (chain_id 身份缝合)"
    )
    transform_desc = (
        "secucategory==74 ∩ secumarket∈{76,77,78}; innercode 经 E1-E3 证据 + B1-B6 阻断"
        "缝合为 chain_id 身份轴 (9,775→9,574); "
        f"价格量级门 ({PRICE_FLOOR}, {PRICE_CEIL}) 剔哨兵与零值; "
        "adj_factor = 前复权收盘 / 原始收盘, 并按邻域持久性剔除瞬态坏因子"
    )
    derivation = "source_normalized"
    owner_code = "data/matrix/gild/us_eq_stock_quote.py"
    rebuild_hint = (
        "先确保 .data/raw/gild/{US_DailyQuote,US_AdjustedDailyQuote,US_SecuMain,US_CodeRelationship} "
        "就绪, 再 build 任一声明产出名; 六个产出同源, 必须一起重建"
    )
    scope = "美股主板普通股日行情 1990-2026; **取代 FMP 成为价格事实源**"
    adjusted = "原始价未复权; adj_factor 为前复权/原始, 复权价由消费层相乘现算"
    frequency = "1d"
    known_limitations = _LIMITATIONS
    outputs = (
        MatrixOutput("gild_us_eq_stock_1d_open"),
        MatrixOutput("gild_us_eq_stock_1d_high"),
        MatrixOutput("gild_us_eq_stock_1d_low"),
        MatrixOutput(
            "gild_us_eq_stock_1d_close",
            md_overrides={
                "transform_desc": "未复权收盘价 (as-traded); 价格水平类判据一律用它",
                "extract_snippet": "notna() 即当日有报价, 可直接当活跃掩码用",
            },
        ),
        MatrixOutput(
            "gild_us_eq_stock_1d_volume",
            md_overrides={
                "transform_desc": "成交量 (股); 成交额 turnovervalue 未建 — 2021 年前几乎全缺"
            },
        ),
        MatrixOutput(
            "gild_us_eq_stock_1d_adj_factor",
            md_overrides={
                "transform_desc": "前复权收盘 (rehabilitype=1) / 原始收盘",
                "extract_snippet": (
                    "复权价 = 原始价 × 本因子。用 type=1 而非 type=2: raw README 实测"
                    "后复权因子噪声是前复权的 7.9 倍 (0.1333% vs 0.0169%)"
                ),
            },
        ),
    )
    dependencies = (
        MatrixDependency(ref=_QUOTE_RAW, ref_type="raw", fields=_QUOTE_FIELDS),
        MatrixDependency(ref=_ADJ_RAW, ref_type="raw", fields=_ADJ_FIELDS),
        MatrixDependency(ref=_BASIC_RAW, ref_type="raw", fields=_BASIC_FIELDS),
        MatrixDependency(ref=_REL_RAW, ref_type="raw", fields=_REL_FIELDS),
    )

    def build(self, ctx):
        frames = _load_frames(ctx, self)
        return build_quote_views(
            frames["quote"], frames["adj"], frames["basic"], frames["code_rel"]
        )


def build_universe_views(
    quote: pd.DataFrame,
    adj: pd.DataFrame,
    basic: pd.DataFrame,
    code_rel: pd.DataFrame,
) -> dict[str, pd.DataFrame]:
    """chain 轴的日度活跃掩码 + ipo/delist + 静态可建模池标志。

    ★ **取代 ticker 轴的同名产出** (`us_eq_stock_universe.py` 的
    `GildUsEqStockUniverseMatrix`, 已于 SPEC 0.4.0 退役)。旧版列键是 ticker, 一条
    ticker 上的多个主体只能靠逐 bar 的 `chain_index` 区分 —— 价格与掩码仍挤在同一列,
    消费端稍不留神就跨主体算收益。chain 轴上一列一个主体, 该问题在结构上消失,
    `chain_index` 因而不再需要。

    `is_modelable` 的口径对齐 0.3.38 的 FMP 池定义 (身份 ∩ 有可用价格 ∩ 支持区间内有 bar):
    在链的活跃区间内至少有一根**复权价有效**的 bar。被 `drop_defective_chains` 整链废弃
    adj_factor 的 100 条链因此自动出池 —— 它们的原始 OHLCV 仍在, 只是不进建模。
    """
    segments, _ = resolve_identity_chains(basic, quote, code_rel)
    dates = pd.DatetimeIndex(trading_day_axis(quote))
    chains = sorted(segments.chain_id.unique())
    position = {chain: i for i, chain in enumerate(chains)}
    date_values = dates.to_numpy("datetime64[ns]")
    EPOCH = np.datetime64("1970-01-01", "D")

    active = np.zeros((len(dates), len(chains)), dtype=bool)
    for record in segments.itertuples(index=False):
        col = position[record.chain_id]
        lo = int(np.searchsorted(date_values, np.datetime64(record.start), "left"))
        hi = int(np.searchsorted(date_values, np.datetime64(record.end), "right"))
        if hi > lo:
            active[lo:hi, col] = True

    # ipo/delist 在 chain 轴上是**每条链一个常量**, 故存静态表 (1xN) 而非日度矩阵。
    # ticker 轴版必须逐 bar 给值, 是因为一个 ticker 可能先后承载两个主体, 同一列在不同
    # 时段有不同的 [ipo, delist] —— chain 轴一列一主体, 该必要性消失。改静态后这两张表
    # 各从 940 MB 降到约 5 MB (用密集的日x链矩阵存常量纯属冗余)。
    # 以「距 1970-01-01 的天数」存 float32: 该类型对 <= 16.7M 的整数精确, 而天数量级只有
    # 2 万; datetime64 的 NaT 在 parquet 往返中不稳, 故不用日期类型。
    # 列名不用 first/last —— 它们是 pandas 的方法名, `row.first` 会取到 bound method
    # 而非列值 (本 session 已在 `info.last` / `row.cat` / `stats.first` 上踩过三次)。
    span = segments.groupby("chain_id").agg(d0=("start", "min"), d1=("end", "max")).reindex(chains)

    def _to_days(value) -> float:
        return float((np.datetime64(pd.Timestamp(value), "D") - EPOCH).astype("int64"))

    ipo_days = np.array([_to_days(v) for v in span.d0], dtype="float32")
    delist_days = np.array([_to_days(v) for v in span.d1], dtype="float32")

    prices = build_quote_views(quote, adj, basic, code_rel)
    adjusted = (
        prices["gild_us_eq_stock_1d_close"].to_numpy()
        * prices["gild_us_eq_stock_1d_adj_factor"].to_numpy()
    )
    modelable = (np.isfinite(adjusted) & active).any(axis=0)
    if int(modelable.sum()) < MIN_MODELABLE:
        raise MatrixBuildError(f"gild 美股可建模池过小: {int(modelable.sum())} < {MIN_MODELABLE}")

    index = pd.MultiIndex.from_arrays([dates, dates], names=["ann_date", "biz_date"])
    columns = pd.Index(chains, name="symbol")
    snapshot = pd.Index([dates[-1]], name="snapshot")
    return {
        "gild_us_eq_stock_1d_is_active": pd.DataFrame(
            active.astype("float32"), index=index, columns=columns
        ),
        "gild_us_eq_stock_static_ipo_days": pd.DataFrame(
            [ipo_days], index=snapshot, columns=columns
        ),
        "gild_us_eq_stock_static_delist_days": pd.DataFrame(
            [delist_days], index=snapshot, columns=columns
        ),
        "gild_us_eq_stock_static_is_modelable": pd.DataFrame(
            [modelable.astype("float32")], index=snapshot, columns=columns
        ),
    }


class GildUsEqStockChainUniverseMatrix(BaseMatrix):
    """chain 轴的域掩码: 日度 is_active + ipo/delist + 静态可建模池。"""

    matrix_name = "gild_us_eq_stock_1d_is_active"
    source = "gild"
    author = "panyue"
    form = "OTV"
    matrix_source = "gild.us_eq_stock_{basicinfo,quote_1d,adj_quote_1d,code_rel}"
    transform_desc = (
        "chain 轴 (与 gild_us_eq_stock_1d_close 列轴严格一致); "
        "is_active = 该 chain 的缝合段区间投影; "
        "is_modelable = 活跃区间内至少一根复权价有效的 bar"
    )
    derivation = "source_normalized"
    owner_code = "data/matrix/gild/us_eq_stock_quote.py"
    rebuild_hint = (
        "与 gild_us_eq_stock_1d_close 同源同轴, 必须一起重建 —— "
        "掩码与价格的列轴不一致会让消费端静默错位"
    )
    scope = "美股主板普通股身份与时序掩码; **取代 ticker 轴同名产出 (SPEC 0.4.0)**"
    adjusted = "not applicable"
    frequency = "1d"
    known_limitations = (
        "★ 本 matrix 于 SPEC 0.4.0 **由 ticker 轴迁到 chain 轴**, 列键含义已变 —— "
        "凡按 ticker 消费旧版的代码 (matrix/fmp/us_acs_* 清洗链) 一律作废, 不得混用。",
        "ipo/delist 是**链级**端点 (链内最早 start / 最晚 end) 且**存为静态表** —— "
        "chain 一列一主体, 不再需要 ticker 轴版的逐 bar 值与 `chain_index`。",
        "`is_modelable` 会把 adj_factor 被整链废弃的 100 条缺陷链排除在外 —— "
        "该排除**带前视信息** (见 gild_us_eq_stock_1d_adj_factor 的 known_limitations)。",
    )
    outputs = (
        MatrixOutput(
            "gild_us_eq_stock_1d_is_active",
            md_overrides={"transform_desc": "1/0 日度掩码 = 该 chain 在该日处于缝合段区间内"},
        ),
        MatrixOutput(
            "gild_us_eq_stock_static_ipo_days",
            md_overrides={"transform_desc": "链的最早交易日 (距 1970-01-01 的天数); 链级常量故存静态表"},
        ),
        MatrixOutput(
            "gild_us_eq_stock_static_delist_days",
            md_overrides={"transform_desc": "链的最晚交易日 (天数); 在市链亦给值, 需配 is_active 判断在市与否"},
        ),
        MatrixOutput(
            "gild_us_eq_stock_static_is_modelable",
            md_overrides={"transform_desc": "静态池标志: 活跃区间内至少一根复权价有效的 bar"},
        ),
    )
    dependencies = (
        MatrixDependency(ref=_QUOTE_RAW, ref_type="raw", fields=_QUOTE_FIELDS),
        MatrixDependency(ref=_ADJ_RAW, ref_type="raw", fields=_ADJ_FIELDS),
        MatrixDependency(ref=_BASIC_RAW, ref_type="raw", fields=_BASIC_FIELDS),
        MatrixDependency(ref=_REL_RAW, ref_type="raw", fields=_REL_FIELDS),
    )

    def build(self, ctx):
        frames = _load_frames(ctx, self)
        return build_universe_views(
            frames["quote"], frames["adj"], frames["basic"], frames["code_rel"]
        )


class GildUsEqStockChainLineageMatrix(BaseMatrix):
    """chain_id ↔ innercode ↔ ticker 血缘桥 (长表)。"""

    matrix_name = "gild_us_eq_stock_chain_lineage"
    source = "gild"
    author = "panyue"
    form = "event"
    matrix_source = "gild.us_eq_stock_{basicinfo,quote_1d,code_rel}"
    transform_desc = (
        "一行一个 (chain_id, innercode, 区间, ticker, seg_index); "
        "ticker 取 basicinfo 当前 secucode —— 同链不同段可有不同 ticker (跨改名)"
    )
    derivation = "source_normalized"
    owner_code = "data/matrix/gild/us_eq_stock_quote.py"
    rebuild_hint = "与 gild_us_eq_stock_1d_close 同源, 一起重建"
    scope = "美股主板普通股身份轴桥表 —— ticker/指数成分名单翻译成 chain_id 的唯一入口"
    adjusted = "not applicable"
    frequency = "event"
    known_limitations = (
        "ticker 列是 basicinfo 的**当前** secucode 快照, 不是该段当时在用的 ticker; "
        "gild 的 quote.secucode 同样是当前值盖章到全部历史行, 源头就没有时变 ticker。"
        "还原历史 ticker 需另接 secu_changes 1201 事件 (见 us_eq_stock_universe.py)。",
        "同一 ticker 可映射到多个 chain_id (退市后复用 / 借壳), 翻译成分股名单时"
        "**必须带日期做区间匹配**, 不能只按 ticker join。",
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

        segments, _ = resolve_identity_chains(
            ctx.load_raw(dep(_BASIC_RAW), loader=_SNAPSHOT_LOADER),
            ctx.load_raw(
                dep(_QUOTE_RAW),
                loader={**_HISTORY_LOADER, "select_columns": list(_QUOTE_FIELDS)},
                date_col="tradingday",
            ),
            ctx.load_raw(dep(_REL_RAW), loader=_SNAPSHOT_LOADER),
        )
        return segments


class GildUsEqStockChainAuditMatrix(BaseMatrix):
    """chain 缝合的逐对裁决表 (含被拒对与拒因), 供人工复核与补录。"""

    matrix_name = "gild_us_eq_stock_chain_audit"
    source = "gild"
    author = "panyue"
    form = "event"
    matrix_source = "gild.us_eq_stock_{basicinfo,quote_1d,code_rel}"
    transform_desc = (
        "一行一个候选接续对: 关联证据 (E1 companycode / E2 isin / E3 code_rel) + "
        "六项阻断判据 (B1 区间重叠 / B2 间隔过远 / B3 价格跳变 / B4 空壳名 / "
        "B5 SPAC 价格形态 / B6 会造成链内重叠) + accepted 裁决"
    )
    derivation = "source_normalized"
    owner_code = "data/matrix/gild/us_eq_stock_quote.py"
    rebuild_hint = "与 gild_us_eq_stock_1d_close 同源, 一起重建"
    scope = "缝合决策的审计轨迹 —— 缝错/漏缝的排查入口"
    adjusted = "not applicable"
    frequency = "event"
    known_limitations = (
        "只记录**被三路证据提名过**的对; 若某次断裂 companycode/ISIN/code_rel 三者皆变, "
        "该对根本不会出现在本表里 (漏检不可见)。",
        "B3 阈值 max(5%, 6σ_robust) 由 94 对金标 (同 ISIN+同名+同 ticker) 标定为"
        "通过率 100% 的最紧值; 改阈值须重跑标定, 不可拍脑袋调。",
    )
    dependencies = GildUsEqStockChainLineageMatrix.dependencies

    def build(self, ctx):
        def dep(ref: str) -> MatrixDependency:
            for item in self.dependencies:
                if item.ref == ref:
                    return item
            raise MatrixBuildError(f"未声明 {ref} 依赖")

        _, audit = resolve_identity_chains(
            ctx.load_raw(dep(_BASIC_RAW), loader=_SNAPSHOT_LOADER),
            ctx.load_raw(
                dep(_QUOTE_RAW),
                loader={**_HISTORY_LOADER, "select_columns": list(_QUOTE_FIELDS)},
                date_col="tradingday",
            ),
            ctx.load_raw(dep(_REL_RAW), loader=_SNAPSHOT_LOADER),
        )
        return audit


__all__ = [
    "GildUsEqStockChainAuditMatrix",
    "GildUsEqStockChainLineageMatrix",
    "GildUsEqStockQuoteMatrix",
    "build_quote_views",
]
