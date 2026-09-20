"""撤单的算法节拍与时间覆盖日频统计 (cn_eq_stock_l2_unknow_cancel_algomin) — 从撤单配对明细聚合。

一行 = 一个标的一个交易日。两组指标, 都是既有 intsec 表算不出来的:

**① 时间覆盖 (`active_minutes_*`)** — 当日有撤单动作的**不同分钟格数**。既有 `coh_minute`
是"撤单落在 5/10/15/20/30 分钟整点的笔数", 是计数不是覆盖度, 两者无关。按下单时刻与撤单时刻
各算一套: 同一天两者可差 5 个分钟格 (下单可发生在集合竞价, 撤单在连续竞价才生效)。
它是"撤单笔数 ÷ 活跃分钟数"这类时间密度指标的分母。

**② 带容差的整数秒 (`algo_*`)** — 间隔落在 N 秒 **±tol 毫秒**内的撤单笔数。既有 `sec_01..30`
是"恰好 = N×1000 ms, 无容差", 本表补上容差口径, 理由是**分辨率**:

    归档时间戳的分辨率是 10 ms。真实间隔恰好 N 秒的撤单, 下单与撤单两个时刻各自落格后,
    观测间隔会散在 {N×1000−10, N×1000, N×1000+10} 三格里 —— 无容差口径只数中间那格,
    系统性漏掉约两成。±10 ms 正是分辨率决定的窗口宽度, 不是拍脑袋调出来的参数。

    代价是真实间隔 N 秒 ±5 ms (本不是整数秒) 的笔也会被舍进同一格。尖峰高度是基线的
    4–10 倍, 故窗口内约有一到两成杂质, 且各标的大致同比例 —— 这部分不可剔除, 见数据集 README。

`algo_t0_le30` 是无容差对照, 应与 intsec 表 `sec_01..sec_30` 之和逐值相等, 用作两表的交叉校验。

标的聚合走 pyarrow 字典编码 (C 层哈希), 不用 np.unique 排 Python 字符串。读盘与计算用一条
预读线程重叠 —— 本地副本 (`.data/raw/derived`) 约 0.4–4.5 s/天, NAS 过 SMB 慢一个量级,
故 `--raw-root` 默认指向本地副本读, `--out-root` 仍写 NAS (NAS 是事实源, 见 derived/README)。
"""

from __future__ import annotations

import json
import time
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

__all__ = ["ALGOMIN_DATASET", "TOL_CAPS", "aggregate_day", "algomin_columns", "build_algomin_range"]

ALGOMIN_DATASET = "cn_eq_stock_l2_unknow_cancel_algomin"
PAIR_DATASET = "cn_eq_stock_l2_unknow_cancel_pair"
PAIR_COLS = ["symbol", "direction", "order_time_ms", "cancel_time_ms"]

# (容差 ms, 间隔上限 ms) —— 主口径 (10, 30s) 由与广发因子库的逐日对账选定 (偏离归零),
# 另两档保留为对照: (10, 60s) 放宽上限, (0, 30s) 无容差 (= intsec sec_01..30 之和)。
TOL_CAPS: tuple[tuple[int, int], ...] = ((10, 30_000), (10, 60_000), (0, 30_000))

BUY, SELL = 1, -1
_MIN_BASE = 1024          # 分钟格打包基数; 当日分钟序号必须 < 此值 (15:00 = 900)


def _tag(tol: int, cap: int) -> str:
    return f"t{tol}_le{cap // 1000}"


def algomin_columns() -> list[str]:
    cols = ["date", "symbol", "exchange", "cancels_total", "cancels_total_buy", "cancels_total_sell",
            "active_minutes_order", "active_minutes_cancel"]
    for tol, cap in TOL_CAPS:
        cols += [f"algo_{_tag(tol, cap)}{s}" for s in ("", "_buy", "_sell")]
    return cols


