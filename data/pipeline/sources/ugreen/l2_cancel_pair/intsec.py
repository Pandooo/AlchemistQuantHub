"""撤单整数秒间隔日频计数 (cn_eq_stock_l2_unknow_cancel_intsec) — 从撤单配对明细聚合。

一行 = 一个标的一个交易日:
- 全部方向: `cancels_total` / `cancels_le10s` / `sec_01..sec_30` (间隔恰好 = N×1000 ms 的撤单笔数)
- 按方向拆分 (2026-09-11 补): `*_buy` / `*_sell` 同名列, `direction=+1` 为买单撤单, `-1` 为卖单撤单
- 分母: `order_count` (日频委托汇总表的 `orders`), 两市口径不同 (沪市只含进簿委托), 见数据集 README

时间戳分辨率 10 ms, 整数秒尖峰是单格 delta, 不设容差。标的聚合用 pyarrow 字典编码 (C 层哈希),
不用 np.unique (8000 万条 Python 字符串排序单日数十秒)。读盘 (NAS SMB 单流 ~70 MB/s, 约 9 s/天)
与计算 (~1 s/天) 用一条预读线程重叠; NAS 端并发读是负收益, 不开多流。
"""

from __future__ import annotations

import os
import time
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

__all__ = ["INTSEC_DATASET", "SECS", "aggregate_day", "build_intsec_range", "intsec_columns"]

INTSEC_DATASET = "cn_eq_stock_l2_unknow_cancel_intsec"
PAIR_DATASET = "cn_eq_stock_l2_unknow_cancel_pair"
DAILY_DATASET = "cn_eq_stock_l2_unknow_order_daily"
SECS = list(range(1, 31))
PAIR_COLS = ["symbol", "direction", "order_time_ms", "cancel_time_ms"]
BUY, SELL = 1, -1


def intsec_columns() -> list[str]:
    """落表列序 (旧 37 列在前保持不变, 方向拆分列追加在后)。"""
    base = ["date", "symbol", "cancels_total", "cancels_le10s", *[f"sec_{s:02d}" for s in SECS],
            "order_count", "exchange", "order_coverage"]
    extra = []
    for side in ("buy", "sell"):
        extra += [f"cancels_total_{side}", f"cancels_le10s_{side}", *[f"sec_{s:02d}_{side}" for s in SECS]]
    return base + extra


def _counts(inv: np.ndarray, lat: np.ndarray, mask: np.ndarray, ns: int, suffix: str) -> dict[str, pa.Array]:
    m_inv = inv[mask]
    m_lat = lat[mask]
    out = {
        f"cancels_total{suffix}": pa.array(np.bincount(m_inv, minlength=ns)),
        f"cancels_le10s{suffix}": pa.array(np.bincount(m_inv[m_lat <= 10_000], minlength=ns)),
    }
    for s in SECS:
        out[f"sec_{s:02d}{suffix}"] = pa.array(np.bincount(m_inv[m_lat == s * 1000], minlength=ns))
    return out


def aggregate_day(date: str, pair_table: pa.Table, daily_path: Path | None) -> pa.Table:
    """单日聚合: 撤单配对 (4 列) → 每标的整数秒计数 (全部 + 买 + 卖) + 委托分母。"""
    lat = pair_table.column("cancel_time_ms").to_numpy() - pair_table.column("order_time_ms").to_numpy()
    direction = pair_table.column("direction").to_numpy()
    sd = pc.dictionary_encode(pair_table.column("symbol").combine_chunks())
    inv = np.asarray(sd.indices).astype(np.int64)
    uniq = sd.dictionary.to_pylist()
    ns = len(uniq)
    all_mask = np.ones(len(lat), dtype=bool)
    cols: dict[str, pa.Array] = {"date": pa.array([date] * ns), "symbol": pa.array(uniq)}
    cols.update(_counts(inv, lat, all_mask, ns, ""))
    tbl = pa.table(cols)

    # 分母 + 交易所 + 委托口径: 来自日频委托汇总表 (同日同标的)
    if daily_path is not None and daily_path.exists():
        daily = pq.read_table(daily_path, columns=["symbol", "orders", "exchange", "order_coverage"])
        daily = daily.rename_columns(["symbol", "order_count", "exchange", "order_coverage"])
        tbl = tbl.join(daily, keys="symbol", join_type="left outer")
    else:
        tbl = tbl.append_column("order_count", pa.nulls(ns, pa.int64()))
        tbl = tbl.append_column("exchange", pa.nulls(ns, pa.string()))
        tbl = tbl.append_column("order_coverage", pa.nulls(ns, pa.string()))

    # 方向拆分 (join 可能改变行序, 用 symbol 对齐)
    order = pc.index_in(tbl.column("symbol"), pa.array(uniq)).to_numpy()
    side_cols: dict[str, pa.Array] = {}
    for side, suffix in ((BUY, "_buy"), (SELL, "_sell")):
        part = _counts(inv, lat, direction == side, ns, suffix)
        for k, v in part.items():
            side_cols[k] = pa.array(v.to_numpy()[order])
    for k, v in side_cols.items():
        tbl = tbl.append_column(k, v)
    tbl = tbl.select(intsec_columns())
    return tbl.sort_by("symbol")


def _write_atomic(table: pa.Table, path: Path) -> None:
    tmp = path.with_name(path.name + ".tmp")
    pq.write_table(table, tmp, compression="zstd", compression_level=9)
    os.replace(tmp, path)


def build_intsec_range(
    days: Iterable[str],
    *,
    raw_root: Path,
    out_root: Path | None = None,
    progress_every: int = 20,
    log=print,
) -> list[dict]:
    """按日重建整数秒计数表 (覆盖写, 原子替换)。返回逐日摘要。"""
    pair_dir = raw_root / PAIR_DATASET
    daily_dir = raw_root / DAILY_DATASET
    out_dir = (out_root or raw_root) / INTSEC_DATASET
    out_dir.mkdir(parents=True, exist_ok=True)
    days = [d for d in days if (pair_dir / f"{d}.parquet").exists()]
    if not days:
        return []
    io = ThreadPoolExecutor(max_workers=1)
    pending = io.submit(pq.read_table, pair_dir / f"{days[0]}.parquet", columns=PAIR_COLS)
    rows: list[dict] = []
    t0 = time.time()
    for k, d in enumerate(days, 1):
        t = pending.result()
        if k < len(days):
            pending = io.submit(pq.read_table, pair_dir / f"{days[k]}.parquet", columns=PAIR_COLS)
        tbl = aggregate_day(d, t, daily_dir / f"{d}.parquet")
        _write_atomic(tbl, out_dir / f"{d}.parquet")
        buy = pc.sum(tbl.column("cancels_total_buy")).as_py()
        sell = pc.sum(tbl.column("cancels_total_sell")).as_py()
        rows.append({"date": d, "symbols": tbl.num_rows, "pairs": t.num_rows, "buy": buy, "sell": sell,
                     "order_count_missing": int(pc.sum(pc.is_null(tbl.column("order_count"))).as_py() or 0)})
        if k % progress_every == 0 or k == len(days):
            el = time.time() - t0
            log(f"  [{k}/{len(days)}] {d} 标的 {tbl.num_rows} 撤单 {t.num_rows:,} (买 {buy:,} / 卖 {sell:,})  "
                f"{el:.0f}s  ETA {el / k * (len(days) - k) / 60:.1f}min")
    io.shutdown(wait=True)
    return rows
