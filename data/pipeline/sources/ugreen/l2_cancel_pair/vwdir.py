"""撤单 方向 × 时段 × 体量 × VWAP距离 交叉表 —— 标的级 (cn_eq_stock_l2_unknow_cancel_vwdir)。

用户 2026-09-18 指定的网格底表。与已有 `..._cancel_vwapband` 的三点不同:
  1. **加买卖方向** (direction = +1 买 / −1 卖), 用于总/买/卖/净买单/买卖失衡五种撤单口径
  2. 体量档沿用原表 (4 / 20 / 100 / 500 万), 消费端把 100–500 万与 ≥500 万合并成「大单 >100 万」
  3. **VWAP 距离取绝对值** 分四档 (原表是带符号七档)

偏离 `d = (委托价 − 撤单时刻的日内累计 VWAP) ÷ 该 VWAP`。
**防未来函数**: VWAP 取「撤单时刻所在分钟**已收盘**的最后一根 bar」的累计值 (来自 cn_eq_stock_vwap_1m);
撤单发生在 09:31 之前时当日尚无已收盘 bar, 归 `nv` 档, **不用后面的数据回填**。

一行 = 一个标的一个交易日, 列 = 方向 (2) × 时段 (4) × 体量 (5) × 距离档 (5) × 指标 (3) = 600 列:
  方向: b 买 / s 卖
  时段 (按**下单时刻**): auc 9:15–9:30 / open 9:30–10:00 / mid 10:00–14:30 / close 14:30–15:00
  体量 (委托价 × 原始委托量, 与 sessband 同档): tiny <4 万 / small 4–20 万 / mid 20–100 万 / big 100–500 万 / huge ≥500 万
         —— 消费端把 big + huge 合并成「大单 >100 万」, 故网格上是四档
  距离档 (|d|): d0 ≤0.1% / d1 0.1–0.3% / d2 0.3–1% / d3 >1% / nv 无 VWAP
  指标: c 笔数 / a 被撤订单委托金额 (元, 委托价 × **原始委托量**) / q 撤单金额 (元, 委托价 × **实际撤单量**)
        —— a 与 q 的差就是「撤单前已成交」那部分; 实测部分撤单占 2.4–3.5%, 大单档高达 22.3% (金额比 92.1%)

列名形如 `b_open_tiny_d0_c`。五档相加 = 该 方向×时段×体量 的全部撤单笔数。
"""
from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Iterable

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

from data.pipeline.sources.ugreen.l2_cancel_pair.intsec import COHORT_EDGES, PAIR_DATASET, _write_atomic
from data.pipeline.sources.ugreen.l2_cancel_pair.sessband import SESSIONS
from data.pipeline.sources.ugreen.l2_cancel_pair.vwap import DATASET as VWAP_DATASET

DATASET = "cn_eq_stock_l2_unknow_cancel_vwdir"
PAIR_COLS = ["symbol", "direction", "order_time_ms", "cancel_time_ms", "order_price", "order_quantity", "quantity"]
DIRS = ("b", "s")                                        # +1 买 / −1 卖
VOLS = ("tiny", "small", "mid", "big", "huge")           # 与 sessband 同档: <4万 / 4–20万 / 20–100万 / 100–500万 / ≥500万
                                                          # 消费端把 big + huge 合并成「大单 >100 万」(用户 2026-09-18 指定)
DISTS = ("d0", "d1", "d2", "d3", "nv")
DIST_EDGES = np.array([0.001, 0.003, 0.01])               # |d| 0.1% / 0.3% / 1%
ND_, NV_, NS_, NDIR = len(DISTS), len(VOLS), len(SESSIONS), len(DIRS)
NKEY = NDIR * NS_ * NV_ * ND_                             # 160

# ── 细分距离档 (2026-09-19 追加, 用户「继续细化 vwap 距离」) ────────────────────
# 与上面的 d0..d3 **并存**, 不改动原档的含义 —— 原档已被 848 个因子的 matrix 消费。
# 边界按 A 股实测分位数定 (小单 |偏离| 中位 0.87% / 75分位 1.73% / 90分位 3.22% / 95分位 4.81%):
# 原来的 >1% 一档装了 40–45% 的样本、跨度 1%~100%+, 信息被压扁在里面。
# 体量只留 消费端实际要用的两档: tiny (≤4万) 与 vx (>100万, 即 big+huge 合并)。
FINE = ("f0", "f1", "f2", "f3", "f4", "f5", "f6", "f7", "fnv")
FINE_EDGES = np.array([0.001, 0.003, 0.005, 0.01, 0.02, 0.04, 0.08])   # 0.1/0.3/0.5/1/2/4/8 %
FVOLS = ("tiny", "vx")
NF_, NFV_ = len(FINE), len(FVOLS)
NFKEY = NDIR * NS_ * NFV_ * NF_

# ── 高频撤单族 (2026-09-19 追加, 用户「撤单维度增加十秒以内高频撤单」) ──────────
# 与 FINE 同结构, 但只统计 **存活 ≤ 10 秒** 的撤单 (cancel_time − order_time ≤ 10000 ms)。
# 列名前缀 h, 例 `b_open_tiny_h3_c`。10 秒口径与 survival 表的前两档 (<1秒 + 1–10秒) 对齐。
# 不变量: 同 方向/时段/体量/距离/指标 下, h 族 ≤ f 族 (高频是全部撤单的子集)。
# ★ 与 survival 表对账会差约 0.27%, 这是**边界归属**不是 bug: survival 用 np.digitize 把
#   存活恰好 10.000 秒的归进下一档 (s10_30), 本族按「十秒以内含边界」收进来。实测 20250605
#   小单存活恰好 10.000 秒有 22,816 笔 = ≤10秒总量的 0.2724%, 与两表差值 0.2732% 吻合。
#   这批整 10 秒是算法节拍的真实聚集, 不应丢弃。
HF = tuple(f"h{i}" for i in range(len(FINE)))
HF_MAX_MS = 10_000