def _distinct_minutes(code: np.ndarray, tms: np.ndarray, n: int) -> np.ndarray:
    """每个标的出现过的不同分钟格数。"""
    minute = tms // 60_000
    if minute.size and minute.max() >= _MIN_BASE:
        raise ValueError(f"分钟序号 {int(minute.max())} 越界 (基数 {_MIN_BASE}), 时间戳口径可能已变")
    uniq = np.unique(code * _MIN_BASE + minute)
    return np.bincount(uniq // _MIN_BASE, minlength=n)


def aggregate_day(date: str, pairs: pa.Table) -> pa.Table:
    """单日聚合。`pairs` 需含 PAIR_COLS。"""
    sym = pairs.column("symbol").combine_chunks().dictionary_encode()
    code = sym.indices.to_numpy(zero_copy_only=False).astype(np.int64)
    names = sym.dictionary.to_pylist()
    n = len(names)
    order_ms = pairs.column("order_time_ms").to_numpy()
    cancel_ms = pairs.column("cancel_time_ms").to_numpy()
    buy = pairs.column("direction").to_numpy(zero_copy_only=False) == BUY

    data: dict[str, object] = {
        "date": [date] * n,
        "symbol": names,
        "exchange": [s[-2:] for s in names],
        "cancels_total": np.bincount(code, minlength=n).astype("int32"),
        "cancels_total_buy": np.bincount(code[buy], minlength=n).astype("int32"),
        "cancels_total_sell": np.bincount(code[~buy], minlength=n).astype("int32"),
        "active_minutes_order": _distinct_minutes(code, order_ms, n).astype("int16"),
        "active_minutes_cancel": _distinct_minutes(code, cancel_ms, n).astype("int16"),
    }

    latency = cancel_ms - order_ms
    remainder = latency % 1000
    for tol, cap in TOL_CAPS:
        near_int = (remainder <= tol) | (remainder >= 1000 - tol)
        hit = (latency > 0) & (latency <= cap) & near_int
        tag = _tag(tol, cap)
        data[f"algo_{tag}"] = np.bincount(code[hit], minlength=n).astype("int32")
        data[f"algo_{tag}_buy"] = np.bincount(code[hit & buy], minlength=n).astype("int32")
        data[f"algo_{tag}_sell"] = np.bincount(code[hit & ~buy], minlength=n).astype("int32")

    return pa.table({c: data[c] for c in algomin_columns()})


def _write_atomic(table: pa.Table, path: Path) -> None:
    """原子落盘; SMB 上退回「先删再改名」(同 intsec._write_atomic 的理由)。"""
    import errno
    import os

    tmp = path.with_suffix(".tmp")
    pq.write_table(table, tmp, compression="zstd", compression_level=9)
    try:
        os.replace(tmp, path)
    except OSError as exc:
        if exc.errno not in (errno.EBUSY, errno.EACCES):
            raise
        path.unlink(missing_ok=True)
        os.replace(tmp, path)


def _qc(date: str, table: pa.Table, n_pairs: int) -> dict:
    ex = np.asarray(table.column("exchange").to_pylist())
    cancels = table.column("cancels_total").to_numpy()
    mins = table.column("active_minutes_order").to_numpy()
    main = table.column(f"algo_{_tag(*TOL_CAPS[0])}").to_numpy()
    qc = {"date": date, "symbols": table.num_rows, "pairs": int(n_pairs),
          "active_minutes_max": int(mins.max()) if mins.size else 0,
          "algo_share_median": float(np.median(main / np.maximum(cancels, 1))) if cancels.size else 0.0}
    for mkt in ("SH", "SZ"):
        m = ex == mkt
        qc[f"symbols_{mkt}"] = int(m.sum())
        qc[f"cancels_{mkt}"] = int(cancels[m].sum())
    # 分钟数为 0 但有撤单 = 聚合异常; 健康值为 0
    qc["zero_minutes_with_cancels"] = int(((mins == 0) & (cancels > 0)).sum())
    return qc


def build_algomin_range(
    days: Iterable[str],
    *,
    raw_root: Path,
    out_root: Path | None = None,
    skip_existing: bool = True,
    progress_every: int = 20,
    log=print,
) -> list[dict]:
    """按日重建算法节拍/时间覆盖表 (覆盖写, 原子替换)。返回逐日质检摘要。"""
    pair_dir = raw_root / PAIR_DATASET
    out_dir = (out_root or raw_root) / ALGOMIN_DATASET
    out_dir.mkdir(parents=True, exist_ok=True)
    days = [d for d in days if (pair_dir / f"{d}.parquet").exists()]
    if skip_existing:
        days = [d for d in days if not (out_dir / f"{d}.parquet").exists()]
    if not days:
        return []

    io = ThreadPoolExecutor(max_workers=1)
    pending = io.submit(pq.read_table, pair_dir / f"{days[0]}.parquet", columns=PAIR_COLS)
    rows: list[dict] = []
    t0 = time.time()
    for k, d in enumerate(days, 1):
        tbl = pending.result()
        if k < len(days):
            pending = io.submit(pq.read_table, pair_dir / f"{days[k]}.parquet", columns=PAIR_COLS)
        out = aggregate_day(d, tbl)
        _write_atomic(out, out_dir / f"{d}.parquet")
        qc = _qc(d, out, tbl.num_rows)
        (out_dir / f"{d}.qc.json").write_text(json.dumps(qc, ensure_ascii=False, indent=2), encoding="utf-8")
        rows.append(qc)
        if k % progress_every == 0 or k == len(days):
            log(f"  [{k}/{len(days)}] {d} 标的 {out.num_rows} 撤单 {tbl.num_rows} ({time.time() - t0:.0f}s)")
    io.shutdown(wait=False)
    return rows
