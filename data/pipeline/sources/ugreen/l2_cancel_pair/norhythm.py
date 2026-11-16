"""节拍 vs 非节拍 交叉表 —— 标的级 (cn_eq_stock_l2_unknow_cancel_norhythm)。

用途 (用户 2026-09-17 提出的反证法): 第三章发现「节拍越清晰的因子, 域依赖越强、风格载荷越重」,
猜测有规律的撤单背后是 beta (机构与高频的流动性供给行为) 而不是 alpha。要证伪它, 就把
**10 秒内不落在任何节拍点上**的撤单单独拿出来做成因子, 与节拍因子同口径对比 ——
若非节拍因子表现相当甚至更好, 说明信息不在节拍上。

一行 = 一个标的一个交易日, 列 = 时段 (4) × 体量档 (5) × 指标 (4):
  时段按**下单时刻** (与 sessband 同): auc 9:15–9:30 / open 9:30–10:00 / mid 10:00–14:30 / close 14:30–15:00
  体量按委托价 × 原始委托量: tiny <4万 / small 4–20万 / mid 20–100万 / big 100–500万 / huge ≥500万
  指标:
    rhy     存活时间在 [1 秒, 10 秒] **且**落在节拍点 ±10 ms 内的撤单笔数
    norhy   存活时间在 [1 秒, 10 秒] **且不**落在任何节拍点 ±10 ms 内的撤单笔数
    rhyamt / norhyamt  对应的被撤订单委托金额 (元, 委托价 × 原始委托量)

节拍点定义: 整数秒 / 半秒 / 四分之一秒, 即 250 ms 的整数倍 (1000, 1250, 1500, …, 10000)。
判据用整数取模: m = 存活毫秒 % 250, 落在 ±10 ms 内 ⟺ m ≤ 10 或 m ≥ 240 (10 ms 分辨率下即 3 个刻度)。
按刻度算, 节拍占 [1,10] 秒区间的 3/25 = 12%, 非节拍占 88%。

★ 与 sessband 的口径差异: sessband 的节拍族是**精确落格无容差**, 这里按广发口径给 ±10 ms;
  两表的「节拍笔数」因此不可逐值比, 只能各自内部比。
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

DATASET = "cn_eq_stock_l2_unknow_cancel_norhythm"
PAIR_COLS = ["symbol", "order_time_ms", "cancel_time_ms", "order_price", "order_quantity"]
WIN_LO, WIN_HI, GRID, TOL = 1_000, 10_000, 250, 10
NB, NS = len(BANDS), len(SESSIONS)
NKEY = NS * NB * 2
OUT_METRICS = ("rhy", "norhy", "rhyamt", "norhyamt")
COLUMNS = ["date", "symbol", *[f"{s}_{b}_{m}" for s, _, _ in SESSIONS for b in BANDS for m in OUT_METRICS]]


def aggregate_day(date: str, pair: pa.Table) -> pa.Table:
    ot = pair.column("order_time_ms").to_numpy().astype("int64")
    ct = pair.column("cancel_time_ms").to_numpy().astype("int64")
    lat = ct - ot
    amt = pair.column("order_price").to_numpy().astype("float64") / 1e4 \
        * pair.column("order_quantity").to_numpy().astype("float64")
    band = np.digitize(amt, np.asarray(COHORT_EDGES), right=False)      # 0..4
    sd = pc.dictionary_encode(pair.column("symbol").combine_chunks())
    inv = np.asarray(sd.indices).astype("int64")
    uniq = sd.dictionary.to_pylist()
    ns = len(uniq)

    sess = np.full(len(ot), -1, dtype="int64")
    for si, (_, lo, hi) in enumerate(SESSIONS):
        sess[(ot >= lo) & (ot < hi)] = si
    in_win = (lat >= WIN_LO) & (lat <= WIN_HI) & (sess >= 0)
    m = np.where(in_win, lat, 0) % GRID
    is_rhy = ((m <= TOL) | (m >= GRID - TOL)).astype("int64")

    key = ((sess * NB + band) * 2 + is_rhy)
    full = inv * NKEY + np.where(in_win, key, 0)
    cnt = np.bincount(full[in_win], minlength=ns * NKEY).reshape(ns, NS, NB, 2)
    asum = np.bincount(full[in_win], weights=amt[in_win], minlength=ns * NKEY).reshape(ns, NS, NB, 2)

    cols: dict[str, pa.Array] = {"date": pa.array([date] * ns), "symbol": pa.array(uniq)}
    for si, (s, _, _) in enumerate(SESSIONS):
        for bi, b in enumerate(BANDS):
            cols[f"{s}_{b}_rhy"] = pa.array(cnt[:, si, bi, 1])
            cols[f"{s}_{b}_norhy"] = pa.array(cnt[:, si, bi, 0])
            cols[f"{s}_{b}_rhyamt"] = pa.array(asum[:, si, bi, 1])
            cols[f"{s}_{b}_norhyamt"] = pa.array(asum[:, si, bi, 0])
    return pa.table(cols).select(COLUMNS).sort_by("symbol")


def build_range(days: Iterable[str], *, raw_root: Path, out_root: Path | None = None,
                progress_every: int = 20, skip_existing: bool = True, log=print) -> list[dict]:
    pair_dir = raw_root / PAIR_DATASET
    out_dir = (out_root or raw_root) / DATASET
    out_dir.mkdir(parents=True, exist_ok=True)
    days = [d for d in days if (pair_dir / f"{d}.parquet").exists()]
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
        tbl = aggregate_day(d, t)
        _write_atomic(tbl, out_dir / f"{d}.parquet")
        n_rhy = int(pc.sum(tbl.column("open_tiny_rhy")).as_py() or 0)
        n_nor = int(pc.sum(tbl.column("open_tiny_norhy")).as_py() or 0)
        rows.append({"date": d, "symbols": tbl.num_rows, "open_tiny_rhy": n_rhy, "open_tiny_norhy": n_nor})
        if k % progress_every == 0 or k == len(days):
            el = time.time() - t0
            log(f"[norhythm] {k}/{len(days)} {d} 标的 {tbl.num_rows} 开盘小单 节拍 {n_rhy} 非节拍 {n_nor} "
                f"用时 {el:.0f}s ({el/k:.2f}s/天)")
    io.shutdown(wait=False)
    return rows