# ── 存活档 × 距离时点 七族 (2026-09-19 追加, 用户三条要求的前两条) ──────────────
# 用户在第四轮报告里挑中「全部撤单·全天·小单·偏离>2%·占全天撤单比」, 要求:
#   ① 把「全部撤单」换成 10秒–1分 / 1–5分 / 5–30分 三个存活档
#   ② 把距离的测量时点从撤单时刻换成下单时刻
# 两条合并成一趟扫表: ② 单独做不划算 —— 实测 ≤10 秒的撤单两个时点 99.6–100% 落在同一距离档,
#   只有长存活档才有区分度 (>10 分钟那档有 27% 会换档), 而长存活档正是 ① 要建的。
# 列名的距离 token 不能含下划线 (消费端按 5 段解析):
#   g{band}{dist} = 撤单时刻距离, band 1/2/3 对应三个存活档
#   k{band}{dist} = 下单时刻距离, band 0 表示不限存活 (全部撤单, 做时点对照)
SURV_BANDS = ((10_000, 60_000), (60_000, 300_000), (300_000, 1_800_000))   # 10秒–1分 / 1–5分 / 5–30分
GBANDS = tuple(f"g{b}{i}" for b in (1, 2, 3) for i in range(len(FINE)))
KBANDS = tuple(f"k{b}{i}" for b in (0, 1, 2, 3) for i in range(len(FINE)))
# ── 滚动 15 分钟 VWAP 族 (2026-10-13 追加, 用户「累计 VWAP 在实际交易中没有意义, 改用滚动 VWAP」) ──
# 参照价 = 过去 15 根交易分钟 bar 的成交额 ÷ 成交量 (午休不计; 开盘后不足 15 根时用开盘以来全部 bar),
#   取测量时刻**已收盘**的最后一根 bar; 窗口内无成交或 09:31 前无 bar → n 档, 不回填。
# 窗口与分档由 6 个样本日的抽样定 (factor/panyue/l2_cancel_rhythm/exploration/vwap/rolling_vwap_sample.py,
#   SPEC E19): 小单距离 25/50/75/90 分位约 0.2 / 0.5 / 1 / 2 %, 取整为五档。
# 与上面各族**并存**, 原列一个字节不动; 存量文件用 extend_rolling_range 原地扩列 (幂等, 可续跑)。
# 列名 token = w{时点}{存活}{档}, 不含下划线 (消费端按 5 段解析):
#   时点 o = 下单时刻 / c = 撤单时刻; 存活 a = 全部 / h = ≤10 秒 (含 10.000 秒, 与 h 族同口径); 档 0..4 / n
#   例 `b_open_tiny_woa0_c` = 买单 · 开盘下单 · 小单 · 下单时刻离滚动 VWAP ≤0.2% · 全部撤单 · 笔数
ROLL_WIN = 15
ROLL_EDGES = np.array([0.002, 0.005, 0.01, 0.02])                         # 0.2 / 0.5 / 1 / 2 %
ROLL_DISTS = ("0", "1", "2", "3", "4", "n")
NRD_ = len(ROLL_DISTS)
ROLL_TOKS = tuple(f"w{tp}{sv}{b}" for tp in ("o", "c") for sv in ("a", "h") for b in ROLL_DISTS)
ROLL_COLUMNS = [f"{d}_{s}_{v}_{t}_{m}" for d in DIRS for s, _, _ in SESSIONS for v in VOLS for t in ROLL_TOKS for m in ("c", "a")]
# ── 贴市 × 近 5 分钟涨跌族 (2026-10-14 追加, 研究 SPEC E25: 用户「将贴市比例和市价波动因素与小单因子结合」) ──
# 贴市距离 = |委托价 − 下单所在分钟的成交均价| ÷ 该均价; 分钟价 = 分钟 bar 累计成交额增量 ÷ 累计成交量增量 (无成交沿用上一根),
#   「下单所在分钟」= 下单时刻已收盘的最后一根之后那一根 (只用于给订单分类, 信号收盘后才用, 不构成前视) —— 与择时 E23 同口径。
# 近 5 分钟涨跌 = 已收盘最后一根的分钟价 ÷ 5 根之前的分钟价 − 1 (开盘不足 5 根用第一根, 第一根含集合竞价), 只用已收盘 bar。
# 只做小单 (tiny, 与正式因子同档, 含占位价委托), 买卖合计 (方向段写 t), 两档都右闭 (x ≤ 上界):
#   距离档 0 ≤0.1% / 1 0.1–0.5% / 2 >0.5% / n 无参照 (09:31 前下单、当日尚无成交, 或占位价委托: 深市市价 / 本方最优 / 委托价 ≤0)
#   涨跌档 0 ≤0.5% / 1 0.5–1% / 2 >1% / n 无参照
# 列名 `t_{时段}_tiny_mk{距离档}{涨跌档}_{c|a}` (128 列); 同一时段 16 格相加 = 该时段小单全部撤单 (= b/s 两方向 d0..nv 之和)。
# 存量文件用 extend_mk_range 原地扩列 (幂等, 可续跑); 需要撤单对的 exchange / order_type 两列识别占位价。
MK_GAP_EDGES = np.array([0.001, 0.005])
MK_MOVE_EDGES = np.array([0.005, 0.01])
MK_MOVE_N = 5
MK_BANDS = ("0", "1", "2", "n")
MK_TOKS = tuple(f"mk{g}{m}" for g in MK_BANDS for m in MK_BANDS)
MK_COLUMNS = [f"t_{s}_tiny_{t}_{m}" for s, _, _ in SESSIONS for t in MK_TOKS for m in ("c", "a")]
MK_PAIR_COLS = [*PAIR_COLS, "exchange", "order_type"]
# ── 大单 贴市 × 近 5 分钟涨跌族 (2026-10-14 追加, 研究 SPEC E26: 大单贴市异动选股 → 沪深300 增强) ──
# 与小单族同一套距离档 / 涨跌档; 体量 vx = 委托金额 ≥100 万 (big + huge); 存活 a 全部 / h ≤10 秒 (含 10.000 秒, 同 h 族); 只记笔数。
# 列名 `t_{时段}_vx_mk{距离档}{涨跌档}{存活}_c` (128 列); 同一时段 a 存活的 16 格相加 = 该时段 ≥100 万的全部撤单笔数。
MKVX_COLUMNS = [f"t_{s}_vx_mk{g}{m}{v}_c" for s, _, _ in SESSIONS for g in MK_BANDS for m in MK_BANDS for v in ("a", "h")]
COLUMNS = ["date", "symbol",
           *[f"{d}_{s}_{v}_{t}_{m}" for d in DIRS for s, _, _ in SESSIONS for v in VOLS for t in DISTS for m in ("c", "a", "q")],
           *[f"{d}_{s}_{v}_{t}_{m}" for d in DIRS for s, _, _ in SESSIONS for v in FVOLS for t in FINE for m in ("c", "a", "q")],
           *[f"{d}_{s}_{v}_{t}_{m}" for d in DIRS for s, _, _ in SESSIONS for v in FVOLS for t in HF for m in ("c", "a", "q")],
           *[f"{d}_{s}_{v}_{t}_{m}" for d in DIRS for s, _, _ in SESSIONS for v in FVOLS
             for t in (*GBANDS, *KBANDS) for m in ("c", "a")],
           *ROLL_COLUMNS, *MK_COLUMNS, *MKVX_COLUMNS]


