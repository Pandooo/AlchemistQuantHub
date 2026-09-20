"""时段 × 节拍 交叉表 —— 标的级。

为什么单独建表而不是加到整数秒底表: 整数秒底表只有时段的**总笔数**, 没有"这个时段里
撤单的节奏长什么样"。而市场级统计显示, 时段之间的区别恰恰不在总量而在节奏形状:

  · 集合竞价的整数秒尖峰只出现在 1/2/3/5 秒 (抬升 4.5/9.8/9.9/7.3), 6 秒以后完全变平
    (1.17–1.48); 连续竞价时段 1–9 秒处处有峰。集合竞价没有连续撮合, 挂单不会即时成交,
    依赖成交回报的亚秒轮询在这里失去意义, 剩下的只有"挂上去立刻复核一次"的动作。
  · 开盘与尾盘的节拍份额差呈单调: 3/6/9 秒 开/尾 = 1.414 > 非 3 倍整数秒 1.229 >
    半秒 1.115 > 四分之一秒 1.090。越"机构"的节拍, 尾盘掉得越多 —— 与尾盘合规约束一致。
  · 集合竞价内超大单的 3 秒格抬升 = 1.00 (一点节拍都没有), 挂上去 10 秒内只撤掉 19%。

两条都只在市场级验过。落到标的级才能判断它们是否携带截面信息, 这张表就是为此建的。

时段按**下单时刻**划分, 与整数秒底表口径一致。集合竞价另给一组"下单与撤单都在
9:15–9:30 之内"的列 (incall): 9:15–9:20 之后交易所不接受撤单, 挂在集合竞价却撤于
连续竞价的单子是另一回事, 混在一起会把两种行为算成一个。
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
    BUY, COHORT_EDGES, PAIR_DATASET, SELL, _write_atomic,
)

DATASET = "cn_eq_stock_l2_unknow_cancel_sessrhythm"
PAIR_COLS = ["symbol", "direction", "order_time_ms", "cancel_time_ms",
             "order_price", "order_quantity"]

_HMS = lambda h, m: (h * 3600 + m * 60) * 1000
AUC_LO, AUC_HI = _HMS(9, 15), _HMS(9, 30)
SESSIONS = (("open", _HMS(9, 30), _HMS(10, 0)),
            ("mid", _HMS(10, 0), _HMS(14, 30)),
            ("close", _HMS(14, 30), _HMS(15, 0) + 1))

# 节拍族 (精确落格, 10 ms 分辨率, 无容差) —— 与整数秒底表的群体特征同定义
INT_MS = tuple(range(1000, 10_001, 1000))               # 1–10 秒整数格
M369_MS = (3000, 6000, 9000)
NONM3_MS = tuple(t for t in INT_MS if t % 3000)          # 1,2,4,5,7,8,10 秒
HALF_MS = tuple(t for t in range(500, 10_000, 500) if t % 1000)
QUARTER_MS = tuple(t for t in range(250, 10_000, 250) if t % 500)
FAMILIES = (("int", INT_MS), ("m369", M369_MS), ("nonm3", NONM3_MS),
            ("half", HALF_MS), ("quarter", QUARTER_MS))

AUC_COLS = ["auc_cnt", "auc_amt", "auc_buy_cnt", "auc_sell_cnt", "auc_buy_amt", "auc_sell_amt",
            "auc_incall_cnt", "auc_incall_buy", "auc_incall_sell", "auc_incall_amt",
            "auc_le3s", "auc_int123", "auc_sub500",
            "auc_tiny", "auc_small", "auc_mid", "auc_big", "auc_huge", "auc_huge_amt"]
SESS_COLS = [f"{s}_{k}" for s, _, _ in SESSIONS
             for k in ("cnt", "amt", "sub500", *[f for f, _ in FAMILIES])]
COLUMNS = ["date", "symbol", *AUC_COLS, *SESS_COLS]


def _bc(inv: np.ndarray, mask: np.ndarray, ns: int, w: np.ndarray | None = None) -> pa.Array:
    if w is None:
        return pa.array(np.bincount(inv[mask], minlength=ns))
    return pa.array(np.bincount(inv[mask], weights=w[mask], minlength=ns))


def aggregate_day(date: str, pair: pa.Table) -> pa.Table:
    ot = pair.column("order_time_ms").to_numpy().astype("int64")
    ct = pair.column("cancel_time_ms").to_numpy().astype("int64")
    lat = ct - ot
    side = pair.column("direction").to_numpy()
    amt = pair.column("order_price").to_numpy().astype("float64") / 1e4 \
        * pair.column("order_quantity").to_numpy().astype("float64")
    band = np.digitize(amt, np.asarray(COHORT_EDGES), right=False)
    sd = pc.dictionary_encode(pair.column("symbol").combine_chunks())
    inv = np.asarray(sd.indices).astype(np.int64)
    uniq = sd.dictionary.to_pylist()
    ns = len(uniq)
    ok = lat >= 0
    sub500 = ok & (lat < 500)
    buy, sell = side == BUY, side == SELL

    cols: dict[str, pa.Array] = {"date": pa.array([date] * ns), "symbol": pa.array(uniq)}

    # ── 集合竞价 ──────────────────────────────────────────
    a = ok & (ot >= AUC_LO) & (ot < AUC_HI)
    incall = a & (ct < AUC_HI)                    # 下单与撤单都在集合竞价之内
    cols["auc_cnt"] = _bc(inv, a, ns)
    cols["auc_amt"] = _bc(inv, a, ns, amt)
    cols["auc_buy_cnt"] = _bc(inv, a & buy, ns)
    cols["auc_sell_cnt"] = _bc(inv, a & sell, ns)
    cols["auc_buy_amt"] = _bc(inv, a & buy, ns, amt)
    cols["auc_sell_amt"] = _bc(inv, a & sell, ns, amt)
    cols["auc_incall_cnt"] = _bc(inv, incall, ns)
    cols["auc_incall_buy"] = _bc(inv, incall & buy, ns)
    cols["auc_incall_sell"] = _bc(inv, incall & sell, ns)
    cols["auc_incall_amt"] = _bc(inv, incall, ns, amt)
    cols["auc_le3s"] = _bc(inv, a & (lat <= 3000), ns)
    cols["auc_int123"] = _bc(inv, a & np.isin(lat, np.asarray((1000, 2000, 3000))), ns)
    cols["auc_sub500"] = _bc(inv, a & sub500, ns)
    for nm, b in (("tiny", 0), ("small", 1), ("mid", 2), ("big", 3), ("huge", 4)):
        cols[f"auc_{nm}"] = _bc(inv, a & (band == b), ns)
    cols["auc_huge_amt"] = _bc(inv, a & (band == 4), ns, amt)

    # ── 连续竞价三段 × 节拍族 ─────────────────────────────
    for key, lo, hi in SESSIONS:
        m = ok & (ot >= lo) & (ot < hi)
        cols[f"{key}_cnt"] = _bc(inv, m, ns)
        cols[f"{key}_amt"] = _bc(inv, m, ns, amt)
        cols[f"{key}_sub500"] = _bc(inv, m & sub500, ns)
        for fam, ms in FAMILIES:
            cols[f"{key}_{fam}"] = _bc(inv, m & np.isin(lat, np.asarray(ms, dtype=lat.dtype)), ns)

    return pa.table(cols).select(COLUMNS).sort_by("symbol")


def build_range(days: Iterable[str], *, raw_root: Path, out_root: Path | None = None,
                progress_every: int = 20, log=print) -> list[dict]:
    pair_dir = raw_root / PAIR_DATASET
    out_dir = (out_root or raw_root) / DATASET
    out_dir.mkdir(parents=True, exist_ok=True)
    days = [d for d in days if (pair_dir / f"{d}.parquet").exists()]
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
        rows.append({"date": d, "symbols": tbl.num_rows, "pairs": t.num_rows,
                     "auc": int(pc.sum(tbl.column("auc_cnt")).as_py() or 0)})
        if k % progress_every == 0 or k == len(days):
            el = time.time() - t0
            log(f"  [{k}/{len(days)}] {d} 标的 {tbl.num_rows} 撤单 {t.num_rows:,} "
                f"集合竞价 {rows[-1]['auc']:,}  {el:.0f}s  ETA {el / k * (len(days) - k) / 60:.1f}min")
    io.shutdown(wait=True)
    return rows
