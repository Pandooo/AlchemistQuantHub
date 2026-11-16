"""撤单价相对日内 VWAP 的偏离分档 —— 标的级 (cn_eq_stock_l2_unknow_cancel_vwapband)。

用户 2026-09-17 提出: 先建日内 VWAP 线, 再挑出「VWAP 附近」的撤单, 做成因子并回测。

偏离定义: d = (委托价 − 撤单时刻的日内累计 VWAP) ÷ 该 VWAP。
**取值时点防未来函数**: VWAP 取「撤单时刻所在分钟**已收盘**的最后一根 bar」的累计值 —— 即
end_ms ≤ cancel_time_ms 的最大那根。撤单发生在 09:31 之前 (集合竞价与开盘首分钟) 时当日尚无
任何已收盘 bar, 这些撤单单列 `novwap` 一档, **不用后面的数据回填**。

一行 = 一个标的一个交易日, 列 = 时段 (4) × 体量 (5) × 偏离档 (8) × 指标 (2):
  时段按**下单时刻** (与 sessband 同): auc 9:15–9:30 / open 9:30–10:00 / mid 10:00–14:30 / close 14:30–15:00
  体量按委托价 × 原始委托量: tiny <4万 / small 4–20万 / mid 20–100万 / big 100–500万 / huge ≥500万
  偏离档 (d 的区间, 左闭右开; 负 = 委托价低于 VWAP):
    far_lo   d < −1%
    mid_lo   −1% ≤ d < −0.3%
    near_lo  −0.3% ≤ d < −0.1%
    at       −0.1% ≤ d ≤ +0.1%      ← 「VWAP 附近」
    near_hi  +0.1% < d ≤ +0.3%
    mid_hi   +0.3% < d ≤ +1%
    far_hi   d > +1%
    novwap   撤单时刻在 09:31 之前, 当日无已收盘 bar
  指标: cnt 笔数 / amt 被撤订单委托金额 (元)

八档笔数相加 = 该时段该体量的全部撤单笔数 (可与 sessband 对账)。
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

from data.pipeline.sources.ugreen.l2_cancel_pair.intsec import (
    COHORT_EDGES, PAIR_DATASET, _write_atomic,
)
from data.pipeline.sources.ugreen.l2_cancel_pair.sessband import BANDS, SESSIONS
from data.pipeline.sources.ugreen.l2_cancel_pair.vwap import DATASET as VWAP_DATASET

DATASET = "cn_eq_stock_l2_unknow_cancel_vwapband"
PAIR_COLS = ["symbol", "order_time_ms", "cancel_time_ms", "order_price", "order_quantity"]
DBANDS = ("far_lo", "mid_lo", "near_lo", "at", "near_hi", "mid_hi", "far_hi", "novwap")
DEDGES = np.array([-0.01, -0.003, -0.001, 0.001, 0.003, 0.01], dtype="float64")   # 6 分界 → 7 档 + novwap
NB, NS, ND = len(BANDS), len(SESSIONS), len(DBANDS)
NKEY = NS * NB * ND
COLUMNS = ["date", "symbol",
           *[f"{s}_{b}_{d}_{m}" for s, _, _ in SESSIONS for b in BANDS for d in DBANDS for m in ("cnt", "amt")]]


def _vwap_lookup(sym_codes: list[str], inv: np.ndarray, times: np.ndarray, vwap_tbl: pa.Table) -> np.ndarray:
    """对每笔撤单取「撤单时刻所在分钟已收盘的最后一根 bar」的累计 VWAP; 无可用 bar 返回 NaN。

    做法: 把 VWAP 表摊成 (标的 × 分钟格) 的稠密数组, 撤单时刻用 searchsorted 定位到分钟格, 直接取值。
    分钟格取当日 VWAP 表里出现过的全部 end_ms 并集 (正常 240 根), 与逐标的循环相比是 O(n) 而非 O(n × 标的数)。
    """
    vs = np.asarray(vwap_tbl.column("symbol").to_pylist())
    ve = vwap_tbl.column("end_ms").to_numpy().astype("int64")
    vv = vwap_tbl.column("vwap_run").to_numpy().astype("float64")
    grid = np.unique(ve)                                     # 分钟格 (升序)
    code_to_i = {c: i for i, c in enumerate(sym_codes)}
    vsi = np.fromiter((code_to_i.get(c, -1) for c in vs), dtype="int64", count=len(vs))
    keep = vsi >= 0
    gi = np.searchsorted(grid, ve[keep])
    dense = np.full((len(sym_codes), len(grid)), np.nan)
    dense[vsi[keep], gi] = vv[keep]
    # 某些格子缺 bar (停牌分钟) → 用前值填, 保持「已收盘的最后一根」语义
    mask = np.isnan(dense)
    idx = np.where(~mask, np.arange(dense.shape[1])[None, :], 0)
    np.maximum.accumulate(idx, axis=1, out=idx)
    dense = dense[np.arange(dense.shape[0])[:, None], idx]
    dense[mask & (idx == 0) & np.isnan(dense)] = np.nan

    bi = np.searchsorted(grid, times, side="right") - 1      # 撤单时刻所在的已收盘格
    out = np.full(len(times), np.nan)
    good = bi >= 0
    out[good] = dense[inv[good], bi[good]]
    return out


def aggregate_day(date: str, pair: pa.Table, vwap_tbl: pa.Table) -> pa.Table:
    ot = pair.column("order_time_ms").to_numpy().astype("int64")
    ct = pair.column("cancel_time_ms").to_numpy().astype("int64")
    px = pair.column("order_price").to_numpy().astype("float64") / 1e4
    amt = px * pair.column("order_quantity").to_numpy().astype("float64")
    band = np.digitize(amt, np.asarray(COHORT_EDGES), right=False)
    sd = pc.dictionary_encode(pair.column("symbol").combine_chunks())
    inv = np.asarray(sd.indices).astype("int64")
    uniq = sd.dictionary.to_pylist()
    ns = len(uniq)

    sess = np.full(len(ot), -1, dtype="int64")
    for si, (_, lo, hi) in enumerate(SESSIONS):
        sess[(ot >= lo) & (ot < hi)] = si
    ok = (ct >= ot) & (sess >= 0)

    vw = _vwap_lookup(uniq, inv, ct, vwap_tbl)
    with np.errstate(invalid="ignore", divide="ignore"):
        d = (px - vw) / vw
    dband = np.where(np.isfinite(d), np.digitize(np.where(np.isfinite(d), d, 0.0), DEDGES, right=True), ND - 1)

    key = ((sess * NB + band) * ND + dband)
    full = inv * NKEY + np.where(ok, key, 0)
    cnt = np.bincount(full[ok], minlength=ns * NKEY).reshape(ns, NS, NB, ND)
    asum = np.bincount(full[ok], weights=amt[ok], minlength=ns * NKEY).reshape(ns, NS, NB, ND)

    cols: dict[str, pa.Array] = {"date": pa.array([date] * ns), "symbol": pa.array(uniq)}
    for si, (s, _, _) in enumerate(SESSIONS):
        for bi, b in enumerate(BANDS):
            for di, dn in enumerate(DBANDS):
                cols[f"{s}_{b}_{dn}_cnt"] = pa.array(cnt[:, si, bi, di])
                cols[f"{s}_{b}_{dn}_amt"] = pa.array(asum[:, si, bi, di])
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
    pending = io.submit(pq.read_table, pair_dir / f"{days[0]}.parquet", columns=PAIR_COLS)
    rows, t0 = [], time.time()
    for k, d in enumerate(days, 1):
        t = pending.result()
        if k < len(days):
            pending = io.submit(pq.read_table, pair_dir / f"{days[k]}.parquet", columns=PAIR_COLS)
        vt = pq.read_table(vwap_dir / f"{d}.parquet", columns=["symbol", "end_ms", "vwap_run"])
        tbl = aggregate_day(d, t, vt)
        _write_atomic(tbl, out_dir / f"{d}.parquet")
        at = int(pc.sum(tbl.column("open_tiny_at_cnt")).as_py() or 0)
        nv = int(pc.sum(tbl.column("open_tiny_novwap_cnt")).as_py() or 0)
        rows.append({"date": d, "symbols": tbl.num_rows, "open_tiny_at": at, "open_tiny_novwap": nv})
        if k % progress_every == 0 or k == len(days):
            el = time.time() - t0
            log(f"[vwapband] {k}/{len(days)} {d} 标的 {tbl.num_rows} 开盘小单 VWAP附近 {at} 无VWAP {nv} "
                f"用时 {el:.0f}s ({el/k:.2f}s/天)")
    io.shutdown(wait=False)
    return rows