def _vwap_lookup(sym_codes, inv, times, vwap_tbl):
    """撤单时刻所在分钟已收盘的最后一根 bar 的累计 VWAP; 无可用 bar 返回 NaN。"""
    vs = np.asarray(vwap_tbl.column("symbol").to_pylist())
    ve = vwap_tbl.column("end_ms").to_numpy().astype("int64")
    vv = vwap_tbl.column("vwap_run").to_numpy().astype("float64")
    grid = np.unique(ve)
    code_to_i = {c: i for i, c in enumerate(sym_codes)}
    vsi = np.fromiter((code_to_i.get(c, -1) for c in vs), dtype="int64", count=len(vs))
    keep = vsi >= 0
    gi = np.searchsorted(grid, ve[keep])
    dense = np.full((len(sym_codes), len(grid)), np.nan)
    dense[vsi[keep], gi] = vv[keep]
    mask = np.isnan(dense)
    idx = np.where(~mask, np.arange(dense.shape[1])[None, :], 0)
    np.maximum.accumulate(idx, axis=1, out=idx)
    dense = dense[np.arange(dense.shape[0])[:, None], idx]
    bi = np.searchsorted(grid, times, side="right") - 1
    out = np.full(len(times), np.nan)
    good = bi >= 0
    out[good] = dense[inv[good], bi[good]]
    return out


def _roll_vwap_lookup(sym_codes, inv, times, vwap_tbl, win: int = ROLL_WIN):
    """测量时刻已收盘的最后一根 bar 上的滚动 win 分钟 VWAP; 无可用 bar 或窗口内无成交返回 NaN。
    在全市场统一的分钟网格上算 (缺 bar 的标的累计量前向填充), 滞后 win 个网格位 = win 个交易分钟。"""
    vs = np.asarray(vwap_tbl.column("symbol").to_pylist())
    ve = vwap_tbl.column("end_ms").to_numpy().astype("int64")
    grid = np.unique(ve)
    code_to_i = {c: i for i, c in enumerate(sym_codes)}
    vsi = np.fromiter((code_to_i.get(c, -1) for c in vs), dtype="int64", count=len(vs))
    keep = vsi >= 0
    gi = np.searchsorted(grid, ve[keep])
    dense = {}
    for col in ("amt_cum", "vol_cum"):
        x = np.full((len(sym_codes), len(grid)), np.nan)
        x[vsi[keep], gi] = vwap_tbl.column(col).to_numpy().astype("float64")[keep]
        idx = np.where(~np.isnan(x), np.arange(x.shape[1])[None, :], 0)
        np.maximum.accumulate(idx, axis=1, out=idx)
        x = x[np.arange(x.shape[0])[:, None], idx]
        dense[col] = np.nan_to_num(x, nan=0.0)                              # 首根 bar 之前 = 0
    lag = lambda a: np.concatenate([np.zeros((a.shape[0], win)), a[:, :-win]], axis=1)   # noqa: E731
    with np.errstate(invalid="ignore", divide="ignore"):
        dv = dense["vol_cum"] - lag(dense["vol_cum"])
        roll = np.where(dv > 0, (dense["amt_cum"] - lag(dense["amt_cum"])) / dv, np.nan)
    bi = np.searchsorted(grid, times, side="right") - 1
    out = np.full(len(times), np.nan)
    good = bi >= 0
    out[good] = roll[inv[good], bi[good]]
    return out


def _rolling_family(uniq, inv, ot, ct, px, amt, di, sess, vol, ok, vwap_tbl) -> dict[str, np.ndarray]:
    """滚动 VWAP 族: 方向 × 时段 × 五档体量 × 时点(下单/撤单) × 存活(全部/≤10秒) × 距离 6 档 × {笔数, 委托金额}。"""
    ns, nk = len(uniq), NDIR * NS_ * NV_ * NRD_
    hf = (ct - ot) <= HF_MAX_MS
    out = {}
    for tp, t in (("o", ot), ("c", ct)):
        vw = _roll_vwap_lookup(uniq, inv, t, vwap_tbl)
        with np.errstate(invalid="ignore", divide="ignore"):
            d = np.abs((px - vw) / vw)
        dist = np.where(np.isfinite(d), np.digitize(np.where(np.isfinite(d), d, 0.0), ROLL_EDGES, right=True), NRD_ - 1)
        key = inv * nk + (((di * NS_ + np.maximum(sess, 0)) * NV_ + vol) * NRD_ + dist)
        for sv, m in (("a", ok), ("h", ok & hf)):
            c = np.bincount(key[m], minlength=ns * nk).reshape(ns, NDIR, NS_, NV_, NRD_)
            a = np.bincount(key[m], weights=amt[m], minlength=ns * nk).reshape(ns, NDIR, NS_, NV_, NRD_)
            for dj, dn in enumerate(DIRS):
                for si, (sname, _, _) in enumerate(SESSIONS):
                    for vi, v in enumerate(VOLS):
                        for bj, b in enumerate(ROLL_DISTS):
                            out[f"{dn}_{sname}_{v}_w{tp}{sv}{b}_c"] = c[:, dj, si, vi, bj]
                            out[f"{dn}_{sname}_{v}_w{tp}{sv}{b}_a"] = a[:, dj, si, vi, bj]
    return out


