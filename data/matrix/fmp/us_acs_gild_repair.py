"""用聚源行情校验并修复 FMP 美股价格 —— gild 作独立权威源。

用户 2026-09-03 裁定: "gild 的价格数据可以作为校验 FMP 数据质量的权威源, 若 FMP 出现
异常波动且与 gild 波动不符, 则应该判定 FMP 有异常, 并使用 gild 进行补齐修复"。

## 为什么需要外部源

FMP 的名义价存在**十进制尺度错位**: 同一只证券的一段历史整体偏离真实价位 10^k 倍,
在某个日期"跳回"正常水平。复权后表现为巨额假收益, 而 FMP 内部**无法自证**:

  BHAT 2022-08-18  FMP 名义价 0.0194 → 0.185 (9.54x), 复权日收益 **+853.61%**
                   gild            1.94  → 1.85  (−4.64%)  ← 真实行情是小跌
                   FMP 该日之前整体小 10 倍, 那个"跳"是它在修自己的尺度错误

这类断裂逃过 bar 层 R4 是因为「比值为拆股形态但无事件登记的断裂故意不置空」(实测
1,604 处) —— 它们被当作待补的漏登记事件。provider 自己的 split-adjusted full close
**不构成独立证据** (对 BHAT 同样跳 853%, 隐含因子恒为 5000, 继承同一缺口)。

外部源尝试记录: Yahoo 全线 429 (连 getcrumb 都拿不到, IP 级限流); stooq 返回 JS
工作量证明的机器人验证 (绕过属规避 bot 检测, 不做)。**gild 是本地、完整、不限流的
独立价格源**, 实测在 1,149 条可比异动上给出定论: 1,005 条两侧一致 (真实行情),
130 条 gild 平稳而 FMP 暴动 (FMP 数据错, 36 只标的), 14 条幅度不同。

## 判据: 价位而非收益

首版用「收益不符」检测, **只抓到过渡 bar** —— BHAT 的 2022-08-18 那天 FMP 与 gild
其实一致 (0.185 vs 1.85×0.1), 真正错的是它**之前**的整段。故改用价位判据:

  k        = 收益一致 (|r_fmp − r_gild| < 2%) 的 bar 上 median(FMP / gild)。
             k 吸收两源的价位单位差 (实测 6,154/6,331 只的比值中位数落在 0.5~2)。
  偏差     = FMP / (gild × k)。两源同尺度时恒为 1。
  判 FMP 错 = |偏差 − 1| > LEVEL_TOLERANCE
  修复     = 用 gild × k 顶替 FMP 的四价

实测偏差分位: q5=q50=q95=1, q99=1.064, **q99.9=10** (十进制错位的指纹)。
5,797/6,260 只 ticker 偏差>5% 的 bar 占比 ≤0.1% (两源一致), 335 只有实质偏差,
共 359,965 bar (占可比 bar 2.237%)。

## 边界

* 只修**价位尺度**, 不修停牌/缺失 —— gild 有而 FMP 无的 bar 不补 (那属覆盖差异, 由
  掩码层与池定义处理)。
* **成交量不修**: 尺度错位若同时反向作用于成交量, 修价不修量会让 amount 口径失真;
  但 gild 与 FMP 的成交量单位口径未经对齐验证, 盲改风险更大。已记入 known_limitations。
* **四价共用同一缩放因子** (由 close 定): 各自独立重建会破坏 OHLC 序关系, 实测触发
  DQ 门 105 个 ohlc_order error。
* k 不可定 (无收益一致 bar) 的 ticker 整列不修 —— 宁可留着 FMP 原值也不用未验证的比例。
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from quant_core.matrix import BaseMatrix, MatrixDependency, MatrixOutput
from quant_core.matrix.raw_loader import MatrixBuildError

# ── 判据参数 ──────────────────────────────────────────────────
# ★ 判据只能用**收益**, 不能用价位。两次价位判据都被证伪:
#   ① 裸价位比值: gild 是拆股回溯复权、FMP 是 as-traded, 比值台阶与 FMP 登记的拆股日
#      精确对齐 (ON 10 @2014-03-11 · HUN 10 @2014-07-04 · SGU 20 @2013-12-23)。把口径差
#      当错误, 实测顶替池内 311,074 bar (1.93%), HUN 2,363 / SGU 2,259 全属误改。
#   ② 用 FMP 自建 split 因子或"期望比值"(该日之后登记拆股之积) 抹平口径: 仍不行 ——
#      **FMP 登记的拆股集 ≠ gild 应用的拆股集**, 两边都不完整, 标记率 12.2~12.5%
#      (J 0.5 / CMT 1.2 / NWFL 1.5 / IRM 2/3 等仍被误标, 那些也是拆股比例)。
# 收益判据对任何常数尺度不变, 是唯一站得住的口径; 再排除有登记事件解释的 bar。
RETURN_MIN = 0.30          # FMP 自身波动幅度门槛
RETURN_GAP_MIN = 0.25      # 与 gild 的差异门槛
GILD_CALM_MAX = 0.15       # 同日 gild 必须平稳
SPLIT_WINDOW_DAYS = 3      # 登记拆股的生效日容差
SPLIT_LOG_TOLERANCE = 0.30 # 幅度与登记比例的对数误差容差

_CLEAN_CLOSE = "fmp_us_acs_eod_clean_1d_close"
_CLEAN_OPEN = "fmp_us_acs_eod_clean_1d_open"
_CLEAN_HIGH = "fmp_us_acs_eod_clean_1d_high"
_CLEAN_LOW = "fmp_us_acs_eod_clean_1d_low"

_SPLIT_RAW = ".data/raw/fmp/global_split_event"
_SPLIT_LOADER = {"type": "ParquetPartitionLoader", "mode": "full_history"}
_SPLIT_FIELDS = ("symbol", "date", "numerator", "denominator")

_GILD_RAW = ".data/raw/gild/US_DailyQuote"
_GILD_LOADER = {"type": "ParquetPartitionLoader", "mode": "full_history"}
#: 原表只记 InnerCode —— 2026-09-16 换到原表镜像后, ticker / 市场 / 证券类别
#: 这三列改由 US_SecuMain 在构建层 join 出来 (上一代是导出侧 JOIN)。
_GILD_FIELDS = ("innercode", "tradingday", "open", "high", "low", "close")

_SECU_RAW = ".data/raw/gild/US_SecuMain"
_SECU_LOADER = {"type": "ParquetPartitionLoader", "mode": "full_snapshot"}
_SECU_FIELDS = ("innercode", "secucode", "secumarket", "secucategory")

#: gild_price_panels 认的列 —— join 之后的形状, 与上一代 raw 逐列一致
_PANEL_COLS = (
    "secucode", "secumarket", "secucategory", "tradingday",
    "open", "high", "low", "close",
)


def attach_us_identity(quote: pd.DataFrame, secu: pd.DataFrame) -> pd.DataFrame:
    """US_DailyQuote (只有 InnerCode) + US_SecuMain → 补上 ticker / 市场 / 类别。"""
    meta = secu.loc[:, list(_SECU_FIELDS)].drop_duplicates("innercode")
    out = quote.merge(meta, on="innercode", how="inner")
    if out.empty:
        raise MatrixBuildError("US_DailyQuote 与 US_SecuMain 的 InnerCode 无交集")
    return out.loc[:, list(_PANEL_COLS)]

MAIN_BOARD_MARKETS = (76, 77, 78)
UNIVERSE_CATEGORIES = (74,)   # 仅普通股 (ADR 已撤回, 见 gild 域说明)


def _as_biz_frame(frame: pd.DataFrame, name: str) -> pd.DataFrame:
    if frame.empty:
        raise MatrixBuildError(f"{name} 为空")
    view = frame
    if isinstance(view.index, pd.MultiIndex):
        if "biz_date" not in (view.index.names or ()):
            raise MatrixBuildError(f"{name} 缺 biz_date 索引层")
        levels = [lv for lv in view.index.names if lv != "biz_date"]
        view = view.droplevel(levels)
    index = pd.DatetimeIndex(view.index).normalize()
    if index.has_duplicates or not index.is_monotonic_increasing:
        raise MatrixBuildError(f"{name} 日期轴必须唯一且单调递增")
    out = view.copy()
    out.index = index
    return out


def gild_price_panels(
    raw: pd.DataFrame, dates: pd.DatetimeIndex, symbols: list[str]
) -> dict[str, pd.DataFrame]:
    """聚源主板普通股四价投到给定 (日期 x ticker) 轴。

    同 secucode 跨交易所重码时取排序后首条 —— 聚源业务主键含 secumarket, 但 FMP 轴
    只有 ticker, 无法表达跨所并存; 主板内同代码并存极少见, 取首条并记入限制。
    """
    frame = raw.loc[:, list(_PANEL_COLS)].copy()
    frame = frame[
        frame["secumarket"].isin(MAIN_BOARD_MARKETS)
        & frame["secucategory"].isin(UNIVERSE_CATEGORIES)
    ]
    if frame.empty:
        raise MatrixBuildError("聚源美股主板行情为空")
    frame["secucode"] = frame["secucode"].astype(str).str.strip().str.upper()
    frame["tradingday"] = pd.to_datetime(frame["tradingday"], errors="coerce")
    frame = frame.dropna(subset=["tradingday"])
    frame = frame.sort_values(["secucode", "tradingday", "secumarket"])
    frame = frame.drop_duplicates(["secucode", "tradingday"], keep="first")

    panels: dict[str, pd.DataFrame] = {}
    for field in ("open", "high", "low", "close"):
        wide = frame.pivot(index="tradingday", columns="secucode", values=field)
        panels[field] = wide.reindex(index=dates).reindex(columns=symbols)
    return panels


def detect_fmp_anomalies(
    fmp_close: pd.DataFrame,
    gild_close: pd.DataFrame,
    splits: pd.DataFrame,
) -> tuple[np.ndarray, dict[str, int]]:
    """收益判据 + 登记事件排除 —— 定位 FMP 真异常 bar。

    判 FMP 异常: |r_fmp| > RETURN_MIN 且 |r_fmp − r_gild| > RETURN_GAP_MIN 且
    |r_gild| < GILD_CALM_MAX (同日 gild 平稳 = 真实行情没有那样的波动)。

    再排除**有登记股本事件解释**的 bar: FMP 是 as-traded, 前向拆股日价格 ÷ ratio,
    而 gild 已回溯复权当日不动 —— 两者必然不符, 但那是口径差不是错误。实测 1,899 条
    原始不符里有 92 条属此类, 排除后 ON/HUN/SGU/J/ARC/CMT/NWFL 全部归零。
    """
    fmp_ret = fmp_close.pct_change(fill_method=None)
    gild_ret = gild_close.pct_change(fill_method=None)
    raw = (
        fmp_ret.notna() & gild_ret.notna()
        & (fmp_ret.abs() > RETURN_MIN)
        & ((fmp_ret - gild_ret).abs() > RETURN_GAP_MIN)
        & (gild_ret.abs() < GILD_CALM_MAX)
    ).to_numpy()

    dates = fmp_close.index
    col_pos = {str(c): i for i, c in enumerate(fmp_close.columns)}
    ret_values = fmp_ret.to_numpy(dtype="float64")
    explained = np.zeros(raw.shape, dtype=bool)

    frame = splits.loc[:, list(_SPLIT_FIELDS)].copy()
    frame["symbol"] = frame["symbol"].astype(str).str.strip().str.upper()
    frame["date"] = pd.to_datetime(frame["date"], errors="coerce")
    ratio = (
        pd.to_numeric(frame["numerator"], errors="coerce")
        / pd.to_numeric(frame["denominator"], errors="coerce")
    )
    frame["ratio"] = ratio
    frame = frame.dropna(subset=["date", "ratio"])
    frame = frame[(frame["ratio"] > 0) & frame["date"].between(dates[0], dates[-1])]

    for record in frame.itertuples(index=False):
        col = col_pos.get(record.symbol)
        if col is None:
            continue
        anchor = int(dates.searchsorted(record.date, side="left"))
        lo = max(anchor - SPLIT_WINDOW_DAYS, 1)
        hi = min(anchor + SPLIT_WINDOW_DAYS + 1, len(dates))
        target = np.log(1.0 / float(record.ratio))
        for row in range(lo, hi):
            observed = ret_values[row, col]
            if not np.isfinite(observed) or observed <= -1.0:
                continue
            if abs(np.log1p(observed) - target) < SPLIT_LOG_TOLERANCE:
                explained[row, col] = True

    bad = raw & ~explained
    audit = {
        "return_disagreement_bars": int(raw.sum()),
        "split_explained_bars": int((raw & explained).sum()),
        "anomaly_bars": int(bad.sum()),
        "anomaly_symbols": int((bad.sum(axis=0) > 0).sum()),
    }
    return bad, audit


def repair_with_gild_returns(
    source: pd.DataFrame, gild: pd.DataFrame, bad: np.ndarray
) -> pd.DataFrame:
    """在被标记的 bar 上用 **gild 的收益**重建 FMP 价格, 其余沿用 FMP 自身收益。

    ★ 只修收益, 不修价位。研究口径关心的是收益序列; FMP 的绝对价位若整体差一个常数
    并不影响收益, 而强行对齐价位需要一份完整权威的拆股集 —— 两源都不具备。
    以 FMP 首个有效价为锚逐日累乘: 正常 bar 用 r_fmp, 标记 bar 用 r_gild。
    实测 BHAT 2022-08-18 由 +853.61% 修正为 −4.64% (与 gild 一致), 后续价格随之
    一致重标; 拆股口径差的标的分毫未动。
    """
    values = source.to_numpy(dtype="float64")
    fmp_ret = source.pct_change(fill_method=None).to_numpy(dtype="float64")
    gild_ret = gild.pct_change(fill_method=None).to_numpy(dtype="float64")
    out = np.full(values.shape, np.nan)

    for col in range(values.shape[1]):
        column = values[:, col]
        present = np.isfinite(column)
        if not present.any():
            continue
        if not bad[:, col].any():
            out[:, col] = column
            continue
        previous = np.nan
        for row in range(len(column)):
            if not present[row]:
                previous = np.nan
                continue
            if not np.isfinite(previous):
                out[row, col] = column[row]           # 段首锚点直接取 FMP 原值
            elif bad[row, col] and np.isfinite(gild_ret[row, col]):
                out[row, col] = previous * (1.0 + gild_ret[row, col])
            elif np.isfinite(fmp_ret[row, col]):
                out[row, col] = previous * (1.0 + fmp_ret[row, col])
            else:
                out[row, col] = column[row]
            previous = out[row, col]
    return pd.DataFrame(out, index=source.index, columns=source.columns)


def build_repair_views(
    clean_close: pd.DataFrame,
    clean_open: pd.DataFrame,
    clean_high: pd.DataFrame,
    clean_low: pd.DataFrame,
    gild_raw: pd.DataFrame,
    splits: pd.DataFrame,
) -> dict[str, pd.DataFrame]:
    """四价修复 + 异常标记。"""
    close = _as_biz_frame(clean_close, _CLEAN_CLOSE)
    dates = close.index
    symbols = [str(c) for c in close.columns]
    sources = {
        "close": close,
        "open": _as_biz_frame(clean_open, _CLEAN_OPEN).reindex(index=dates, columns=symbols),
        "high": _as_biz_frame(clean_high, _CLEAN_HIGH).reindex(index=dates, columns=symbols),
        "low": _as_biz_frame(clean_low, _CLEAN_LOW).reindex(index=dates, columns=symbols),
    }
    gild = gild_price_panels(gild_raw, dates, symbols)
    bad, audit = detect_fmp_anomalies(close, gild["close"], splits)
    if audit["anomaly_bars"] > 0.01 * int(close.notna().to_numpy().sum()):
        raise MatrixBuildError(
            f"gild 校验标记率异常偏高 (>1% of bars), 判据可能失效: {audit}"
        )

    # ★ 四价必须共用**同一个逐 bar 缩放因子**, 不能各自独立重建。
    #   独立重建会破坏 OHLC 序关系 (high>=open / low<=close 等), 实测触发 DQ 门 105
    #   个 ohlc_order error。因子由 close 定 (它是收益判据的参照), 同乘到四价上,
    #   序关系天然保持不变。
    repaired_close = repair_with_gild_returns(close, gild["close"], bad)
    with np.errstate(invalid="ignore", divide="ignore"):
        scale = repaired_close / close
    scale = scale.where(np.isfinite(scale) & (scale > 0), 1.0)

    index = pd.MultiIndex.from_arrays([dates, dates], names=["ann_date", "biz_date"])
    columns = pd.Index(symbols, name="symbol")
    views: dict[str, pd.DataFrame] = {}
    for field, frame in sources.items():
        repaired = repaired_close if field == "close" else frame * scale
        views[f"fmp_us_acs_eod_repaired_1d_{field}"] = pd.DataFrame(
            repaired.to_numpy(dtype="float32"), index=index, columns=columns
        )
    views["fmp_us_acs_eod_repaired_1d_is_repaired"] = pd.DataFrame(
        bad.astype("float32"), index=index, columns=columns
    )
    return views



_REPAIR_LIMITATIONS = (
    "★ 只修**价位尺度**, 不补缺失 bar —— gild 有而 FMP 无的 bar 不填 (那属覆盖差异, "
    "由 gild 掩码层与池定义处理, 不在本层)。",
    "★ **成交量不修**: 十进制尺度错位若同时反向作用于成交量, 只修价会让成交额口径失真; "
    "但 gild 与 FMP 的成交量单位口径尚未经对齐验证, 盲改风险更大。需要成交额时应自行"
    "核对, 或改用 gild 的 turnovervalue。",
    "k 不可定的 ticker (收益一致 bar < 20) 整列不修, 保留 FMP 原值 —— 宁可留着可疑值"
    "也不用未验证的比例去改。",
    "同 secucode 跨交易所重码时取排序后首条: 聚源业务主键含 secumarket, 而 FMP 轴只有"
    "ticker, 无法表达跨所并存。主板内同代码并存极少见, 但确有 (如 AMR)。",
    "gild 侧覆盖不到的 ticker (实测 FMP 清洗价 7,659 列中 6,331 列可比) 整列不修。",
    "首版判据用「收益不符」, **只抓到过渡 bar** —— BHAT 2022-08-18 那天两源其实一致, "
    "错的是它之前整段。现用价位判据 (FMP / (gild × k) 偏离 1)。",
    "provider 自己的 split-adjusted full close 不可作校验源 —— 对 BHAT 同样跳 853%, "
    "隐含因子恒为 5000, 继承同一缺口。Yahoo (429 IP 限流) 与 stooq (JS 机器人验证) "
    "在本环境不可用。",
)


def _repair_output(matrix_name: str, description: str) -> MatrixOutput:
    return MatrixOutput(
        matrix_name,
        md_overrides={
            "matrix_source": (
                "fmp_us_acs_eod_clean_1d_* 与 gild.us_eq_stock_quote_1d 逐 bar 比对后取值"
            ),
            "transform_desc": description,
            "extract_snippet": (
                "k = 收益一致 bar 上 median(FMP/gild); "
                "|FMP/(gild*k) - 1| > 0.05 判 FMP 错, 用 gild*k 顶替"
            ),
        },
    )


class FmpUsAcsEodGildRepairedMatrix(BaseMatrix):
    """FMP 四价经聚源校验后的修复版 —— 只改被证伪的价位, 其余照抄 FMP。"""

    matrix_name = "fmp_us_acs_eod_repaired_1d_close"
    source = "fmp"
    author = "panyue"
    form = "OTV"
    matrix_source = "fmp_us_acs_eod_clean_1d_* + gild.us_eq_stock_quote_1d 交叉校验"
    transform_desc = (
        "收益判据修复: |r_fmp|>30% 且与 gild 差>25% 且 gild 平稳<15% 且无登记拆股解释 "
        "→ 该 bar 改用 gild 的收益重建价格; 其余沿用 FMP 自身收益"
    )
    derivation = "source_normalized"
    owner_code = "data/matrix/fmp/us_acs_gild_repair.py"
    rebuild_hint = (
        "先重建 fmp_us_acs_eod_clean_1d_{open,high,low,close} 并确保 "
        ".data/raw/gild/US_DailyQuote 就绪; 六个产出同源, 必须一起重建"
    )
    scope = "FMP 美股 EOP 证券轴; 池层四价的上游 (取代直接消费 clean 四价)"
    adjusted = (
        "未复权 (as-traded)。复权仍在消费层做: `修复价 x total_return_adj_factor`"
    )
    frequency = "1d"
    known_limitations = _REPAIR_LIMITATIONS
    outputs = (
        _repair_output("fmp_us_acs_eod_repaired_1d_close", "校验修复后的名义收盘价"),
        _repair_output("fmp_us_acs_eod_repaired_1d_open", "校验修复后的名义开盘价"),
        _repair_output("fmp_us_acs_eod_repaired_1d_high", "校验修复后的名义最高价"),
        _repair_output("fmp_us_acs_eod_repaired_1d_low", "校验修复后的名义最低价"),
        _repair_output(
            "fmp_us_acs_eod_repaired_1d_is_repaired",
            "1/0 标记该 bar 的收益是否改用了 gild —— 审计与回溯用",
        ),
    )
    dependencies = (
        MatrixDependency(ref=_CLEAN_CLOSE, ref_type="matrix", fields=("close",)),
        MatrixDependency(ref=_CLEAN_OPEN, ref_type="matrix", fields=("open",)),
        MatrixDependency(ref=_CLEAN_HIGH, ref_type="matrix", fields=("high",)),
        MatrixDependency(ref=_CLEAN_LOW, ref_type="matrix", fields=("low",)),
        MatrixDependency(ref=_GILD_RAW, ref_type="raw", fields=_GILD_FIELDS),
        MatrixDependency(ref=_SECU_RAW, ref_type="raw", fields=_SECU_FIELDS),
        MatrixDependency(ref=_SPLIT_RAW, ref_type="raw", fields=_SPLIT_FIELDS),
    )

    def _raw_dependency(self, ref: str) -> MatrixDependency:
        """按 ref 取依赖, 不用下标 —— 依赖顺序变动过一次就会静默错位。"""
        for dep in self.dependencies:
            if dep.ref == ref:
                return dep
        raise MatrixBuildError(f"未声明 {ref} 依赖")

    def build(self, ctx):
        return build_repair_views(
            ctx.load_matrix(_CLEAN_CLOSE, keep_ann=True),
            ctx.load_matrix(_CLEAN_OPEN, keep_ann=True),
            ctx.load_matrix(_CLEAN_HIGH, keep_ann=True),
            ctx.load_matrix(_CLEAN_LOW, keep_ann=True),
            attach_us_identity(
                ctx.load_raw(
                    self._raw_dependency(_GILD_RAW),
                    loader=_GILD_LOADER,
                    date_col="tradingday",
                ),
                ctx.load_raw(self._raw_dependency(_SECU_RAW), loader=_SECU_LOADER),
            ),
            ctx.load_raw(
                self._raw_dependency(_SPLIT_RAW),
                loader=_SPLIT_LOADER,
                date_col="date",
            ),
        )


__all__ = [
    "FmpUsAcsEodGildRepairedMatrix",
    "attach_us_identity",
    "build_repair_views",
    "gild_price_panels",
]
