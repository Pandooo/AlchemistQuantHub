"""时段 × 体量 × 节拍 三维交叉表 —— 标的级 (cn_eq_stock_l2_unknow_cancel_sessband)。

为什么再建一张表: 已有的两张聚合表各缺一维 ——
  · 整数秒底表 (intsec) 有「体量 × 节拍」(coh_*) 与「时段」(sess_*_cnt), 但时段不分节拍
  · 时段×节拍窄表 (sessrhythm) 有「时段 × 节拍」, 但不分体量
第一章报告的证据链落在三维交叉上: 小单在开盘半小时的 3 秒 / 6 秒撤单 (机构特征),
小单的四分之一秒与前 100 毫秒、中大单的半秒 (高频特征), 都是 时段 × 体量 × 节拍 的格子。
第二章要拿这些格子的日频序列与低频公认指标 (基金持仓 / 中证 800 / 中证 2000) 对照,
市场级序列 = 本表按日对标的求和, 标的级用于截面与风格拆解。

一行 = 一个标的一个交易日, 列 = 时段 (4) × 体量档 (5) × 指标 (16) + 集合竞价价内笔数 (5):
  时段按**下单时刻**: auc 9:15–9:30 / open 9:30–10:00 / mid 10:00–14:30 / close 14:30–15:00
  体量按委托价 × 原始委托量: tiny <4万 / small 4–20万 / mid 20–100万 / big 100–500万 / huge ≥500万
  指标: cnt 笔数 / amt 委托金额(元) / sub100 <100ms / sub500 <500ms /
        quarter 四分之一秒族 (250/750/…, 不含半秒整秒) / half 半秒族 (500/1500/…, 不含整秒) /
        s01..s10 恰好落在 N×1000 ms 的格 (10 ms 分辨率, 无容差)
  auc_<band>_incall: 下单与撤单都在 9:15–9:30 之内 (挂在集合竞价 ≠ 撤在集合竞价, 见第五份报告)

实现: 把 (时段, 体量, 互斥节拍类) 编成一个 0..299 的整数键, 与标的字典码合成一个键做**一次**
bincount (金额再做一次带权 bincount), 不逐列扫 —— 300 列逐列布尔掩码在 1300 万行上要几十秒,
合键后不到 1 秒。互斥节拍类 16 个: <100ms / 100–499ms(不含250) / 250ms / 四分之一秒(≥750) / 半秒 / s01..s10 / 其它;
cnt、sub500、quarter 由互斥类求和得到 (250 ms 同时计入 sub500 与 quarter, 与窄表口径一致)。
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

DATASET = "cn_eq_stock_l2_unknow_cancel_sessband"
PAIR_COLS = ["symbol", "order_time_ms", "cancel_time_ms", "order_price", "order_quantity"]

_HMS = lambda h, m: (h * 3600 + m * 60) * 1000
SESSIONS = (("auc", _HMS(9, 15), _HMS(9, 30)),
            ("open", _HMS(9, 30), _HMS(10, 0)),
            ("mid", _HMS(10, 0), _HMS(14, 30)),
            ("close", _HMS(14, 30), _HMS(15, 0) + 1))
BANDS = ("tiny", "small", "mid", "big", "huge")
# 互斥节拍类 (顺序即列内编号)
# 250 ms 单列: 它既属于前半秒 (<500ms) 又是四分之一秒族的首格, 两个输出列都要算它, 故互斥类里单独占一格
FAMS = ("sub100", "sub100_500x", "q250", "quarter_ge750", "half",
        *[f"s{k:02d}" for k in range(1, 11)], "other")
NF, NB, NS = len(FAMS), len(BANDS), len(SESSIONS)          # 16, 5, 4
NKEY = NS * NB * NF                                        # 320
OUT_METRICS = ("cnt", "amt", "sub100", "sub500", "quarter", "half",
               *[f"s{k:02d}" for k in range(1, 11)])
COLUMNS = ["date", "symbol",
           *[f"{s}_{b}_{m}" for s, _, _ in SESSIONS for b in BANDS for m in OUT_METRICS],
           *[f"auc_{b}_incall" for b in BANDS]]

_QUARTER = np.array([t for t in range(250, 10_000, 250) if t % 500], dtype="int64")
_HALF = np.array([t for t in range(500, 10_000, 500) if t % 1000], dtype="int64")


def _fam_index(lat: np.ndarray) -> np.ndarray:
    """每笔撤单的互斥节拍类编号 0..14 (lat 单位 ms, 已保证 ≥ 0)。"""
    # 用取模代替 np.isin: 9000 万行上 np.isin 两次要 4–5 秒, 取模不到 1 秒; 结果逐元素相同 (已对账)
    f = np.full(len(lat), NF - 1, dtype="int64")           # other
    lt10 = lat < 10_000
    f[lt10 & (lat % 250 == 0) & (lat % 500 != 0)] = 3       # 750/1250/… (250 在下面单独覆盖)
    f[lt10 & (lat % 500 == 0) & (lat % 1000 != 0)] = 4      # 半秒族
    m_int = (lat % 1000 == 0) & (lat >= 1000) & (lat <= 10_000)
    f[m_int] = 4 + lat[m_int] // 1000                       # s01 → 5, …, s10 → 14
    f[(lat >= 100) & (lat < 500)] = 1                       # 100–499ms (含 250, 下一行再挑出)
    f[lat == 250] = 2
    f[lat < 100] = 0
    return f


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
    ok = (lat >= 0) & (sess >= 0)
    fam = _fam_index(np.where(ok, lat, 0))
    key = (sess * NB + band) * NF + fam                    # 0..319
    full = inv * NKEY + key
    cnt = np.bincount(full[ok], minlength=ns * NKEY).reshape(ns, NS, NB, NF)
    amt_sum = np.bincount(full[ok], weights=amt[ok], minlength=ns * NKEY).reshape(ns, NS, NB, NF)

    cols: dict[str, pa.Array] = {"date": pa.array([date] * ns), "symbol": pa.array(uniq)}
    for si, (s, _, _) in enumerate(SESSIONS):
        for bi, b in enumerate(BANDS):
            c = cnt[:, si, bi, :]
            cols[f"{s}_{b}_cnt"] = pa.array(c.sum(axis=1))
            cols[f"{s}_{b}_amt"] = pa.array(amt_sum[:, si, bi, :].sum(axis=1))
            cols[f"{s}_{b}_sub100"] = pa.array(c[:, 0])
            cols[f"{s}_{b}_sub500"] = pa.array(c[:, 0] + c[:, 1] + c[:, 2])
            cols[f"{s}_{b}_quarter"] = pa.array(c[:, 2] + c[:, 3])
            cols[f"{s}_{b}_half"] = pa.array(c[:, 4])
            for k in range(1, 11):
                cols[f"{s}_{b}_s{k:02d}"] = pa.array(c[:, 4 + k])
    incall = ok & (sess == 0) & (ct < SESSIONS[0][2])
    ic = np.bincount(inv[incall] * NB + band[incall], minlength=ns * NB).reshape(ns, NB)
    for bi, b in enumerate(BANDS):
        cols[f"auc_{b}_incall"] = pa.array(ic[:, bi])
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
    io = ThreadPoolExecutor(max_workers=1)          # 读盘与计算重叠; NAS 多流是负收益, 只开一路
    pending = io.submit(pq.read_table, pair_dir / f"{days[0]}.parquet", columns=PAIR_COLS)
    rows, t0 = [], time.time()
    for k, d in enumerate(days, 1):
        t = pending.result()
        if k < len(days):
            pending = io.submit(pq.read_table, pair_dir / f"{days[k]}.parquet", columns=PAIR_COLS)
        tbl = aggregate_day(d, t)
        _write_atomic(tbl, out_dir / f"{d}.parquet")
        n_open = int(pc.sum(tbl.column("open_tiny_cnt")).as_py() or 0)
        rows.append({"date": d, "symbols": tbl.num_rows, "pairs": t.num_rows, "open_tiny": n_open})
        if k % progress_every == 0 or k == len(days):
            el = time.time() - t0
            log(f"  [{k}/{len(days)}] {d} 标的 {tbl.num_rows} 撤单 {t.num_rows:,} "
                f"开盘小单 {n_open:,}  {el:.0f}s  ETA {el / k * (len(days) - k) / 60:.1f}min")
    io.shutdown(wait=True)
    return rows


# ═══════════════════════════════════════════════════════════════════════
# 金额口径 (2026-09-16 用户追加): 从撤单追溯到下单 —— 同一格子里被撤订单的 委托金额 / 撤单前已成交金额 /
# 已成交笔数。委托金额 = 委托价 × 原始委托量; 已成交金额 = 委托价 × (原始委托量 − 撤单量); 已成交笔数 =
# 撤单前有过成交的订单数。与笔数表同键 (date, symbol), 单独落表, 笔数表不重建。
# 节拍族只取特征用到的 7 个: all / sub100 / quarter / half / s03 / s06 / int(1–10 秒); 每族 3 个金额指标。
# ═══════════════════════════════════════════════════════════════════════
DATASET_MONEY = "cn_eq_stock_l2_unknow_cancel_sessband_money"
PAIR_COLS_MONEY = [*PAIR_COLS, "quantity"]
MFAMS = ("all", "sub100", "quarter", "half", "s03", "s06", "int")
MMETRICS = ("amt", "fill", "fillcnt")
COLUMNS_MONEY = ["date", "symbol",
                 *[f"{s}_{b}_{f}_{m}" for s, _, _ in SESSIONS for b in BANDS for f in MFAMS for m in MMETRICS]]
_FAM_IDX = {"sub100": [0], "quarter": [2, 3], "half": [4], "s03": [4 + 3], "s06": [4 + 6],
            "int": list(range(5, 15)), "all": list(range(NF))}


def aggregate_money_day(date: str, pair: pa.Table) -> pa.Table:
    ot = pair.column("order_time_ms").to_numpy().astype("int64")
    ct = pair.column("cancel_time_ms").to_numpy().astype("int64")
    lat = ct - ot
    px = pair.column("order_price").to_numpy().astype("float64") / 1e4
    oq = pair.column("order_quantity").to_numpy().astype("float64")
    cq = pair.column("quantity").to_numpy().astype("float64")
    amt = px * oq
    filled = np.maximum(oq - cq, 0.0)
    fill = px * filled
    band = np.digitize(amt, np.asarray(COHORT_EDGES), right=False)
    sd = pc.dictionary_encode(pair.column("symbol").combine_chunks())
    inv = np.asarray(sd.indices).astype("int64")
    uniq = sd.dictionary.to_pylist()
    ns = len(uniq)
    sess = np.full(len(ot), -1, dtype="int64")
    for si, (_, lo, hi) in enumerate(SESSIONS):
        sess[(ot >= lo) & (ot < hi)] = si
    ok = (lat >= 0) & (sess >= 0)
    fam = _fam_index(np.where(ok, lat, 0))
    full = (inv * NKEY + (sess * NB + band) * NF + fam)[ok]
    shape = (ns, NS, NB, NF)
    A = np.bincount(full, weights=amt[ok], minlength=ns * NKEY).reshape(shape)
    Fm = np.bincount(full, weights=fill[ok], minlength=ns * NKEY).reshape(shape)
    Fc = np.bincount(full, weights=(filled[ok] > 0).astype("float64"), minlength=ns * NKEY).reshape(shape)
    cols: dict[str, pa.Array] = {"date": pa.array([date] * ns), "symbol": pa.array(uniq)}
    for si, (s, _, _) in enumerate(SESSIONS):
        for bi, b in enumerate(BANDS):
            for f in MFAMS:
                ix = _FAM_IDX[f]
                cols[f"{s}_{b}_{f}_amt"] = pa.array(A[:, si, bi, ix].sum(axis=1))
                cols[f"{s}_{b}_{f}_fill"] = pa.array(Fm[:, si, bi, ix].sum(axis=1))
                cols[f"{s}_{b}_{f}_fillcnt"] = pa.array(Fc[:, si, bi, ix].sum(axis=1).astype("int64"))
    return pa.table(cols).select(COLUMNS_MONEY).sort_by("symbol")


def build_money_range(days: Iterable[str], *, raw_root: Path, out_root: Path | None = None,
                      progress_every: int = 20, skip_existing: bool = True, log=print) -> list[dict]:
    pair_dir = raw_root / PAIR_DATASET
    out_dir = (out_root or raw_root) / DATASET_MONEY
    out_dir.mkdir(parents=True, exist_ok=True)
    days = [d for d in days if (pair_dir / f"{d}.parquet").exists()]
    if skip_existing:
        days = [d for d in days if not (out_dir / f"{d}.parquet").exists()]
    if not days:
        return []
    io = ThreadPoolExecutor(max_workers=1)
    pending = io.submit(pq.read_table, pair_dir / f"{days[0]}.parquet", columns=PAIR_COLS_MONEY)
    rows, t0 = [], time.time()
    for k, d in enumerate(days, 1):
        t = pending.result()
        if k < len(days):
            pending = io.submit(pq.read_table, pair_dir / f"{days[k]}.parquet", columns=PAIR_COLS_MONEY)
        tbl = aggregate_money_day(d, t)
        _write_atomic(tbl, out_dir / f"{d}.parquet")
        a = float(pc.sum(tbl.column("open_tiny_all_amt")).as_py() or 0)
        rows.append({"date": d, "symbols": tbl.num_rows, "pairs": t.num_rows, "open_tiny_amt": a})
        if k % progress_every == 0 or k == len(days):
            el = time.time() - t0
            log(f"  [{k}/{len(days)}] {d} 标的 {tbl.num_rows} 撤单 {t.num_rows:,} 开盘小单委托额 {a/1e8:.1f} 亿  "
                f"{el:.0f}s  ETA {el / k * (len(days) - k) / 60:.1f}min")
    io.shutdown(wait=True)
    return rows