def _minute_price_table(sym_codes, vwap_tbl) -> tuple[np.ndarray, np.ndarray]:
    """标的 × 全市场统一分钟网格上的分钟成交均价 (累计量前向填充后取增量; 无成交的分钟沿用上一分钟价, 首笔成交之前为 NaN)。"""
    vs = np.asarray(vwap_tbl.column("symbol").to_pylist())
    ve = vwap_tbl.column("end_ms").to_numpy().astype("int64")
    grid = np.unique(ve)
    code_to_i = {c: i for i, c in enumerate(sym_codes)}
    vsi = np.fromiter((code_to_i.get(c, -1) for c in vs), dtype="int64", count=len(vs))
    keep = vsi >= 0
    gi = np.searchsorted(grid, ve[keep])
    dense = {}
    for col in ("amt_cum", "vol_cum"):
        x = np.full((len(sym_codes), len(grid)), np.nan)
        x[vsi[keep], gi] = vwap_tbl.column(col).to_numpy().astype("float64")[keep]
        idx = np.where(~np.isnan(x), np.arange(x.shape[1])[None, :], 0)
        np.maximum.accumulate(idx, axis=1, out=idx)
        dense[col] = np.nan_to_num(x[np.arange(x.shape[0])[:, None], idx], nan=0.0)
    lag = lambda a: np.concatenate([np.zeros((a.shape[0], 1)), a[:, :-1]], axis=1)      # noqa: E731
    with np.errstate(invalid="ignore", divide="ignore"):
        dv = dense["vol_cum"] - lag(dense["vol_cum"])
        pmin = np.where(dv > 0, (dense["amt_cum"] - lag(dense["amt_cum"])) / dv, np.nan)
    idx = np.where(~np.isnan(pmin), np.arange(pmin.shape[1])[None, :], 0)
    np.maximum.accumulate(idx, axis=1, out=idx)
    return grid, pmin[np.arange(pmin.shape[0])[:, None], idx]


def _placeholder(pair: pa.Table, px: np.ndarray) -> np.ndarray:
    """占位价委托: 深市市价 (1) / 本方最优 (U) 的委托价是交易所填的占位价, 以及任何委托价 ≤0 的委托。"""
    sz = pc.and_(pc.equal(pair.column("exchange"), "SZ"), pc.is_in(pair.column("order_type"), pa.array(["1", "U"])))
    return np.asarray(sz.to_numpy(zero_copy_only=False), dtype=bool) | (px <= 0)


def _mk_bands(inv, ot, px, ph, grid, pmin) -> tuple[np.ndarray, np.ndarray]:
    """逐笔: 贴市距离档 g 与近 5 分钟涨跌档 m (0/1/2, 无参照 = len(MK_BANDS)−1)。"""
    nb_ = len(MK_BANDS)
    nbar = pmin.shape[1]
    bb = np.searchsorted(grid, ot, side="right") - 1                    # 下单时刻已收盘的最后一根; 09:31 前为 −1
    bbc = np.clip(bb, 0, None)
    with np.errstate(invalid="ignore", divide="ignore"):
        p1 = pmin[inv, np.minimum(bbc + 1, nbar - 1)]                   # 下单所在分钟的成交均价
        gap = np.abs(px - p1) / p1
        mv = np.abs(pmin[inv, bbc] / pmin[inv, np.maximum(bbc - MK_MOVE_N, 0)] - 1)
    vg = (bb >= 0) & np.isfinite(gap) & ~ph
    vm = (bb >= 0) & np.isfinite(mv)
    g = np.where(vg, np.digitize(np.where(vg, gap, 0.0), MK_GAP_EDGES, right=True), nb_ - 1)
    m = np.where(vm, np.digitize(np.where(vm, mv, 0.0), MK_MOVE_EDGES, right=True), nb_ - 1)
    return g, m


def _mkvx_family(uniq, inv, ot, ct, px, vol, sess, ok, ph, grid, pmin) -> dict[str, np.ndarray]:
    """大单 (≥100 万) 贴市 × 近 5 分钟涨跌族: 时段 × 距离 4 档 × 涨跌 4 档 × 存活 {全部, ≤10 秒} 的撤单笔数, 买卖合计。"""
    ns, nb_ = len(uniq), len(MK_BANDS)
    sel = ok & (vol >= 3)                                                # 体量档 3 / 4 = big + huge = 委托金额 ≥100 万 (与原表同一分档)
    g, m = _mk_bands(inv[sel], ot[sel], px[sel], ph[sel], grid, pmin)
    nk = NS_ * nb_ * nb_
    key = inv[sel] * nk + (np.maximum(sess[sel], 0) * nb_ + g) * nb_ + m
    hf = (ct[sel] - ot[sel]) <= HF_MAX_MS
    out = {}
    for v, msk in (("a", np.ones(len(key), bool)), ("h", hf)):
        c = np.bincount(key[msk], minlength=ns * nk).reshape(ns, NS_, nb_, nb_)
        for si, (sname, _, _) in enumerate(SESSIONS):
            for gj, gn in enumerate(MK_BANDS):
                for mj, mn in enumerate(MK_BANDS):
                    out[f"t_{sname}_vx_mk{gn}{mn}{v}_c"] = c[:, si, gj, mj]
    return out


