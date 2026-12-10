"""FMP 美股日度行情的量化回测清洗层 + 自建全收益复权因子。

设计动机 (2026-09-02 审计, 用户批准的三层构建计划)
────────────────────────────────────────────────────────────────────────
现有全收益链条是 **provider 驱动** 的:

    raw us_acs_eod (FMP full, provider 已做拆股回溯调整)
      -> fmp_us_acs_eod_1d_close
      -> + adjDividend -> fmp_us_acs_eod_1d_close_cash_total_return_adj

即拆股复权外包给了 FMP。自建的 `fmp_us_acs_eod_1d_adj_factor` (由
splits-calendar 事件推导) 没有任何下游消费, 只是旁路审计品。实测两者在
**428 只证券上矛盾** (234 只偏离 >10x), 其中 318 只从未被任何排除清单发现,
而我们一律采信了 provider。

本模块把链条改为 **事件事实驱动**:

    raw us_acs_eod_non_split_adjusted (名义价, 一手)
      -> fmp_us_acs_eod_nominal_1d_*        [已有]
      -> bar 级清洗 -> fmp_us_acs_eod_clean_1d_*        [本模块]
      x  自建 split 因子 x 自建现金分红因子
      -> fmp_us_acs_eod_clean_1d_total_return_adj_factor [本模块]
      -> fmp_us_acs_eod_clean_1d_close_total_return_adj  [本模块]

名义价单独保留 (universe 价格门槛必须用 as-traded 价, 复权价会放过绝大多数
尺度异常标的)。

bar 级清洗四条规则 (全历史实测命中量见各规则注释)
────────────────────────────────────────────────────────────────────────
R1 pre-listed 截断    date < listed_date -> NaN
   ticker 复用的唯一可靠判据。provider 会把复用接缝**磨平** (REA 上市日接缝
   比值恰好 1.0000), 所以覆盖断档判据、量级断裂判据、价格隐含复权因子三者
   同时失明 —— 这正是 ORGO 的 SPAC 缝隐形的同一机制。
   实测 728 只证券 / 433,690 bar。真正的伤害面是**边界收益率**: 第一个合格日
   的收益 close[t]/close[t-1] 里 t-1 是别人家的价格, ATTO 因此产生
   +10,949,900% 的单日虚假收益; 截断后 62 个 |r|>50% 的虚假边界收益全部消失。
   注意: 训练器的 `date >= listed_date` 样本掩码拦不住这个 —— 掩码只屏蔽样本
   日, 特征回看窗 (LOOKBACK=150) 仍会伸进 pre-listed 区间。

R2 垃圾极小价        nominal < $0.005 -> NaN
   美股最小报价单位 $0.0001, 持续低于半美分的价格不可成交。实测 43,204 bar。

R3 孤立尖峰          单日跳出 >3x 且次日反向抵消一半以上 -> NaN
   provider 打点错误。实测 747 bar (CEAD 2014-03-14: 前后 $0.073/$0.125,
   当天 $1.99)。

R4 拼接接缝          大跳变、非尖峰、未对齐已登记事件、比值非拆股形态 -> NaN
   置空接缝那一根即可打断虚假收益, 两侧区间各自仍贡献有效收益 (代价是每处
   接缝损失 2 个收益观测)。实测 1,205 bar。
   "比值是否拆股形态"是关键分界: ZNB 与 ADD 在 2017-11-16 同日出现同一个比值
   3.651、2025-08-22 同日出现 33.33/33.11 —— 同一条数据挂在两个 ticker 上, 且
   **3.651:1 这种公司行为不存在**。真实拆股比例是整数比或小整数分数。
   比值确实是拆股形态、且该证券此类断裂不超过 3 处的 **不置空** —— 它们是 FMP
   splits 漏登记, 交 adjfactor 的推断层处理。超过 3 处的降级为接缝置空: 真实漏
   登记是稀有事件 (626 只证券中 529 只只有 1-2 处), 而同一只证券反复出现同一个
   "拆股比例" (NUKK 在 12 个不同日期都是约 125x) 是序列在两个量级间横跳。

R5 改名去重          旧 ticker 在改名日后与新 ticker 呈固定比例的数据 -> NaN
   FMP 会把旧 ticker 的完整历史**回填给新 ticker** (CVSA 的序列从 2005-01-03 起
   与 ATGE 重叠 5,436 bar; BNBX<-APDN、AGIG<-HUSA、ADAM<-NYMT 同一模式)。新
   ticker 一侧由 R1 处理, 本规则处理旧 ticker 一侧的改名后残留。
   判据不能直接信 symbol_change 表 —— 该表记的是"ticker 当年的持有者改名离开",
   之后 ticker 被新公司接手, 盲删会把 Cummins/ConocoPhillips/Jacobs/NOV/ePlus
   整只删掉 (835,799 bar)。所以要求两条序列在重叠区呈固定比例才判重复。
   实测 431 对可比中 233 对命中, 剔除 11,644 bar。

清洗后残留检验: >3x 单日跳变 3,804 处, 其中 2,478 处对齐已登记事件、
1,326 处为拆股形态比值, **无法解释的残留 = 0**。
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from quant_core.matrix import BaseMatrix, MatrixDependency, MatrixOutput
from quant_core.matrix.raw_loader import MatrixBuildError

# ── 上游矩阵 ─────────────────────────────────────────────────────────────
_NOMINAL_CLOSE = "fmp_us_acs_eod_nominal_1d_close"
_NOMINAL_OPEN = "fmp_us_acs_eod_nominal_1d_open"
_NOMINAL_HIGH = "fmp_us_acs_eod_nominal_1d_high"
_NOMINAL_LOW = "fmp_us_acs_eod_nominal_1d_low"
_NOMINAL_VOLUME = "fmp_us_acs_eod_nominal_1d_volume"
_LISTED_DATE = "fmp_us_security_static_listed_date"
_CAP_REPAIRED = "fmp_us_acs_mkt_cap_1d_market_cap_repaired"
# SPEC 0.3.37: 分红改 as-traded 名义口径, provider full close 退出 clean 链。
_CASH_DIVIDEND = "fmp_us_acs_distribution_1d_cash_dividend"
_VALIDATED_SPLIT_FACTOR = "fmp_us_acs_eod_clean_1d_split_adj_factor"
_SPLIT_EVENT_RAW = ".data/raw/fmp/global_split_event"
_SPLIT_EVENT_FIELDS = ("symbol", "date", "numerator", "denominator", "splitType")
_SPLIT_EVENT_LOADER = {
    "type": "ParquetPartitionLoader",
    "mode": "full_history",
    "select_columns": list(_SPLIT_EVENT_FIELDS),
}
_SYMBOL_CHANGE_RAW = ".data/raw/fmp/global_symbol_change_event"
_SYMBOL_CHANGE_FIELDS = ("date", "companyName", "oldSymbol", "newSymbol")
_SYMBOL_CHANGE_LOADER = {
    "type": "ParquetPartitionLoader",
    "mode": "full_history",
    "select_columns": list(_SYMBOL_CHANGE_FIELDS),
}

# ── 清洗常量 ─────────────────────────────────────────────────────────────
JUMP_RATIO = 3.0          # 量级跳变门槛
MIN_NOMINAL_PRICE = 0.005  # 美股最小报价单位 $0.0001 的 50 倍
SPIKE_REVERSAL = 0.5      # 次日反向抵消比例, 判为孤立尖峰
EVENT_TOLERANCE = 3       # 事件日对齐容差 (session)
RATIO_TOLERANCE = 0.01     # 拆股比例形态匹配容差
MAX_SIMPLE_RATIO = 20      # 简单分数 p/q 的 p,q 上限
MAX_SMALL_INTEGER = 200    # 小整数拆股比例 k:1 的 k 上限
ROUND_RATIO_STEP = 50      # 极端反拆比例必须是 50 的整数倍 (400/1000/10000 是, 10603 不是)
MAX_ROUND_RATIO = 1e5      # 圆整比例上限
MAX_MISSING_SPLITS = 3     # 单只证券可信的"未登记拆股"处数上限, 超出视为序列损坏
DUP_RATIO_TOLERANCE = 1e-4  # 新旧 ticker 比值围绕中位数的相对容差
DUP_RATIO_FRACTION = 0.90   # 重叠区呈固定比例的 bar 占比门槛, 判为同一条数据
DUP_MIN_OVERLAP = 10        # 判重所需的最小重叠 bar 数
# 新侧回填判据 (SPEC 0.3.39): 旧/新比值的**不同水平数 / 重叠 bar 数**。同一条序列被
# 施加了不同的拆股复权时, 比值是**分段恒定**的 (每段 = 一次复权差异), 水平数极少;
# 两家独立公司的比值几乎每天都是新值。实测分离度 30 倍以上:
#   应切 IAC/PPLI 0.0022 · HSON/STRR 0.0023 · EARS/CYTO 0.0063 · CLSN/IMNN 0.0078
#   应护 RDI/RDIB 0.235 · ATCO/GNSS 0.384 · DSS/QMCO 0.425 · MS/MLSS 0.448
DUP_LEVEL_RATE_MAX = 0.05   # 水平数/重叠 <= 该值判为同一序列 (两侧各留 4-6 倍余量)
DUP_LEVEL_TOLERANCE = 1e-3  # 判定"同一水平"的相对容差
PERSIST_WINDOW = 20        # 跳变后价格水平的持续性检验窗 (session)
PERSIST_MIN_OBS = 5        # 持续性检验两侧各需的最小有效 bar
PERSIST_TOLERANCE = 0.5    # |log(实际水平比 / 跳变比)| 容差, 超出即判非持续
EVENT_ALIGN_WINDOW = 5     # 事件生效日搜索窗 (±session)
EVENT_MAGNITUDE_TOLERANCE = 0.3  # |log(实测跳变 / 事件预期)| 容差
EVENT_SPAN_BARS = 3       # 允许拆股调整跨最多这么多根 bar 完成 (过渡价)
SHARES_FLOOR = 1e3        # 隐含股数物理下限
SHARES_CEIL = 5e10        # 隐含股数物理上限 (实际最大约 160 亿)
SHARES_MEDIAN_WINDOW = 251  # 隐含股数局部中位数窗口 (居中)
SHARES_MEDIAN_MIN_OBS = 20
SHARES_OUTLIER_RATIO = 5.0  # 偏离局部中位数的剔除门槛
MAX_DAILY_TOTAL_RETURN = 10.0   # 单日全收益上限 (+1000%); 超出即判数据错而非行情


def _as_biz_frame(frame: pd.DataFrame, name: str) -> pd.DataFrame:
    """统一成单层 biz_date 索引, 并校验唯一单调。"""
    if frame.empty:
        raise MatrixBuildError(f"{name} 为空")
    view = frame
    if isinstance(view.index, pd.MultiIndex):
        levels = [lv for lv in view.index.names if lv != "biz_date"]
        if "biz_date" not in (view.index.names or ()):
            raise MatrixBuildError(f"{name} 缺 biz_date 索引层")
        view = view.droplevel(levels)
    idx = pd.DatetimeIndex(view.index).normalize()
    if idx.has_duplicates or not idx.is_monotonic_increasing:
        raise MatrixBuildError(f"{name} 日期轴必须唯一且单调递增")
    out = view.copy()
    out.index = idx
    return out


def _split_like(values: np.ndarray) -> np.ndarray:
    """比值是否为真实拆股比例形态。

    三条接受路径 (取并集):
      (a) 小整数     k:1, 2 <= k <= 200
      (b) 圆整极端反拆 k:1, k <= 1e5 且 k 是 50 的整数倍 (1:400 / 1:1000 / 1:10000)
      (c) 小整数分数  p/q, p,q <= 20 (3:2 / 5:4 这类)

    (b) 的"50 整数倍"是关键约束: 仅要求"接近整数"会把数据损坏误判为拆股 ——
    SAB 在 2017-2020 的不同日期分别出现 10603:1 / 10441:1 / 8960:1 / 8651:1,
    每次都是不同的大整数, 真实公司行为不会这样。真实的极端仙股反拆比例总是
    圆整数 (1:400 / 1:1000 / 1:10000)。

    校准: 对美股轴内 4,920 条已登记 split 事件命中 95.3% (假阴性 4.7%)。未命中的
    是 103:100 这类 3% 股票股利与 80:41 这类奇异比例, 它们本来就有事件登记, 不依赖
    本判据识别 —— 本判据只用于给**未登记**的断裂做归因。
    """
    out = np.zeros(values.shape, dtype=bool)
    finite = np.isfinite(values) & (values > 0)
    if not finite.any():
        return out
    v = values[finite]
    hit = np.zeros(v.shape, dtype=bool)
    nearest = np.round(v)
    near_integer = np.abs(v - nearest) / v < RATIO_TOLERANCE
    hit |= near_integer & (nearest >= 2) & (nearest <= MAX_SMALL_INTEGER)
    hit |= (
        near_integer
        & (nearest <= MAX_ROUND_RATIO)
        & (np.mod(nearest, ROUND_RATIO_STEP) == 0)
    )
    for q in range(2, MAX_SIMPLE_RATIO + 1):
        p = np.round(v * q)
        hit |= (
            (p >= 1)
            & (p <= MAX_SIMPLE_RATIO)
            & (np.abs(v - p / q) / v < RATIO_TOLERANCE)
        )
    out[finite] = hit
    return out


def _event_mask_from_ratios(ratios: np.ndarray) -> np.ndarray:
    """已接受事件的生效日位置, 前后展开容差窗作为"已解释"掩码。"""
    changed = np.abs(ratios - 1.0) > 1e-12
    mask = np.zeros_like(changed)
    n = changed.shape[0]
    for offset in range(-EVENT_TOLERANCE, EVENT_TOLERANCE + 1):
        if offset == 0:
            mask |= changed
        elif offset > 0:
            mask[offset:] |= changed[: n - offset]
        else:
            mask[: n + offset] |= changed[-offset:]
    return mask


def _jump_persists(price: np.ndarray, jump: np.ndarray) -> np.ndarray:
    """跳变后的价格水平是否持续 (真实拆股) 还是回落 (尺度横跳)。

    判据: 跳变后 PERSIST_WINDOW 日的价格中位数 / 跳变前同窗中位数, 取对数后与
    跳变本身的对数比值比较。真实拆股两者一致 (新水平持续); 横跳则水平比≈1 而
    跳变比≈k, 差异远超容差。

    实测反例 MTP 2017-06-14: 跳变比 1000x, 但前后 20 日中位数几乎相同 (价格在
    0.1 与 109 之间反复), 水平比≈1 -> 判非持续 -> 降级为接缝置空。
    """
    out = np.zeros(price.shape, dtype=bool)
    rows = np.flatnonzero(jump.any(axis=1))
    if rows.size == 0:
        return out
    n = price.shape[0]
    with np.errstate(invalid="ignore", divide="ignore"):
        log_price = np.log(np.where(price > 0, price, np.nan))
    for i in rows:
        cols = np.flatnonzero(jump[i])
        lo = max(0, i - PERSIST_WINDOW)
        hi = min(n, i + PERSIST_WINDOW)
        before = log_price[lo:i, cols]
        after = log_price[i:hi, cols]
        n_before = np.isfinite(before).sum(axis=0)
        n_after = np.isfinite(after).sum(axis=0)
        enough = (n_before >= PERSIST_MIN_OBS) & (n_after >= PERSIST_MIN_OBS)
        med_before = np.nanmedian(np.where(np.isfinite(before), before, np.nan), axis=0)
        med_after = np.nanmedian(np.where(np.isfinite(after), after, np.nan), axis=0)
        level = med_after - med_before
        step = log_price[i, cols] - log_price[i - 1, cols] if i >= 1 else np.full(cols.size, np.nan)
        ok = enough & np.isfinite(level) & np.isfinite(step) & (
            np.abs(level - step) < PERSIST_TOLERANCE
        )
        # 证据不足时保守视为持续 (不因窗口太短而误删真实拆股)
        out[i, cols] = ok | ~enough
    return out



def _jump_bar(lp: np.ndarray, i: int, j: int, expected: float) -> int:
    """跨间隔 (i, j] 内价格真正换算尺度的那根 bar。

    逐根取「相对上一根有效价」的对数步长 (中间缺价时跨过缺口, 跳空由缺口后第一根
    有效价承担), 取最接近登记比例 ``expected`` 的那根。lp[i] 与 lp[j] 由调用方保证有效,
    故至少 j 自身有定义。
    """
    best_pos, best_err = j, np.inf
    prev = lp[i]
    for k in range(i + 1, j + 1):
        if not np.isfinite(lp[k]):
            continue
        err = abs(float(lp[k] - prev) - expected)
        if err < best_err:
            best_pos, best_err = k, err
        prev = lp[k]
    return best_pos


def _validate_events(
    price_r1r2: np.ndarray,
    dates: pd.DatetimeIndex,
    symbols: pd.Index,
    events: pd.DataFrame,
) -> tuple[np.ndarray, np.ndarray, dict[str, int]]:
    """在只施加 R1+R2 的价格上逐条验证股本事件, 返回按生效日归位的比例矩阵。

    破循环依赖的关键: 事件验证只依赖 R1 (pre-listed 截断) 与 R2 (垃圾极小价),
    这两条不需要事件知识; 验证产出的"已接受事件集"再同时驱动 R3/R4 的事件掩码
    与复权因子, 保证清洗与复权看到的是同一批事件事实。

    若二者用不同事件集会更糟: 被拒绝的事件对应的价格跳变仍被旧掩码当作"已解释"
    而不置空, 跳变完全裸露 —— 实测这样会让日收益 std 从 0.2393 恶化到 0.4139,
    比照搬错误比例还差。
    """
    ratios = np.ones((len(dates), len(symbols)), dtype="float64")
    contradicted = np.zeros((len(dates), len(symbols)), dtype=bool)
    stats = {"accepted": 0, "rejected": 0, "shifted": 0}
    if events.empty:
        return ratios, contradicted, stats
    with np.errstate(invalid="ignore", divide="ignore"):
        log_price = np.log(np.where(price_r1r2 > 0, price_r1r2, np.nan))
    step = np.full(log_price.shape, np.nan)
    step[1:] = log_price[1:] - log_price[:-1]
    position = {str(sym): idx for idx, sym in enumerate(symbols)}
    for symbol, event_date, ratio in events.itertuples(index=False):
        col = position.get(str(symbol))
        if col is None:
            continue
        ratio = float(ratio)
        if not np.isfinite(ratio) or ratio <= 0:
            continue
        expected = np.log(1.0 / ratio)
        anchor = int(dates.searchsorted(event_date, side="left"))
        lo = max(1, anchor - EVENT_ALIGN_WINDOW)
        hi = min(len(dates), anchor + EVENT_ALIGN_WINDOW + 1)
        if hi <= lo:
            stats["rejected"] += 1
            continue
        # ★ 2026-09-04: 除相邻一日步长外, 还要匹配**跨间隔**的对数比值。
        # 拆股生效日那根 bar 常是过渡价, 使调整分摊在两根 bar 上, 任何单日相邻
        # 步长都对不上登记比例。实测 GNLN 登记 1:750:
        #   06-26 $0.007 → 06-27 $3.08 (过渡日) = 440×, log 误差 0.53 > 容差 0.3 → 拒绝
        #   06-26 $0.007 → 06-30 $5.30            = 757×, log 误差 0.01 → 应当接受
        # 只看相邻步长会把这类事件系统性否决 (反向拆股仙股几乎都有过渡日),
        # 否决后裸台阶留在复权价里, 任何跨接缝的多日持有都会算出上万倍假收益。
        # 因此在 ±EVENT_SPAN_BARS 内枚举 (i<anchor<=j) 的跨间隔比值一并参与匹配。
        #
        # ★ 2026-11-16: 跨间隔候选只负责「接受/拒绝」, **生效日不能放在 j**。
        # 跨间隔比值 = 拆股跳空 + 区间内其余几天的日常涨跌; 日常涨跌恰好互相抵消时,
        # 它的误差会比拆股当天的单日步长还小, 于是赢下匹配, 而旧版把生效日记在 j ——
        # 比名义价真实跳空晚 1~3 天, 复权后出现一对 ±200% 假跳变。实测 NVDA 2024-06-10
        # 拆 10:1: 单日步长 06-07→06-10 误差 0.0075, 跨间隔 06-07→06-11 误差 0.0002
        # 胜出, 因子在 06-11 才跳 (同型: AAPL 2014-06-09 晚 3 天、TSLA 2020-08-31 晚
        # 2 天、GOOGL 2014-04-03 晚 3 天)。修正: 生效日放在 (i, j] 内**相对上一根有效
        # 价**的对数步长最接近登记比例的那根 bar —— 即价格真正换算尺度的那天; 过渡价
        # 情形 (GNLN 06-27 先跳 440x、06-30 再到 757x) 同样落在大跳那天, 而不是让
        # 过渡日先带着 +43,900% 的复权收益、再在 j 日回吐。
        cand_err: list[tuple[float, int]] = []
        finite_step = step[lo:hi, col]
        for k in range(len(finite_step)):
            if np.isfinite(finite_step[k]):
                cand_err.append((abs(float(finite_step[k]) - expected), lo + k))
        lp = log_price[:, col]
        for i in range(max(0, anchor - EVENT_SPAN_BARS), anchor):
            if not np.isfinite(lp[i]):
                continue
            for j in range(anchor, min(len(dates), anchor + EVENT_SPAN_BARS + 1)):
                if j <= i or not np.isfinite(lp[j]):
                    continue
                cand_err.append(
                    (abs(float(lp[j] - lp[i]) - expected), _jump_bar(lp, i, j, expected))
                )
        if not cand_err:
            stats["rejected"] += 1
            contradicted[lo:hi, col] = True
            continue
        err_best, pos_best = min(cand_err, key=lambda x: x[0])
        err = np.array([err_best]); best = 0
        if not np.isfinite(err[best]) or err[best] > EVENT_MAGNITUDE_TOLERANCE:
            stats["rejected"] += 1
            # 登记事件与价格矛盾 -> 该邻域两个事实源互相否证, 邻域内的量级跳变
            # 不得再当作"漏登记拆股"放过 (实测 NAKD 登记 1:15 而价格跳 195 倍、
            # HCTI 登记 1:249 而价格跳 153 倍), 一律按接缝置空。
            contradicted[lo:hi, col] = True
            continue
        effective = int(pos_best)
        if effective != anchor:
            stats["shifted"] += 1
        ratios[effective, col] *= ratio
        stats["accepted"] += 1
    return ratios, contradicted, stats


def _normalize_event_frame(
    split_raw: pd.DataFrame, symbols: pd.Index, dates: pd.DatetimeIndex
) -> pd.DataFrame:
    missing = sorted(set(_SPLIT_EVENT_FIELDS) - set(split_raw.columns))
    if missing:
        raise MatrixBuildError(f"FMP global_split_event raw 缺字段: {missing}")
    frame = split_raw.loc[:, list(_SPLIT_EVENT_FIELDS)].copy()
    frame["symbol"] = frame["symbol"].astype("string").str.strip().str.upper()
    frame["date"] = pd.to_datetime(frame["date"], errors="coerce").dt.normalize()
    for field in ("numerator", "denominator"):
        frame[field] = pd.to_numeric(frame[field], errors="coerce")
    frame = frame.dropna(subset=["symbol", "date", "numerator", "denominator"])
    frame = frame[(frame["numerator"] > 0) & (frame["denominator"] > 0)]
    frame = frame[frame["symbol"].isin(set(symbols.astype(str)))]
    frame = frame[frame["date"].between(dates.min(), dates.max())]
    frame = frame.drop_duplicates(subset=["symbol", "date", "numerator", "denominator"])
    frame["ratio"] = frame["numerator"] / frame["denominator"]
    return frame.loc[:, ["symbol", "date", "ratio"]]


def _ratio_level_rate(old_head: np.ndarray, new_head: np.ndarray) -> float | None:
    """旧/新价格比值的「不同水平数 / 重叠 bar 数」。

    同一条序列被施加了不同拆股复权时, 比值分段恒定 (每段一个水平), 该比率极小;
    两家独立公司的比值几乎每天都是新值, 该比率接近 1。返回 None 表示证据不足。
    """
    both = np.isfinite(old_head) & np.isfinite(new_head) & (new_head > 0)
    if int(both.sum()) < DUP_MIN_OVERLAP:
        return None
    rel = old_head[both] / new_head[both]
    rel = rel[np.isfinite(rel) & (rel > 0)]
    if rel.size < DUP_MIN_OVERLAP:
        return None
    levels: list[float] = []
    for value in rel:
        if not any(abs(value / level - 1.0) < DUP_LEVEL_TOLERANCE for level in levels):
            levels.append(float(value))
            if len(levels) > rel.size * DUP_LEVEL_RATE_MAX + 1:
                return 1.0        # 已超阈值, 提前退出 (避免 O(n x levels) 退化)
    return len(levels) / float(rel.size)


def _stale_after_rename(
    price: np.ndarray,
    dates: pd.DatetimeIndex,
    symbols: pd.Index,
    renames: pd.DataFrame,
) -> np.ndarray:
    """R5 改名去重: 旧 ticker 在改名日之后与新 ticker 重复的数据一律置空。

    为什么不能直接信 symbol_change: 该表记的是"该 ticker 当年的持有者改名离开",
    之后 ticker 会被新公司接手。照表直接删除会把今天仍在交易的公司整只删掉 ——
    实测 CMI (Cummins) / COP (ConocoPhillips) / J (Jacobs) / NOV / PLUS (ePlus)
    都有 1999-2003 年的改名记录, 盲删会损失 835,799 bar。

    所以判据用**数据自身作证据**: 只有当旧 ticker 在改名日之后的数据与新 ticker
    同期数据呈**固定比例** (含 1:1, 允许一个拆股缩放常数) 时, 才认定二者是同一条
    序列被挂了两个代码。实测 431 对可比中 233 对命中 (11,644 bar), 而 COP 的固定
    比例占比只有 0.0002 被正确保留。

    机制背景: FMP 会把旧 ticker 的完整历史**回填给新 ticker** —— CVSA 的价格序列
    从 2005-01-03 起与 ATGE 重叠 5,436 bar。

    ★ SPEC 0.3.39: 新 ticker 那一侧原以为由 R1 的 ipoDate 截断, **实测不成立** ——
    同一法律实体改名时 FMP 给的 ipoDate 是**原始上市日**而非改名日, R1 因此不动
    回填段。结果是新旧代码在池内各持一份同样的历史: 实测 416 对重叠 845,227 bar,
    其中 682,206 bar 落在改名日之前 (ASGN/EFOR、MMC/MRSH、OMI/ACH、MODG/CALY、
    AXL/DCH、FORD/FWDI、KIRK/TBHC、MPW/MPT 等 209 对比值恒为 1.0000)。截面里
    同一只证券被重复计数会污染 rank_cdf 标签与 KNN/相关结构。

    本版按**交易逻辑切开**而非合并 (用户 2026-09-03 裁定): "我的持仓中有代码要被
    换成新的名字, 从 broker 的角度我应该是先把手上的卖掉, 到下一个调仓日买入 ——
    那在量化数据清洗的视角也应该分开"。即:
      · 旧 ticker 保留改名日**之前**的历史 (改名后残留由固定比例判据置空, 见上)
      · 新 ticker 从改名日**起算**, 之前的回填段置空
    新侧的置空同样要数据作证据 —— 只在「改名日之前旧新两侧重叠 >= DUP_MIN_OVERLAP
    bar」时才动手, 避免 symbol_change 的脏配对误伤新 ticker 的合法前史。
    """
    drop = np.zeros(price.shape, dtype=bool)
    if renames.empty:
        return drop
    position = {str(sym): idx for idx, sym in enumerate(symbols)}
    for old_symbol, new_symbol, change_date in renames.itertuples(index=False):
        old_key, new_key = str(old_symbol), str(new_symbol)
        if old_key == new_key:
            continue  # provider 自改名脏记录 (GOAI -> GOAI, date 1969-12-31)
        old_pos, new_pos = position.get(old_key), position.get(new_key)
        if old_pos is None or new_pos is None:
            continue
        start = int(dates.searchsorted(change_date, side="left"))
        if start >= len(dates):
            continue
        old_tail = price[start:, old_pos]
        new_tail = price[start:, new_pos]
        both = np.isfinite(old_tail) & np.isfinite(new_tail) & (new_tail > 0)
        if int(both.sum()) < DUP_MIN_OVERLAP:
            continue
        rel = old_tail[both] / new_tail[both]
        rel = rel[np.isfinite(rel) & (rel > 0)]
        if rel.size < DUP_MIN_OVERLAP:
            continue
        median = float(np.median(rel))
        if median <= 0:
            continue
        fixed = float(np.mean(np.abs(rel / median - 1.0) < DUP_RATIO_TOLERANCE))
        if fixed >= DUP_RATIO_FRACTION:
            drop[start:, old_pos] = True

        # SPEC 0.3.39: 新 ticker 的改名前回填段置空。判据与旧侧同构 —— 必须是
        # **固定比例**才算回填, 不能只看日期共存: 两家独立公司同期交易同样会重叠。
        # 反例 HSON→STRR (2025-09-05): STRR 自 2021 年 DRAD 改名起就在交易, 2025
        # 年 Hudson Global 并入; 两侧比值 5.0、恒定占比仅 0.625, 只看日期重叠会把
        # Star Equity 自己 2021-2025 的历史切掉。
        if start > 0:
            level_rate = _ratio_level_rate(
                price[:start, old_pos], price[:start, new_pos]
            )
            if level_rate is not None and level_rate <= DUP_LEVEL_RATE_MAX:
                drop[:start, new_pos] = True
    return drop


def build_clean_quote_views(
    nominal_close: pd.DataFrame,
    nominal_open: pd.DataFrame,
    nominal_high: pd.DataFrame,
    nominal_low: pd.DataFrame,
    nominal_volume: pd.DataFrame,
    split_raw: pd.DataFrame,
    listed_date: pd.DataFrame,
    symbol_change: pd.DataFrame,
) -> dict[str, pd.DataFrame]:
    """五条 bar 级规则 + 事件验证, 一次产出 OHLCV 与验证后的拆股因子。

    分阶段破循环依赖:
      A. R1 (pre-listed 截断) + R2 (垃圾极小价) —— 不需要事件知识
      B. 在 A 的价格上逐条验证股本事件 -> 已接受事件集 + 生效日归位
      C. 用已接受事件集作掩码施加 R3/R4/R5
      D. 用同一事件集累乘出拆股复权因子
    C 与 D 共用同一事件集是必须的 —— 否则被拒事件对应的价格跳变会被旧掩码
    当作"已解释"而不置空, 跳变裸露, 比照搬错误比例更差。
    """
    close = _as_biz_frame(nominal_close, _NOMINAL_CLOSE)
    dates = close.index
    symbols = close.columns
    others = {
        _NOMINAL_OPEN: nominal_open,
        _NOMINAL_HIGH: nominal_high,
        _NOMINAL_LOW: nominal_low,
        _NOMINAL_VOLUME: nominal_volume,
    }
    aligned = {
        name: _as_biz_frame(frame, name).reindex(index=dates, columns=symbols)
        for name, frame in others.items()
    }
    if listed_date.empty:
        raise MatrixBuildError(f"{_LISTED_DATE} 快照为空")
    listed_series = pd.to_datetime(
        listed_date.iloc[-1], errors="coerce"
    ).reindex(symbols)

    price = close.to_numpy(dtype="float64", copy=True)

    # ── R1 pre-listed 截断 —— **已停用** (SPEC 0.3.41) ─────────────────
    # 用户 2026-09-03 裁定: "即便分拆, 也是同一个公司的行为应该是能够正常延续的。
    # gild 的逻辑是正确的。所以 R1 就关掉, FMP 只提供价格, gild 提供掩码"。
    #
    # 实测 R1 用 FMP `ipoDate` 截断, 剔掉了 252,451 bar / 1,137 只在 gild 看来处于
    # 有效期内的数据, 而那些 ipoDate 大量是错的:
    #   CR   FMP 2023-03-29 (Crane 分拆日) vs gild 1936-10-26  → R1 砍掉 4,590 bar
    #   IIVI FMP 2020-07-02              vs gild 1987-01-01   → 砍掉 3,902 bar
    #   SNA  FMP 2017-03-02              vs gild 1941-09-15   → 砍掉 3,061 bar
    #   AA   FMP 2016-11-01              vs gild 1951-06-11   → 砍掉 2,979 bar
    #
    # 上市/退市边界的唯一事实源现在是 gild (`gild_us_eq_stock_1d_is_active`), 由池层
    # 施加。本层只做 bar 级数据卫生 (R2 垃圾极小价 / R3 孤立尖峰 / R4 拼接接缝 /
    # R5 改名去重), 不再判定"这只证券那天该不该存在"。
    #
    # listed_date 依赖仍保留 —— R4 的接缝判定需要它做邻域上下文。
    drop_pre_listed = np.zeros_like(close.to_numpy(dtype="float64"), dtype=bool)

    # ── R2 垃圾极小价 ───────────────────────────────────────────────────
    drop_micro = np.isfinite(price) & (price < MIN_NOMINAL_PRICE)

    working = price.copy()
    working[drop_pre_listed | drop_micro] = np.nan

    # ── 阶段 B: 在 R1+R2 价格上验证事件 ────────────────────────────────
    event_frame = _normalize_event_frame(split_raw, symbols, dates)
    accepted_ratios, contradicted, event_stats = _validate_events(
        working, dates, symbols, event_frame
    )

    # ── 量级跳变归因 (掩码来自已接受事件, 与因子同源) ──────────────────
    with np.errstate(invalid="ignore", divide="ignore"):
        log_price = np.log(np.where(working > 0, working, np.nan))
    delta = np.full_like(log_price, np.nan)
    delta[1:] = log_price[1:] - log_price[:-1]
    big = np.isfinite(delta) & (np.abs(delta) > np.log(JUMP_RATIO))
    events = _event_mask_from_ratios(accepted_ratios)

    nxt = np.full_like(delta, np.nan)
    nxt[:-1] = delta[1:]
    reversed_next = np.isfinite(nxt) & (
        np.abs(delta + nxt) < SPIKE_REVERSAL * np.abs(delta)
    )

    # ── R3 孤立尖峰 ─────────────────────────────────────────────────────
    drop_spike = big & reversed_next & ~events

    # ── R4 拼接接缝 (比值非拆股形态) ────────────────────────────────────
    with np.errstate(invalid="ignore", divide="ignore"):
        ratio = np.exp(delta)
        candidate = np.where(
            ratio > 1.0, ratio, np.where(ratio > 0, 1.0 / np.where(ratio > 0, ratio, np.nan), np.nan)
        )
    is_split_shaped = _split_like(candidate)
    unexplained = big & ~reversed_next & ~events

    # ── 持续性检验: 真实拆股后新价格水平永不回到旧尺度 ─────────────────
    # MTP 2017-06 的典型反例: 0.1091 -> 109.06 (x1000) -> 停留一天 -> 0.1084 回落
    # -> 108.40 (又 x1000) -> 0.1036 回落。R3 只看次日反向, 两天平台漏掉;
    # R4 又因 1000 是 50 的整数倍而判其为"拆股形态"。持续性检验直接否掉它:
    # 跳变后 20 日的价格中位数 / 跳变前 20 日的中位数, 应当≈跳变比例本身。
    persistent = _jump_persists(working, big)

    # 比值像拆股 + 未登记 -> 候选"漏登记拆股", 但必须通过频次约束与持续性。
    # 真实漏登记是稀有事件: 实测 626 只证券中 432 只只有 1 处、97 只 2 处、36 只 3 处;
    # 而 61 只证券独占 841 处 (NUKK 143 处 / CYCC 58 处)。同一只证券反复出现同一个
    # "拆股比例" (NUKK 在 12 个不同日期都是约 125x) 不可能是公司行为 —— 那是价格序列
    # 在两个量级间横跳。超过阈值的一律降级为接缝置空。
    missing_split_candidate = (
        unexplained & is_split_shaped & persistent & ~contradicted
    )
    per_symbol_count = missing_split_candidate.sum(axis=0)
    corrupted_symbol = per_symbol_count > MAX_MISSING_SPLITS
    # ★ 2026-09-04 修: `contradicted` 从 `unexplained` 的乘数项提到并集 ——
    # 原式要求 `unexplained = big & ~reversed_next & ~events`, 即必须在 R2 后的
    # 价格上**观察到**跳变才置空。但 R2 删掉的正是那根 bar, `big` 恒为 False,
    # 于是"登记事件与价格矛盾 → 邻域按接缝置空"这条从未真正生效 (实测被拒事件
    # 附近只有 R2 删的那一天是 NaN, 两侧仍处不同股数尺度, 任何跨接缝的多日持有
    # 都会算出上万倍的假收益)。登记事件与价格互相否证时, 该邻域本身就不可信,
    # 应无条件置空, 不以"能否观察到跳变"为前提。
    drop_seam = (
        unexplained & (~is_split_shaped | ~persistent | corrupted_symbol[None, :])
    ) | contradicted

    # ── R5 改名去重 ─────────────────────────────────────────────────────
    renames = symbol_change.loc[:, ["oldSymbol", "newSymbol", "date"]].copy()
    renames["oldSymbol"] = renames["oldSymbol"].astype("string").str.strip().str.upper()
    renames["newSymbol"] = renames["newSymbol"].astype("string").str.strip().str.upper()
    renames["date"] = pd.to_datetime(renames["date"], errors="coerce").dt.normalize()
    renames = renames.dropna().drop_duplicates()
    drop_rename = _stale_after_rename(working, dates, symbols, renames)

    drop_all = drop_pre_listed | drop_micro | drop_spike | drop_seam | drop_rename
    keep = ~drop_all

    index = pd.MultiIndex.from_arrays([dates, dates], names=["ann_date", "biz_date"])

    def emit(values: np.ndarray) -> pd.DataFrame:
        out = np.where(keep, values, np.nan)
        return pd.DataFrame(out.astype("float32"), index=index, columns=symbols)

    # ── 阶段 D: 同一事件集累乘出拆股复权因子 ──────────────────────────
    cumulative = np.cumprod(accepted_ratios, axis=0)
    if not np.isfinite(cumulative).all() or (cumulative <= 0).any():
        raise MatrixBuildError("验证后拆股因子累乘溢出或非正")
    kept_price = np.where(keep, price, np.nan)
    valid = np.isfinite(kept_price) & (kept_price > 0)
    has_any = valid.any(axis=0)
    anchor_pos = np.where(has_any, valid.argmax(axis=0), 0)
    anchors = cumulative[anchor_pos, np.arange(cumulative.shape[1])]
    with np.errstate(invalid="ignore", divide="ignore"):
        split_factor_values = np.where(
            has_any[None, :], cumulative / anchors[None, :], np.nan
        )
    split_factor_values = np.where(valid, split_factor_values, np.nan)

    return {
        "fmp_us_acs_eod_clean_1d_split_adj_factor": pd.DataFrame(
            split_factor_values.astype("float32"), index=index, columns=symbols
        ),
        "fmp_us_acs_eod_clean_1d_close": emit(price),
        "fmp_us_acs_eod_clean_1d_open": emit(
            aligned[_NOMINAL_OPEN].to_numpy(dtype="float64", copy=False)
        ),
        "fmp_us_acs_eod_clean_1d_high": emit(
            aligned[_NOMINAL_HIGH].to_numpy(dtype="float64", copy=False)
        ),
        "fmp_us_acs_eod_clean_1d_low": emit(
            aligned[_NOMINAL_LOW].to_numpy(dtype="float64", copy=False)
        ),
        "fmp_us_acs_eod_clean_1d_volume": emit(
            aligned[_NOMINAL_VOLUME].to_numpy(dtype="float64", copy=False)
        ),
    }


def build_clean_market_cap_view(
    cap_repaired: pd.DataFrame,
    clean_close: pd.DataFrame,
) -> pd.DataFrame:
    """市值清洗: 与清洗价对齐, 再按隐含股数的物理边界与局部中位数剔离群。

    marketCap 是不复权的经济量 (price x shares), 除以名义价即真实隐含股数。
    拆股不改变市值, 所以**非事件日的市值量级跳变一律可疑**。
    """
    close = _as_biz_frame(clean_close, "fmp_us_acs_eod_clean_1d_close")
    dates = close.index
    symbols = close.columns
    cap = _as_biz_frame(cap_repaired, _CAP_REPAIRED).reindex(
        index=dates, columns=symbols
    )
    price = close.to_numpy(dtype="float64", copy=False)
    values = cap.to_numpy(dtype="float64", copy=True)

    # 与清洗价对齐: 价格被剔除的 bar, 市值同步剔除, 保证 cap/price=股数 口径一致
    values[~np.isfinite(price)] = np.nan

    with np.errstate(invalid="ignore", divide="ignore"):
        shares = np.where((values > 0) & (price > 0), values / price, np.nan)

    # 物理边界
    out_of_bounds = np.isfinite(shares) & (
        (shares < SHARES_FLOOR) | (shares > SHARES_CEIL)
    )
    values[out_of_bounds] = np.nan
    shares[out_of_bounds] = np.nan

    # 局部中位数离群 (一条规则同时覆盖 10^k 尺度偏移、季度末孤岛、任意尺度错位)
    shares_frame = pd.DataFrame(shares, index=dates, columns=symbols)
    local_median = shares_frame.rolling(
        SHARES_MEDIAN_WINDOW, center=True, min_periods=SHARES_MEDIAN_MIN_OBS
    ).median()
    with np.errstate(invalid="ignore", divide="ignore"):
        deviation = shares_frame.to_numpy(dtype="float64") / local_median.to_numpy(
            dtype="float64"
        )
    outlier = np.isfinite(deviation) & (
        (deviation > SHARES_OUTLIER_RATIO) | (deviation < 1.0 / SHARES_OUTLIER_RATIO)
    )
    values[outlier] = np.nan

    # 事件日之外的残留量级跳变不再处理: 微盘毒性融资导致的真实 10x 增发存在,
    # 逐条追下去会误杀真事件。残留量记录在 known_limitations。

    index = pd.MultiIndex.from_arrays([dates, dates], names=["ann_date", "biz_date"])
    return pd.DataFrame(values.astype("float32"), index=index, columns=symbols)



def build_liquidity_static_views(
    clean_close: pd.DataFrame,
    clean_volume: pd.DataFrame,
) -> dict[str, pd.DataFrame]:
    """逐证券的流动性静态度量: 日均成交额中位数与零成交日占比。

    用途是 universe 的数据质量门, 不是交易信号 —— 它把"数据是否可信"与"标的是否
    值得建模"分开: 一只日均成交额几万美元、且 20% 以上交易日根本没成交的证券,
    其价格序列无法验证, 极端波动既不能证真也不能证伪。

    实测极端波动标的 (155 只) 与其余 (6,203 只) 的对比:
      日均成交额中位  $213,384  vs  $2,580,773   (12 倍)
      已退市占比         46.5%  vs       32.6%
    但两组重叠严重 —— 单用成交额门槛剔到 87/155 就要连带剔掉 1,561 只正常证券
    (25.9%)。所以门槛取"薄" AND "常常无成交"的交集 (159 只 / 2.5%), 只捞数据
    确实不可信的那部分, 而 Intercept ($36.5M/日) / fuboTV ($35.3M/日) /
    Madrigal ($6.1M/日) 这些真公司的真实二元事件波动保留。
    """
    close = _as_biz_frame(clean_close, "fmp_us_acs_eod_clean_1d_close")
    volume = _as_biz_frame(clean_volume, "fmp_us_acs_eod_clean_1d_volume").reindex(
        index=close.index, columns=close.columns
    )
    price = close.to_numpy(dtype="float64", copy=False)
    shares = volume.to_numpy(dtype="float64", copy=False)
    both = np.isfinite(price) & np.isfinite(shares)
    turnover = np.where(both, price * shares, np.nan)
    with np.errstate(invalid="ignore"):
        median_turnover = np.nanmedian(
            np.where(np.isfinite(turnover), turnover, np.nan), axis=0
        )
        zero_fraction = np.nanmean(
            np.where(np.isfinite(shares), (shares == 0).astype("float64"), np.nan),
            axis=0,
        )
    snapshot = pd.Index([close.index[-1]], name="snapshot")
    return {
        "fmp_us_acs_liquidity_static_median_turnover": pd.DataFrame(
            [median_turnover.astype("float32")], index=snapshot, columns=close.columns
        ),
        "fmp_us_acs_liquidity_static_zero_volume_fraction": pd.DataFrame(
            [zero_fraction.astype("float32")], index=snapshot, columns=close.columns
        ),
    }


def build_clean_total_return_views(
    clean_close: pd.DataFrame,
    split_factor: pd.DataFrame,
    cash_dividend: pd.DataFrame,
    *,
    close_label: str = "fmp_us_acs_eod_clean_1d_close",
    output_name: str = "fmp_us_acs_eod_clean_1d_total_return_adj_factor",
) -> dict[str, pd.DataFrame]:
    """自建全收益复权因子 = 自建 split 因子 x 自建现金分红因子。

    分红因子 = cumprod(1 + D_e / P_e)。SPEC 0.3.37: **分子分母同为 as-traded** ——
    D_e 取 raw `dividend` (名义原始金额), P_e 取清洗名义 close 自身。

    旧口径取 provider `adjDividend` / provider full close, 靠"分子分母被同一累计
    拆股因子缩放、比值是尺度不变量"成立; 但 provider 的 split 判断出错时会**同时
    放大分子** (实测 adjDividend 最大 4.8e8), 比值随之失真 —— 实测 D/P 最大冲到
    132,456。改同尺度 as-traded 后 D/P 最大 50.23、q0.9999 由 32.4 降到 20.9,
    中位数不变, 且 provider 的复权判断彻底退出本链。

    SPEC 0.3.37: 只产出因子本体, 不再产出预复权四价 —— matrix 只出事实,
    复权由消费层做 `名义价 x 因子`。

    SPEC 0.3.38: `close_label` / `output_name` 参数化, 让可建模池层用**池约束
    close 作分母**复用同一套分红/累乘逻辑 (见 matrix/fmp/us_acs_modelable.py)。
    分母换成池版后, 落在支持区间外的分红事件自然取不到分母而不计入 —— 这正是
    池层要的口径。
    """
    close = _as_biz_frame(clean_close, close_label)
    dates = close.index
    symbols = close.columns
    factor = _as_biz_frame(split_factor, _VALIDATED_SPLIT_FACTOR).reindex(
        index=dates, columns=symbols
    )
    dividend = _as_biz_frame(cash_dividend, _CASH_DIVIDEND).reindex(
        index=dates, columns=symbols
    )

    div = dividend.to_numpy(dtype="float64", copy=False)
    # 分母 = 清洗名义 close 自身, 与名义分红同尺度 (SPEC 0.3.37)
    ref = close.to_numpy(dtype="float64", copy=False)
    with np.errstate(invalid="ignore", divide="ignore"):
        yield_ = np.where(np.isfinite(div) & (div > 0) & (ref > 0), div / ref, 0.0)
    if (yield_ >= 1.0).any():
        yield_ = np.where(yield_ >= 1.0, 0.0, yield_)  # 单次分红 >= 100% 价格视为脏数据
    growth = 1.0 + yield_
    dividend_factor = np.cumprod(growth, axis=0)

    split_values = factor.to_numpy(dtype="float64", copy=False)
    total = split_values * dividend_factor

    # 后复权锚: 每只证券首个有效 bar = 1, 历史不因未来事件被整体改写
    price = close.to_numpy(dtype="float64", copy=False)
    valid = np.isfinite(price) & (price > 0) & np.isfinite(total) & (total > 0)
    has_any = valid.any(axis=0)
    anchor_pos = np.where(has_any, valid.argmax(axis=0), 0)
    anchors = total[anchor_pos, np.arange(total.shape[1])]
    with np.errstate(invalid="ignore", divide="ignore"):
        normalized = np.where(has_any[None, :], total / anchors[None, :], np.nan)
    normalized = np.where(np.isfinite(price), normalized, np.nan)
    adjusted_close = np.where(np.isfinite(price), price * normalized, np.nan)

    # ── 幅度上限: 单日全收益 > +1000% 判为数据错而非行情 ────────────────
    # 真实的股票单日收益有物理上限: 生物科技二元事件 (FDA/临床数据) 顶到 +500~800%,
    # meme 挤空同量级。流动性正常的主板股票单日 > +1000% 在美股历史上极为罕见。
    # 实测全轴只命中 11 个 bar / 10 只证券 (占收益观测 0.00007%), 极其外科手术式 ——
    # 保留 Intercept +281% / fuboTV +251% / Madrigal +268% 这类真实事件, 只杀
    # NAKD +18,144% (登记 1:15 而价格跳 195 倍) 与 DPW +82,468% 这类确定的数据错。
    with np.errstate(invalid="ignore", divide="ignore"):
        step_return = np.full(adjusted_close.shape, np.nan)
        step_return[1:] = adjusted_close[1:] / adjusted_close[:-1] - 1.0
    over_cap = np.isfinite(step_return) & (np.abs(step_return) > MAX_DAILY_TOTAL_RETURN)
    if over_cap.any():
        adjusted_close = np.where(over_cap, np.nan, adjusted_close)
        normalized = np.where(over_cap, np.nan, normalized)

    # SPEC 0.3.37: 只产出因子。四价复权移交消费层 (`名义价 x 因子`), 数值等价。
    # 幅度上限置空的 bar 已在 normalized 上生效, 消费层乘出来自然带同一掩码。
    index = pd.MultiIndex.from_arrays([dates, dates], names=["ann_date", "biz_date"])
    return {
        output_name: pd.DataFrame(
            normalized.astype("float32"), index=index, columns=symbols
        ),
    }


def _clean_output(matrix_name: str, field: str, description: str) -> MatrixOutput:
    return MatrixOutput(
        matrix_name,
        fields_spec={"field": field},
        md_overrides={
            "matrix_source": (
                "FMP non-split-adjusted nominal OHLCV + self-built split event factor "
                "+ security master ipoDate"
            ),
            "transform_desc": description,
            "extract_snippet": (
                "R1 date<listed_date -> NaN; R2 nominal<$0.005 -> NaN; "
                "R3 isolated spike (>3x reversed next session) -> NaN; "
                "R4 splice seam (>3x, unaligned to event, ratio not split-shaped) -> NaN"
            ),
        },
    )


_CLEAN_LIMITATIONS = (
    "清洗只做 bar 级置空, 不改任何比例、不插值、不前向填充。",
    "R1 依赖 security master 的 ipoDate, 该字段为 NON_PIT 当前快照; provider 自身"
    "存在错误 (IIVI 记为 2020-07-02 而 II-VI 实际 1987 年上市, PARA 被标为 "
    "\"Banzai International\"), 会导致个别证券被过度截断。",
    "★ OTC→主板转板日尚未处理: FMP 的 ipoDate 对转板证券给的是 OTC 时代的上市日 "
    "(PRTG 记为 2002-01-02 而实际 2021-02 登陆 Nasdaq), R1 因此不截断那段 OTC 历史。"
    "曾用 SEC Form 8-A12B 的'申报份数 + 申报前价格水平'做启发式判定, 已废弃 —— "
    "8-A12B 是按证券类别注册的法律文件, 用份数计数替代事实会毁数据 (1962 年上市的"
    "波音在 2004-2026 窗口里唯一那份 8-A12B 是债券注册, 却因'只有一份'被截掉 20 年"
    "历史; Yahoo 交叉验证显示 1,830 只被误截超过一年)。正确做法是读申报正文的 "
    "'Title of each class to be so registered' —— 只有注册标的为 common/ordinary "
    "shares 的那次申报才是股权上市事件。该类别数据待接入。",
    "R1 同时截掉了\"前身延续\"类证券的前段 (CR 2023 年从 Crane Holdings 分拆等, "
    "实测 187 只 / 302,728 bar)。这是有意的: 分拆本身是改变一股代表什么的股本事件, "
    "今天这个实体的收益历史只能回溯到它自己开始交易那天。",
    "已并购 SPAC 的并购前信托钉价区间不在本层处理 (需 mergers-acquisitions 事实源), "
    "未并购 SPAC 由 fmp_us_security_static_is_primary_common_non_adr_clean 在身份层剔除。",
    "比值为拆股形态但无事件登记的断裂 (实测 1,604 处) 故意不置空, 它们是 FMP "
    "splits-calendar 漏登记, 属待补事实而非脏数据。★ 代价已实测: 这类断裂在复权后"
    "表现为巨额假收益 —— BHAT 2022-08-18 名义价 0.0194→0.185 (9.54x, 约等于一次未"
    "登记的 1:10 缩股), 复权日收益 +853.61%; 同类还有 MMAT +845.80% / OREX +905.00% "
    "/ CAPR +371.07% / ATCO +531.45%。OHLC 分解可辅助识别 (这些 bar 开盘即跳到新水平"
    "而盘中振幅极小, 与 GLSI 2020-12-09 那种真实事件 —— 跳空 +209% 后盘中再 +255%、"
    "最高冲到开盘价 9.8 倍 —— 形态不同), 但真实消息跳空 (ICPT 2014-01-09 NASH 数据) "
    "同样开盘即跳, 单靠该形态无法定论。需外部行情源交叉验证后按事实补登事件。",
    "R5 同时截断新 ticker 的改名前回填段 (SPEC 0.3.39): FMP 把旧 ticker 完整历史回填"
    "给新 ticker, 而同一实体改名时 ipoDate 仍是原始上市日, R1 不动回填段 —— 实测 416 "
    "对在池内重叠 845,227 bar (682,206 落在改名日之前)。按用户裁定的交易逻辑切开而非"
    "合并 (改名等同卖旧买新)。新侧判据用**比值的分段恒定性**而非单一固定比值: 同一条"
    "序列被施加了不同拆股复权时比值分段恒定 (每段一次复权差异), 不同水平数极少; 两家"
    "独立公司的比值几乎每天都是新值。指标 = 不同水平数/重叠 bar 数, 实测分离 30 倍以上 "
    "(应切 IAC/PPLI 0.0022 · HSON/STRR 0.0023 · EARS/CYTO 0.0063 · CLSN/IMNN 0.0078; "
    "应护 RDI/RDIB 0.235 · ATCO/GNSS 0.384 · DSS/QMCO 0.425 · MS/MLSS 0.448), 阈值 0.05 "
    "两侧各留 4-6 倍余量。实测 299 对命中 (537,826 bar / 2.78%), 39 对被保护。"
    "★ 先用过单一固定比值判据, 会漏掉两侧复权口径不同的重复对 (CLSN/IMNN 恒定占比仅 "
    "13%、EARS/CYTO 46.7%); 也曾误以为 HSON→STRR 属'新代码本有自己历史'而保护它 —— "
    "实测 STRR 的 2005-2025 段就是 HSON 的 (比值 2021-23 恒为 0.2、2024 起 1.0, 两个"
    "水平即 5:1 复权差), DRAD 根本不在清洗价内。只看日期共存会误伤, 只看单一比值会漏收。",
)


class FmpUsAcsEodCleanMatrix(BaseMatrix):
    """名义 OHLCV 的量化回测清洗层。"""

    matrix_name = "fmp_us_acs_eod_clean_1d_close"
    source = "fmp"
    author = "panyue"
    form = "OTV"
    matrix_source = (
        "FMP non-split-adjusted nominal OHLCV + self-built split event factor "
        "+ security master ipoDate"
    )
    transform_desc = (
        "bar-level cleaning of as-traded nominal OHLCV: pre-listed truncation, "
        "sub-tick price removal, isolated spike removal, splice seam removal"
    )
    derivation = "source_normalized"
    owner_code = "data/matrix/fmp/us_acs_quote_clean.py"
    rebuild_hint = (
        "先重建 fmp_us_acs_eod_nominal_1d_* 与 fmp_us_security_static_listed_date, "
        "再 build 任一声明产出名 (split 事件直接读 raw/fmp/global_split_event, "
        "不依赖已退役的 fmp_us_acs_eod_1d_adj_factor)"
    )
    scope = "FMP US EOD 证券轴; as-traded 名义价, universe 价格门槛应消费本矩阵"
    adjusted = "未复权 (as-traded); 复权走 fmp_us_acs_eod_clean_1d_total_return_adj_factor"
    frequency = "1d"
    known_limitations = _CLEAN_LIMITATIONS + (
        "R1b 用 SEC Form 8-A12B 补 FMP ipoDate 漏掉的 OTC->主板转板日: 只采信整个"
        "历史里仅有一份 8-A12B 且落在 R1 窗内的证券 (750 只 / 1,430,669 bar)。"
        "8-A12B 按证券类别注册, 长期主板公司会因债券/优先股注册而有多份 "
        "(AAPL 6 份 / KO 10 份), 取首份会误截 AAPL 2,483 个 bar。",
        "★ R1b 已于 2026-09-02 停用 (Yahoo 交叉验证证伪): 原判据取并集会把 1962 年"
        "上市的波音截掉 20 年 —— 它在 2004-2026 窗口里唯一那份 8-A12B 是债券注册, "
        "而'只有一份'这条就触发了。实测 1,830 只 (46.8%) 被误截超过一年。判据必须读"
        "申报正文的 'Title of each class' 才能区分股权注册与债券注册, 靠份数与价格"
        "水平都推不出来。当前只保留 R1 (FMP ipoDate) 的截断。",
        "股本事件逐条经名义价验证: 事件日 +/-5 session 内最佳匹配的对数误差须 < 0.3, "
        "否则整条事件丢弃且其对应的价格跳变按接缝置空。实测 provider 事件表有 17.4% "
        "量级矛盾 (ABVC 2015-08-13 登记 1:5000 而价格未动) 与 9.7% 生效日偏移 "
        "(PRTG 2020-06-04 登记 1:100 而价格 06-05 才换算)。",
        "生效日 = 名义价真正换算尺度的那根 bar (2026-11-16 修): 跨间隔比值匹配胜出时, "
        "旧版把生效日记在区间末端, 比真实跳空晚 1~3 天, 复权后出现一对 ±200% 假跳变 "
        "(NVDA 2024-06-10 / AAPL 2014-06-09 / TSLA 2020-08-31 / AMZN 2022-06-06 等); "
        "现改为区间内对数步长最接近登记比例的那根。",
        "清洗掩码与拆股因子必须同源于已接受事件集 —— 用未验证掩码配验证后因子会让"
        "被拒事件的价格跳变裸露, 实测日收益 std 从 0.2393 恶化到 0.4139。",
    )
    outputs = (
        _clean_output(
            "fmp_us_acs_eod_clean_1d_split_adj_factor",
            "split_adj_factor",
            "验证后的拆股复权乘数; 只含名义价能证实的事件, 生效日按实测跳变归位",
        ),
        _clean_output(
            "fmp_us_acs_eod_clean_1d_close",
            "close",
            "清洗后名义收盘价 (as-traded, 未复权)",
        ),
        _clean_output(
            "fmp_us_acs_eod_clean_1d_open",
            "open",
            "清洗后名义开盘价; 掩码与 close 完全一致",
        ),
        _clean_output(
            "fmp_us_acs_eod_clean_1d_high",
            "high",
            "清洗后名义最高价; 掩码与 close 完全一致",
        ),
        _clean_output(
            "fmp_us_acs_eod_clean_1d_low",
            "low",
            "清洗后名义最低价; 掩码与 close 完全一致",
        ),
        _clean_output(
            "fmp_us_acs_eod_clean_1d_volume",
            "volume",
            "清洗后原始成交量; 掩码与 close 完全一致",
        ),
    )
    dependencies = (
        MatrixDependency(ref=_NOMINAL_CLOSE, ref_type="matrix", fields=("close",)),
        MatrixDependency(ref=_NOMINAL_OPEN, ref_type="matrix", fields=("open",)),
        MatrixDependency(ref=_NOMINAL_HIGH, ref_type="matrix", fields=("high",)),
        MatrixDependency(ref=_NOMINAL_LOW, ref_type="matrix", fields=("low",)),
        MatrixDependency(ref=_NOMINAL_VOLUME, ref_type="matrix", fields=("volume",)),
        MatrixDependency(
            ref=_SPLIT_EVENT_RAW, ref_type="raw", fields=_SPLIT_EVENT_FIELDS
        ),
        MatrixDependency(ref=_LISTED_DATE, ref_type="matrix", fields=("ipoDate",)),
        MatrixDependency(
            ref=_SYMBOL_CHANGE_RAW, ref_type="raw", fields=_SYMBOL_CHANGE_FIELDS
        ),
    )

    def _raw_dependency(self, ref: str) -> MatrixDependency:
        """按 ref 取依赖, 不用下标 —— 依赖顺序变动过一次就会静默错位。"""
        for dep in self.dependencies:
            if dep.ref == ref:
                return dep
        raise MatrixBuildError(f"未声明 {ref} 依赖")

    def build(self, ctx):
        return build_clean_quote_views(
            ctx.load_matrix(_NOMINAL_CLOSE, keep_ann=True),
            ctx.load_matrix(_NOMINAL_OPEN, keep_ann=True),
            ctx.load_matrix(_NOMINAL_HIGH, keep_ann=True),
            ctx.load_matrix(_NOMINAL_LOW, keep_ann=True),
            ctx.load_matrix(_NOMINAL_VOLUME, keep_ann=True),
            ctx.load_raw(
                self._raw_dependency(_SPLIT_EVENT_RAW),
                loader=_SPLIT_EVENT_LOADER,
                date_col="date",
            ),
            ctx.load_matrix(_LISTED_DATE),
            ctx.load_raw(
                self._raw_dependency(_SYMBOL_CHANGE_RAW),
                loader=_SYMBOL_CHANGE_LOADER,
                date_col="date",
            ),
        )


class FmpUsAcsMktCapCleanMatrix(BaseMatrix):
    """市值清洗层: 与清洗价对齐 + 隐含股数物理边界 + 局部中位数离群剔除。"""

    matrix_name = "fmp_us_acs_mkt_cap_clean_1d_market_cap"
    source = "fmp"
    author = "panyue"
    form = "OTV"
    matrix_source = "FMP repaired marketCap + cleaned nominal close"
    transform_desc = (
        "align to cleaned price mask; drop implied-share physical outliers "
        "(<1e3 or >5e10 shares); drop >5x deviation from centered 251d rolling median"
    )
    derivation = "source_normalized"
    owner_code = "data/matrix/fmp/us_acs_quote_clean.py"
    rebuild_hint = (
        "先重建 fmp_us_acs_mkt_cap_1d_market_cap_repaired 与 "
        "fmp_us_acs_eod_clean_1d_close, 再 build 本矩阵"
    )
    scope = "FMP US EOD 证券轴; 不复权的市值经济量"
    adjusted = "不复权 (拆并股不改变总市值)"
    frequency = "1d"
    known_limitations = (
        "上游 repaired 矩阵只修\"被一致隐含股数夹住的 10^k 孤岛\", 单向尺度偏移由本层"
        "的物理边界与局部中位数规则兜底。",
        "清洗后仍有非事件日的市值量级跳变残留 (>3x 约 2,600 处, 其中约 1,000 处是"
        "价格驱动即真实)。股数驱动的残留未进一步处理 —— 微盘毒性融资导致的真实 10x "
        "增发存在, 逐条剔除会误杀真事件。",
        "局部中位数窗口居中 251 日, 用到未来 125 日信息, 属数据清洗层的有意前视: "
        "该矩阵不得用于生成交易信号的时点判断, 只作截面规模度量。",
        "隐含股数 = marketCap / 清洗后名义价, 是 provider 市值的反解, 不是股本事实源。"
        "(原指向的 fmp_us_acs_float_static_outstanding_shares 已于 SPEC 0.3.38 退役 —— "
        "零消费者且 provider 对已退市证券覆盖不足; 需股本事实请回 "
        ".data/raw/fmp/us_security_master_snapshot。)",
    )
    dependencies = (
        MatrixDependency(ref=_CAP_REPAIRED, ref_type="matrix", fields=("marketCap",)),
        MatrixDependency(
            ref="fmp_us_acs_eod_clean_1d_close", ref_type="matrix", fields=("close",)
        ),
    )

    def build(self, ctx):
        return build_clean_market_cap_view(
            ctx.load_matrix(_CAP_REPAIRED, keep_ann=True),
            ctx.load_matrix("fmp_us_acs_eod_clean_1d_close", keep_ann=True),
        )



class FmpUsAcsLiquidityStaticMatrix(BaseMatrix):
    """逐证券流动性静态度量, 供 universe 数据质量门消费。"""

    matrix_name = "fmp_us_acs_liquidity_static_median_turnover"
    source = "fmp"
    author = "panyue"
    form = "OV"
    matrix_source = "cleaned nominal close x cleaned volume"
    transform_desc = (
        "per-symbol median daily turnover (price x volume) and zero-volume day fraction "
        "over the cleaned history"
    )
    derivation = "source_normalized"
    owner_code = "data/matrix/fmp/us_acs_quote_clean.py"
    rebuild_hint = "先重建 fmp_us_acs_eod_clean_1d_close 与 ..._volume, 再全历史重建"
    scope = "FMP US EOD 证券轴"
    adjusted = "not applicable"
    frequency = "static"
    known_limitations = (
        "全历史单值, NON_PIT: 不得用于逐日的可交易性判断, 只作 universe 的数据质量门。",
        "成交额用清洗后的名义价 x 原始成交量; 名义价被剔除的 bar 不参与统计。",
        "零成交日占比对长期停牌/退市前夕的证券偏高, 这正是要捞的目标。",
    )
    outputs = (
        MatrixOutput(
            "fmp_us_acs_liquidity_static_median_turnover",
            fields_spec={"field": "median_turnover"},
            md_overrides={
                "matrix_source": "cleaned nominal close x cleaned volume",
                "transform_desc": "全历史日成交额中位数 (美元)",
            },
        ),
        MatrixOutput(
            "fmp_us_acs_liquidity_static_zero_volume_fraction",
            fields_spec={"field": "zero_volume_fraction"},
            md_overrides={
                "matrix_source": "cleaned volume",
                "transform_desc": "成交量为 0 的交易日占比",
            },
        ),
    )
    dependencies = (
        MatrixDependency(
            ref="fmp_us_acs_eod_clean_1d_close", ref_type="matrix", fields=("close",)
        ),
        MatrixDependency(
            ref="fmp_us_acs_eod_clean_1d_volume", ref_type="matrix", fields=("volume",)
        ),
    )

    def build(self, ctx):
        return build_liquidity_static_views(
            ctx.load_matrix("fmp_us_acs_eod_clean_1d_close", keep_ann=True),
            ctx.load_matrix("fmp_us_acs_eod_clean_1d_volume", keep_ann=True),
        )


class FmpUsAcsCleanTotalReturnMatrix(BaseMatrix):
    """自建全收益复权因子与复权价: split 事件事实 x 现金分红, 不继承 provider 复权。"""

    matrix_name = "fmp_us_acs_eod_clean_1d_total_return_adj_factor"
    source = "fmp"
    author = "panyue"
    form = "OTV"
    matrix_source = (
        "validated self-built split factor x self-built cash dividend factor "
        "on cleaned nominal close"
    )
    transform_desc = (
        "total-return post-adjustment multiplier: split cumprod x cumprod(1 + D/P); "
        "per-symbol first valid bar anchored to 1"
    )
    derivation = "source_normalized"
    owner_code = "data/matrix/fmp/us_acs_quote_clean.py"
    rebuild_hint = (
        "先重建 fmp_us_acs_eod_clean_1d_close (含 split_adj_factor) 与 "
        "fmp_us_acs_distribution_1d_cash_dividend; 累计因子必须全历史重建"
    )
    scope = "FMP US EOD 证券轴; 研究用后复权乘数"
    adjusted = (
        "全收益后复权乘数本体; 消费层用 `清洗名义价 x 本因子` 得复权价, "
        "total_return(t1->t2) = P(t2)A(t2) / (P(t1)A(t1)) - 1"
    )
    frequency = "1d"
    known_limitations = (
        "覆盖 splits-calendar 明确给出比例的 split / stock dividend / spin-off / "
        "rights / bonus issue / ADR change, 加 FMP adjDividend 现金分红。",
        "**不含并购换股对价与退市终止对价** —— 需 FMP mergers-acquisitions 事实源, "
        "尚未接入。ORGO 这类 SPAC 并购缝因此仍不可复权 (splits endpoint 对 ORGO 返回空)。",
        "SPEC 0.3.37: 分红项分子分母同为 as-traded —— 分子取 raw `dividend` (名义原始"
        "金额), 分母取清洗名义 close 自身。旧口径用 provider adjDividend / provider full "
        "close, 靠比值的尺度不变性成立, 但 provider split 出错会同时放大分子 (adjDividend "
        "最大 4.8e8), 实测 D/P 最大 132,456; 新口径 D/P 最大 50.23、q0.9999 由 32.4 降到 "
        "20.9, 中位数不变。provider 复权判断自此彻底退出本链。",
        "代价: 清洗名义 close 被 bar 层置空的事件日取不到分母, 约 2,000 条分红事件 "
        "(占 1.4%) 不进入因子, 相应标的的累计全收益会少计这部分现金。",
        "单次分红 >= 当日价格的记录按脏数据丢弃 (不参与累乘)。",
        "已登记事件中有 488 条 (占可验事件 10.9%) 与名义价走势矛盾, 本因子照用事件"
        "比例, 未做甄别; 全市场另有 17 条荒谬正拆比例 (如 HMTLF 57,055,299:1) 在"
        "美股轴外。",
        "后复权锚为每只证券首个有效 bar = 1, 历史已发布值不因未来事件整体改写。",
        "单日全收益 |r| > +1000% 的 bar 置空 (实测全轴 11 个 bar / 10 只证券): 真实股票"
        "单日收益有物理上限, 生物科技二元事件顶到 +500~800%; 超过 +1000% 的在实测中"
        "全部是登记比例与价格矛盾导致 (NAKD 登记 1:15 而价格跳 195 倍)。"
        "该规则保留 Intercept +281% / fuboTV +251% / Madrigal +268% 这类真实事件。",
    )
    outputs = (
        MatrixOutput(
            "fmp_us_acs_eod_clean_1d_total_return_adj_factor",
            fields_spec={"field": "total_return_adj_factor"},
            md_overrides={
                "matrix_source": "self-built split factor x cash dividend factor",
                "transform_desc": "全收益后复权乘数; 首个有效 bar = 1",
            },
        ),
    )
    dependencies = (
        MatrixDependency(
            ref="fmp_us_acs_eod_clean_1d_close", ref_type="matrix", fields=("close",)
        ),
        MatrixDependency(
            ref=_VALIDATED_SPLIT_FACTOR, ref_type="matrix", fields=("split_adj_factor",)
        ),
        MatrixDependency(
            ref=_CASH_DIVIDEND, ref_type="matrix", fields=("dividend",)
        ),
    )

    def build(self, ctx):
        return build_clean_total_return_views(
            ctx.load_matrix("fmp_us_acs_eod_clean_1d_close", keep_ann=True),
            ctx.load_matrix(_VALIDATED_SPLIT_FACTOR, keep_ann=True),
            ctx.load_matrix(_CASH_DIVIDEND, keep_ann=True),
        )


__all__ = [
    "FmpUsAcsCleanTotalReturnMatrix",
    "FmpUsAcsLiquidityStaticMatrix",
    "FmpUsAcsEodCleanMatrix",
    "FmpUsAcsMktCapCleanMatrix",
    "build_clean_market_cap_view",
    "build_clean_quote_views",
    "build_clean_total_return_views",
    "build_liquidity_static_views",
]
