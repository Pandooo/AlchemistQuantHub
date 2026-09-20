"""撤单存活时长分档交叉表 —— 标的级 (cn_eq_stock_l2_unknow_cancel_survival)。

用途 (用户 2026-09-17 指定): 第三章四域最稳的因子是 (开盘小单撤单 − 尾盘小单撤单) ÷ 全天小单撤单笔数,
不含任何节拍条件。反证组把 [1,10] 秒切成节拍/非节拍后信息大幅流失, 但 [1,10] 秒只占全天小单撤单的 16–30%,
剩下的 70–84% 是「1 秒以内或 10 秒以上」的混合桶 —— **从混合桶推不出是哪一段在起作用**。
本表按用户给定的档位把存活时长完整切开, 每档单独因子化, 才能定位信息在哪个时长段。

一行 = 一个标的一个交易日, 列 = 时段 (4) × 体量档 (5) × 时长档 (7) × 指标 (2):
  时段按**下单时刻** (与 sessband 同): auc 9:15–9:30 / open 9:30–10:00 / mid 10:00–14:30 / close 14:30–15:00
  体量按委托价 × 原始委托量: tiny <4万 / small 4–20万 / mid 20–100万 / big 100–500万 / huge ≥500万
  时长档 (存活时间 = 撤单时刻 − 下单时刻, 左闭右开):
    lt1s    < 1 秒
    s1_10   1–10 秒
    s10_30  10–30 秒
    s30_60  30–60 秒
    m1_10   1–10 分钟
    m10_30  10–30 分钟
    gt30m   ≥ 30 分钟 (收全余量, 使七档相加 = 该 时段×体量 的全部撤单笔数)
  指标: cnt 笔数 / amt 被撤订单委托金额 (元, 委托价 × 原始委托量)

七档笔数相加等于 sessband 的 `{时段}_{体量}_cnt`, 可用于对账。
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

DATASET = "cn_eq_stock_l2_unknow_cancel_survival"
PAIR_COLS = ["symbol", "order_time_ms", "cancel_time_ms", "order_price", "order_quantity"]
BUCKETS = ("lt1s", "s1_10", "s10_30", "s30_60", "m1_10", "m10_30", "gt30m")
EDGES = np.array([1_000, 10_000, 30_000, 60_000, 600_000, 1_800_000], dtype="int64")   # 6 个分界 → 7 档
NB, NS, NT = len(BANDS), len(SESSIONS), len(BUCKETS)
NKEY = NS * NB * NT
COLUMNS = ["date", "symbol",
           *[f"{s}_{b}_{t}_{m}" for s, _, _ in SESSIONS for b in BANDS for t in BUCKETS for m in ("cnt", "amt")]]


def aggregate_day(date: str, pair: pa.Table) -> pa.Table:
    ot = pair.column("order_time_ms").to_numpy().astype("int64")
    ct = pair.column("cancel_time_ms").to_numpy().astype("int64")
    lat = ct - ot
    amt = pair.column("order_price").to_numpy().astype("float64") / 1e4 \
        * pair.column("order_quantity").to_numpy().astype("float64")
    band = np.digitize(amt, np.asarray(COHORT_EDGES), right=False)      # 0..4
    bucket = np.digitize(lat, EDGES, right=False)                      # 0..6 (右开区间)
    sd = pc.dictionary_encode(pair.column("symbol").combine_chunks())
    inv = np.asarray(sd.indices).astype("int64")
    uniq = sd.dictionary.to_pylist()
    ns = len(uniq)

    sess = np.full(len(ot), -1, dtype="int64")
    for si, (_, lo, hi) in enumerate(SESSIONS):
        sess[(ot >= lo) & (ot < hi)] = si
    ok = (lat >= 0) & (sess >= 0)
    key = ((sess * NB + band) * NT + bucket)
    full = inv * NKEY + np.where(ok, key, 0)
    cnt = np.bincount(full[ok], minlength=ns * NKEY).reshape(ns, NS, NB, NT)
    asum = np.bincount(full[ok], weights=amt[ok], minlength=ns * NKEY).reshape(ns, NS, NB, NT)

    cols: dict[str, pa.Array] = {"date": pa.array([date] * ns), "symbol": pa.array(uniq)}
    for si, (s, _, _) in enumerate(SESSIONS):
        for bi, b in enumerate(BANDS):
            for ti, t in enumerate(BUCKETS):
                cols[f"{s}_{b}_{t}_cnt"] = pa.array(cnt[:, si, bi, ti])
                cols[f"{s}_{b}_{t}_amt"] = pa.array(asum[:, si, bi, ti])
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
        lt1 = int(pc.sum(tbl.column("open_tiny_lt1s_cnt")).as_py() or 0)
        gt30 = int(pc.sum(tbl.column("open_tiny_gt30m_cnt")).as_py() or 0)
        rows.append({"date": d, "symbols": tbl.num_rows, "open_tiny_lt1s": lt1, "open_tiny_gt30m": gt30})
        if k % progress_every == 0 or k == len(days):
            el = time.time() - t0
            log(f"[survival] {k}/{len(days)} {d} 标的 {tbl.num_rows} 开盘小单 <1秒 {lt1} ≥30分 {gt30} "
                f"用时 {el:.0f}s ({el/k:.2f}s/天)")
    io.shutdown(wait=False)
    return rows