def _mk_family(uniq, inv, ot, px, amt, sess, vol, ok, ph, vwap_tbl, grid=None, pmin=None) -> dict[str, np.ndarray]:
    """贴市 × 近 5 分钟涨跌族: 时段 × 距离 4 档 × 涨跌 4 档 × {笔数, 委托金额}, 只取小单、买卖合计。"""
    ns, nb_ = len(uniq), len(MK_BANDS)
    if grid is None:
        grid, pmin = _minute_price_table(uniq, vwap_tbl)
    g, m = _mk_bands(inv, ot, px, ph, grid, pmin)
    sel = ok & (vol == 0)
    nk = NS_ * nb_ * nb_
    key = inv * nk + (np.maximum(sess, 0) * nb_ + g) * nb_ + m
    c = np.bincount(key[sel], minlength=ns * nk).reshape(ns, NS_, nb_, nb_)
    a = np.bincount(key[sel], weights=amt[sel], minlength=ns * nk).reshape(ns, NS_, nb_, nb_)
    out = {}
    for si, (sname, _, _) in enumerate(SESSIONS):
        for gj, gn in enumerate(MK_BANDS):
            for mj, mn in enumerate(MK_BANDS):
                out[f"t_{sname}_tiny_mk{gn}{mn}_c"] = c[:, si, gj, mj]
                out[f"t_{sname}_tiny_mk{gn}{mn}_a"] = a[:, si, gj, mj]
    return out


def _pair_arrays(pair: pa.Table) -> dict:
    """撤单对 → 各族共用的逐笔数组 (时段按下单时刻, 体量按委托价 × 原始委托量)。"""
    ot = pair.column("order_time_ms").to_numpy().astype("int64")
    ct = pair.column("cancel_time_ms").to_numpy().astype("int64")
    px = pair.column("order_price").to_numpy().astype("float64") / 1e4
    amt = px * pair.column("order_quantity").to_numpy().astype("float64")
    dirn = pair.column("direction").to_numpy().astype("int64")
    sd = pc.dictionary_encode(pair.column("symbol").combine_chunks())
    sess = np.full(len(ot), -1, dtype="int64")
    for si, (_, lo, hi) in enumerate(SESSIONS):
        sess[(ot >= lo) & (ot < hi)] = si
    return dict(ot=ot, ct=ct, px=px, amt=amt, di=(dirn < 0).astype("int64"), sess=sess,
                vol=np.digitize(amt, np.asarray(COHORT_EDGES), right=False),
                ok=(ct >= ot) & (sess >= 0) & (np.abs(dirn) == 1),
                inv=np.asarray(sd.indices).astype("int64"), uniq=sd.dictionary.to_pylist())


def aggregate_day(date: str, pair: pa.Table, vwap_tbl: pa.Table) -> pa.Table:
    ot = pair.column("order_time_ms").to_numpy().astype("int64")
    ct = pair.column("cancel_time_ms").to_numpy().astype("int64")
    px = pair.column("order_price").to_numpy().astype("float64") / 1e4
    amt = px * pair.column("order_quantity").to_numpy().astype("float64")      # 委托金额 (分档依据)
    camt = px * pair.column("quantity").to_numpy().astype("float64")           # 撤单金额 (实际撤掉的部分)
    dirn = pair.column("direction").to_numpy().astype("int64")
    vol = np.digitize(amt, np.asarray(COHORT_EDGES), right=False)  # 0..4
    sd = pc.dictionary_encode(pair.column("symbol").combine_chunks())
    inv = np.asarray(sd.indices).astype("int64")
    uniq = sd.dictionary.to_pylist()
    ns = len(uniq)

    sess = np.full(len(ot), -1, dtype="int64")
    for si, (_, lo, hi) in enumerate(SESSIONS):
        sess[(ot >= lo) & (ot < hi)] = si
    ok = (ct >= ot) & (sess >= 0) & (np.abs(dirn) == 1)

    vw = _vwap_lookup(uniq, inv, ct, vwap_tbl)
    with np.errstate(invalid="ignore", divide="ignore"):
        d = np.abs((px - vw) / vw)
    dist = np.where(np.isfinite(d), np.digitize(np.where(np.isfinite(d), d, 0.0), DIST_EDGES, right=True), ND_ - 1)
    di = (dirn < 0).astype("int64")                                 # 0=买, 1=卖

    key = (((di * NS_ + sess) * NV_ + vol) * ND_ + dist)
    full = inv * NKEY + np.where(ok, key, 0)
    cnt = np.bincount(full[ok], minlength=ns * NKEY).reshape(ns, NDIR, NS_, NV_, ND_)
    asum = np.bincount(full[ok], weights=amt[ok], minlength=ns * NKEY).reshape(ns, NDIR, NS_, NV_, ND_)
    qsum = np.bincount(full[ok], weights=camt[ok], minlength=ns * NKEY).reshape(ns, NDIR, NS_, NV_, ND_)

    # 细分距离档: 体量收敛为 tiny / vx(big+huge), 距离用 FINE_EDGES 重切
    fvol = np.full(len(vol), -1, dtype="int64")
    fvol[vol == 0] = 0                       # tiny
    fvol[vol >= 3] = 1                       # vx = big + huge
    fdist = np.where(np.isfinite(d),
                     np.digitize(np.where(np.isfinite(d), d, 0.0), FINE_EDGES, right=True),
                     NF_ - 1)
    fok = ok & (fvol >= 0)
    fkey = (((di * NS_ + sess) * NFV_ + np.maximum(fvol, 0)) * NF_ + fdist)
    ffull = inv * NFKEY + np.where(fok, fkey, 0)
    fcnt = np.bincount(ffull[fok], minlength=ns * NFKEY).reshape(ns, NDIR, NS_, NFV_, NF_)
    fasum = np.bincount(ffull[fok], weights=amt[fok], minlength=ns * NFKEY).reshape(ns, NDIR, NS_, NFV_, NF_)
    fqsum = np.bincount(ffull[fok], weights=camt[fok], minlength=ns * NFKEY).reshape(ns, NDIR, NS_, NFV_, NF_)

    # 高频族: 在细分档的键上再加一道「存活 ≤ 10 秒」的筛选
    hok = fok & ((ct - ot) <= HF_MAX_MS)
    hcnt = np.bincount(ffull[hok], minlength=ns * NFKEY).reshape(ns, NDIR, NS_, NFV_, NF_)
    hasum = np.bincount(ffull[hok], weights=amt[hok], minlength=ns * NFKEY).reshape(ns, NDIR, NS_, NFV_, NF_)
    hqsum = np.bincount(ffull[hok], weights=camt[hok], minlength=ns * NFKEY).reshape(ns, NDIR, NS_, NFV_, NF_)

    # 七族: 撤单时刻三档 (g1/g2/g3) + 下单时刻四族 (k0 不限存活, k1/k2/k3 三档)
    life = ct - ot
    vw_o = _vwap_lookup(uniq, inv, ot, vwap_tbl)
    with np.errstate(invalid="ignore", divide="ignore"):
        d_o = np.abs((px - vw_o) / vw_o)
    odist = np.where(np.isfinite(d_o),
                     np.digitize(np.where(np.isfinite(d_o), d_o, 0.0), FINE_EDGES, right=True),
                     NF_ - 1)
    extra = {}
    def _fam(tok_base, dist_idx, mask):
        key = (((di * NS_ + sess) * NFV_ + np.maximum(fvol, 0)) * NF_ + dist_idx)
        full_ = inv * NFKEY + np.where(mask, key, 0)
        cnt_ = np.bincount(full_[mask], minlength=ns * NFKEY).reshape(ns, NDIR, NS_, NFV_, NF_)
        amt_ = np.bincount(full_[mask], weights=amt[mask], minlength=ns * NFKEY).reshape(ns, NDIR, NS_, NFV_, NF_)
        extra[tok_base] = (cnt_, amt_)
    for bi, (lo, hi) in enumerate(SURV_BANDS, start=1):
        band = fok & (life > lo) & (life <= hi)
        _fam(f"g{bi}", fdist, band)          # 撤单时刻距离
        _fam(f"k{bi}", odist, band)          # 下单时刻距离
    _fam("k0", odist, fok)                   # 不限存活, 下单时刻 (时点对照)

    cols: dict[str, pa.Array] = {"date": pa.array([date] * ns), "symbol": pa.array(uniq)}
    for dj, dn in enumerate(DIRS):
        for si, (s, _, _) in enumerate(SESSIONS):
            for vi, v in enumerate(VOLS):
                for ti, t in enumerate(DISTS):
                    cols[f"{dn}_{s}_{v}_{t}_c"] = pa.array(cnt[:, dj, si, vi, ti])
                    cols[f"{dn}_{s}_{v}_{t}_a"] = pa.array(asum[:, dj, si, vi, ti])
                    cols[f"{dn}_{s}_{v}_{t}_q"] = pa.array(qsum[:, dj, si, vi, ti])
    for dj, dn in enumerate(DIRS):
        for si, (sname, _, _) in enumerate(SESSIONS):
            for vi, v in enumerate(FVOLS):
                for ti, t in enumerate(FINE):
                    cols[f"{dn}_{sname}_{v}_{t}_c"] = pa.array(fcnt[:, dj, si, vi, ti])
                    cols[f"{dn}_{sname}_{v}_{t}_a"] = pa.array(fasum[:, dj, si, vi, ti])
                    cols[f"{dn}_{sname}_{v}_{t}_q"] = pa.array(fqsum[:, dj, si, vi, ti])
    for dj, dn in enumerate(DIRS):
        for si, (sname, _, _) in enumerate(SESSIONS):
            for vi, v in enumerate(FVOLS):
                for ti, t in enumerate(HF):
                    cols[f"{dn}_{sname}_{v}_{t}_c"] = pa.array(hcnt[:, dj, si, vi, ti])
                    cols[f"{dn}_{sname}_{v}_{t}_a"] = pa.array(hasum[:, dj, si, vi, ti])
                    cols[f"{dn}_{sname}_{v}_{t}_q"] = pa.array(hqsum[:, dj, si, vi, ti])
    for k, v in _rolling_family(uniq, inv, ot, ct, px, amt, di, sess, vol, ok, vwap_tbl).items():
        cols[k] = pa.array(v)
    ph = _placeholder(pair, px)
    grid_m, pmin_m = _minute_price_table(uniq, vwap_tbl)
    for k, v in _mk_family(uniq, inv, ot, px, amt, sess, vol, ok, ph, vwap_tbl, grid_m, pmin_m).items():
        cols[k] = pa.array(v)
    for k, v in _mkvx_family(uniq, inv, ot, ct, px, vol, sess, ok, ph, grid_m, pmin_m).items():
        cols[k] = pa.array(v)
    for base, (cnt_, amt_) in extra.items():
        for dj, dn in enumerate(DIRS):
            for si, (sname, _, _) in enumerate(SESSIONS):
                for vi, v in enumerate(FVOLS):
                    for ti in range(NF_):
                        cols[f"{dn}_{sname}_{v}_{base}{ti}_c"] = pa.array(cnt_[:, dj, si, vi, ti])
                        cols[f"{dn}_{sname}_{v}_{base}{ti}_a"] = pa.array(amt_[:, dj, si, vi, ti])
    return pa.table(cols).select(COLUMNS).sort_by("symbol")


def build_range(days: Iterable[str], *, raw_root: Path, out_root: Path | None = None,
                progress_every: int = 20, skip_existing: bool = True, log=print) -> list[dict]:
    pair_dir = raw_root / PAIR_DATASET
    vwap_dir = (out_root or raw_root) / VWAP_DATASET
    out_dir = (out_root or raw_root) / DATASET
    out_dir.mkdir(parents=True, exist_ok=True)
    days = [d for d in days if (pair_dir / f"{d}.parquet").exists() and (vwap_dir / f"{d}.parquet").exists()]
    if skip_existing:
        days = [d for d in days if not (out_dir / f"{d}.parquet").exists()]
    if not days:
        return []
    io = ThreadPoolExecutor(max_workers=1)
    pending = io.submit(pq.read_table, pair_dir / f"{days[0]}.parquet", columns=MK_PAIR_COLS)
    rows, t0 = [], time.time()
    for k, d in enumerate(days, 1):
        t = pending.result()
        if k < len(days):
            pending = io.submit(pq.read_table, pair_dir / f"{days[k]}.parquet", columns=MK_PAIR_COLS)
        vt = pq.read_table(vwap_dir / f"{d}.parquet", columns=["symbol", "end_ms", "vwap_run", "amt_cum", "vol_cum"])
        tbl = aggregate_day(d, t, vt)
        _write_atomic(tbl, out_dir / f"{d}.parquet")
        nb = int(pc.sum(tbl.column("b_open_tiny_d0_c")).as_py() or 0)
        nsl = int(pc.sum(tbl.column("s_open_tiny_d0_c")).as_py() or 0)
        rows.append({"date": d, "symbols": tbl.num_rows, "b": nb, "s": nsl})
        if k % progress_every == 0 or k == len(days):
            el = time.time() - t0
            log(f"[vwdir] {k}/{len(days)} {d} 标的 {tbl.num_rows} 开盘小单VWAP附近 买 {nb} 卖 {nsl} "
                f"用时 {el:.0f}s ({el/k:.2f}s/天)")
    io.shutdown(wait=False)
    return rows


def extend_rolling_range(days: Iterable[str], *, raw_root: Path, out_root: Path | None = None,
                         progress_every: int = 20, log=print) -> list[dict]:
    """存量 vwdir 文件原地扩列: 逐日读现有表 + 只算滚动 VWAP 族 + 横向拼 + .tmp 原子替换。
    已含新列的日子跳过 (幂等可续跑); 中途停机只是部分日子有新列, 原列不受影响。"""
    pair_dir = raw_root / PAIR_DATASET
    vwap_dir = (out_root or raw_root) / VWAP_DATASET
    out_dir = (out_root or raw_root) / DATASET
    first = ROLL_COLUMNS[0]
    todo = [d for d in days if (out_dir / f"{d}.parquet").exists() and (pair_dir / f"{d}.parquet").exists()
            and (vwap_dir / f"{d}.parquet").exists() and first not in pq.read_schema(out_dir / f"{d}.parquet").names]
    rows, t0 = [], time.time()
    for k, d in enumerate(todo, 1):
        P = _pair_arrays(pq.read_table(pair_dir / f"{d}.parquet", columns=PAIR_COLS))
        vt = pq.read_table(vwap_dir / f"{d}.parquet", columns=["symbol", "end_ms", "amt_cum", "vol_cum"])
        fam = _rolling_family(P["uniq"], P["inv"], P["ot"], P["ct"], P["px"], P["amt"], P["di"], P["sess"], P["vol"], P["ok"], vt)
        old = pq.read_table(out_dir / f"{d}.parquet")
        pos = {c: i for i, c in enumerate(P["uniq"])}
        idx = np.fromiter((pos.get(c, -1) for c in old.column("symbol").to_pylist()), dtype="int64", count=old.num_rows)
        if (idx < 0).any():
            raise RuntimeError(f"{d}: vwdir 有 {int((idx < 0).sum())} 个标的不在当日撤单对里, 停止 (不写半成品)")
        for c in ROLL_COLUMNS:
            old = old.append_column(c, pa.array(fam[c][idx]))
        _write_atomic(old.select(COLUMNS), out_dir / f"{d}.parquet")
        n0 = int(sum(fam[f"{x}_open_tiny_woa0_c"].sum() for x in DIRS))
        rows.append({"date": d, "symbols": old.num_rows, "open_tiny_near": n0})
        if k % progress_every == 0 or k == len(todo):
            el = time.time() - t0
            log(f"[vwdir-roll] {k}/{len(todo)} {d} 标的 {old.num_rows} 开盘小单离滚动VWAP≤0.2% {n0} 用时 {el:.0f}s ({el/k:.2f}s/天)")
    return rows


def extend_mk_range(days: Iterable[str], *, raw_root: Path, out_root: Path | None = None,
                    progress_every: int = 20, log=print) -> list[dict]:
    """存量 vwdir 文件原地扩列: 逐日读现有表 + 只算贴市 × 近 5 分钟涨跌族 + 横向拼 + .tmp 原子替换。
    已含新列的日子跳过 (幂等可续跑); 中途停机只是部分日子有新列, 原列不受影响。"""
    pair_dir = raw_root / PAIR_DATASET
    vwap_dir = (out_root or raw_root) / VWAP_DATASET
    out_dir = (out_root or raw_root) / DATASET
    first = MK_COLUMNS[0]
    todo = [d for d in days if (out_dir / f"{d}.parquet").exists() and (pair_dir / f"{d}.parquet").exists()
            and (vwap_dir / f"{d}.parquet").exists() and first not in pq.read_schema(out_dir / f"{d}.parquet").names]
    rows, t0 = [], time.time()
    for k, d in enumerate(todo, 1):
        if first in pq.read_schema(out_dir / f"{d}.parquet").names:          # 并发的另一个进程已扩过这一天
            continue
        pair = pq.read_table(pair_dir / f"{d}.parquet", columns=MK_PAIR_COLS)
        P = _pair_arrays(pair)
        vt = pq.read_table(vwap_dir / f"{d}.parquet", columns=["symbol", "end_ms", "amt_cum", "vol_cum"])
        fam = _mk_family(P["uniq"], P["inv"], P["ot"], P["px"], P["amt"], P["sess"], P["vol"], P["ok"], _placeholder(pair, P["px"]), vt)
        old = pq.read_table(out_dir / f"{d}.parquet")
        pos = {c: i for i, c in enumerate(P["uniq"])}
        idx = np.fromiter((pos.get(c, -1) for c in old.column("symbol").to_pylist()), dtype="int64", count=old.num_rows)
        if (idx < 0).any():
            raise RuntimeError(f"{d}: vwdir 有 {int((idx < 0).sum())} 个标的不在当日撤单对里, 停止 (不写半成品)")
        for c in MK_COLUMNS:
            old = old.append_column(c, pa.array(fam[c][idx]))
        # 不变量: 每个时段 16 格之和 = 该时段小单全部撤单 (原表 b/s 两方向 d0..nv 之和)
        for sname, _, _ in SESSIONS:
            got = sum(np.asarray(old.column(f"t_{sname}_tiny_{t}_c")) for t in MK_TOKS)
            want = sum(np.asarray(old.column(f"{dn}_{sname}_tiny_{t}_c")) for dn in DIRS for t in DISTS)
            if not np.array_equal(got, want):
                raise RuntimeError(f"{d}: {sname} 时段贴市×涨跌 16 格之和 ≠ 原表小单撤单笔数, 停止 (不写半成品)")
        _write_atomic(old.select(COLUMNS), out_dir / f"{d}.parquet")
        n0 = int(sum(fam[f"t_{s_}_tiny_mk0{m}_c"].sum() for s_, _, _ in SESSIONS for m in MK_BANDS))
        nall = int(sum(fam[f"t_{s_}_tiny_{t}_c"].sum() for s_, _, _ in SESSIONS for t in MK_TOKS))
        rows.append({"date": d, "symbols": old.num_rows, "tiny": nall, "near": n0})
        if k % progress_every == 0 or k == len(todo):
            el = time.time() - t0
            log(f"[vwdir-mk] {k}/{len(todo)} {d} 标的 {old.num_rows} 小单 {nall} 其中贴市≤0.1% {n0 / max(nall, 1):.1%} 用时 {el:.0f}s ({el/k:.2f}s/天)")
    return rows


def extend_mkvx_range(days: Iterable[str], *, raw_root: Path, out_root: Path | None = None,
                      progress_every: int = 20, log=print) -> list[dict]:
    """存量 vwdir 文件原地扩列: 大单 (≥100 万) 贴市 × 近 5 分钟涨跌族 (SPEC E26)。逐日读现有表 + 只算本族 + 横向拼 + .tmp 原子替换;
    已含新列的日子跳过 (幂等可续跑, 处理前再查一次, 可多进程并发); 中途停机只是部分日子有新列, 原列不受影响。"""
    pair_dir = raw_root / PAIR_DATASET
    vwap_dir = (out_root or raw_root) / VWAP_DATASET
    out_dir = (out_root or raw_root) / DATASET
    first = MKVX_COLUMNS[0]
    todo = [d for d in days if (out_dir / f"{d}.parquet").exists() and (pair_dir / f"{d}.parquet").exists()
            and (vwap_dir / f"{d}.parquet").exists() and first not in pq.read_schema(out_dir / f"{d}.parquet").names]
    rows, t0 = [], time.time()
    for k, d in enumerate(todo, 1):
        if first in pq.read_schema(out_dir / f"{d}.parquet").names:          # 并发的另一个进程已扩过这一天
            continue
        pair = pq.read_table(pair_dir / f"{d}.parquet", columns=MK_PAIR_COLS)
        P = _pair_arrays(pair)
        vt = pq.read_table(vwap_dir / f"{d}.parquet", columns=["symbol", "end_ms", "amt_cum", "vol_cum"])
        grid, pmin = _minute_price_table(P["uniq"], vt)
        fam = _mkvx_family(P["uniq"], P["inv"], P["ot"], P["ct"], P["px"], P["vol"], P["sess"], P["ok"], _placeholder(pair, P["px"]), grid, pmin)
        old = pq.read_table(out_dir / f"{d}.parquet")
        pos = {c: i for i, c in enumerate(P["uniq"])}
        idx = np.fromiter((pos.get(c, -1) for c in old.column("symbol").to_pylist()), dtype="int64", count=old.num_rows)
        if (idx < 0).any():
            raise RuntimeError(f"{d}: vwdir 有 {int((idx < 0).sum())} 个标的不在当日撤单对里, 停止 (不写半成品)")
        for c in MKVX_COLUMNS:
            old = old.append_column(c, pa.array(fam[c][idx]))
        # 不变量: 每个时段 a 存活 16 格之和 = 原表 ≥100 万 (big + huge) 两方向 d0..nv 之和; h ≤ a
        for sname, _, _ in SESSIONS:
            got = sum(np.asarray(old.column(f"t_{sname}_vx_mk{g}{m}a_c")) for g in MK_BANDS for m in MK_BANDS)
            want = sum(np.asarray(old.column(f"{dn}_{sname}_{v}_{t}_c")) for dn in DIRS for v in ("big", "huge") for t in DISTS)
            hsum = sum(np.asarray(old.column(f"t_{sname}_vx_mk{g}{m}h_c")) for g in MK_BANDS for m in MK_BANDS)
            if not np.array_equal(got, want) or (hsum > got).any():
                raise RuntimeError(f"{d}: {sname} 时段大单贴市×涨跌之和 ≠ 原表 ≥100 万撤单笔数 (或 ≤10 秒 > 全部), 停止 (不写半成品)")
        _write_atomic(old.select(COLUMNS), out_dir / f"{d}.parquet")
        nev = int(sum(fam[f"t_open_vx_mk0{m}h_c"].sum() for m in ("1", "2")))
        rows.append({"date": d, "symbols": old.num_rows, "open_near_move_h": nev})
        if k % progress_every == 0 or k == len(todo):
            el = time.time() - t0
            log(f"[vwdir-mkvx] {k}/{len(todo)} {d} 标的 {old.num_rows} 开盘大单贴市异动 (≤10 秒) {nev} 笔 用时 {el:.0f}s ({el/k:.2f}s/天)")
    return rows
