"""单个交易日的加工编排: 归档落本地 → 分批定向解压 → 并行解析 → 增量落盘。

## 为什么不是「从 NAS 流式解压」

第一版是直接对 NAS 上的 7z 做流式解压 (py7zr WriterFactory 钩子), 在 2022 年的归档上
跑得很好。**上 2025/2026 时它崩了**, 根因是 py7zr 的解压模型:

> py7zr 对多块归档**按「每个压缩块一个线程」起线程, 且在任何 join 之前全部 start**,
> 每个线程还各自 `open(archive, "rb")`。

2022 归档只有 13 个压缩块, 所以只起 13 个线程, 在途标的峰值 15 个 —— 内存模型侥幸成立。
2025/2026 归档是 **2442 / 3122 个压缩块**, 于是:

- 主进程同时缓存数千个标的的 CSV 字节 —— 实测在途峰值 **2051 个标的 ≈ 9.4 GB**,
  叠加结果驻留后把 24 GB 机器打进 swap (实测 swap 用满 42 GB), worker 越多越慢
  (4 → 489.5s, 8 → 520.6s, 12 → 565.9s)
- 对 SMB 挂载点开**三千多条并发读流**, 而实测 3 流吞吐就已从 69 MB/s 掉到 47 —— 所谓
  「单流顺序读」从 2024 年的归档起就早已不成立, 实际有效吞吐只剩 8.8 MB/s

## 现在的做法

```
NAS 归档 ──[单次顺序 cp, 真·单流]──→ 本地 .7z (4-6 GB)
                                        │
                    按标的分批 (每批约 500 MB 解压量)
                                        │
              N 个 worker 进程各自对**本地**归档做定向解压
              (本地随机访问无寻道代价, 实测 800 标的/4.7s = 1 GB/s)
                                        │
                    每批返回紧凑结果 (不过 IPC 传原始 CSV)
                                        │
                        主进程按批序增量写 parquet row group
```

三个瓶颈同时消掉: 网络回到真正的单流顺序; 内存只驻留「在跑的那几批」;
IPC 从每日 28-38 GB 原始 CSV 降到约 4 GB 紧凑结果。

实测对比 (2025-01-02, 4.29 GB 归档 / 6134 标的 / 6234 万撤单对):

| | 旧 (NAS 流式) | 新 (本地分批) |
|---|---|---|
| 单日耗时 | 489.5 s | 见 qc 的 elapsed_s |
| 在途标的峰值 | 2051 | 每批标的数 |
| 换页 | swap 用满 42 GB | 无 |

归档拷贝可与上一天的计算重叠 (预取), 故稳态成本约为
`max(网络拷贝, 本地解析)`。本地磁盘同时最多存 2 个归档 (~12 GB), 用完即删。
"""

from __future__ import annotations

import concurrent.futures as cf
import multiprocessing as mp
import shutil
import threading
import time
from itertools import chain
from pathlib import Path

import numpy as np
import py7zr
import pyarrow as pa
from py7zr.io import NullIO, Py7zIO, WriterFactory

from . import book as B
from . import events as E
from . import writer as W
from .universe import (DEFAULT_UNIVERSE, classify, exchange_of,
                       make_filter, normalize_symbol)

ORDER_FILE = "逐笔委托.csv"
TRADE_FILE = "逐笔成交.csv"

# 沪市逐笔委托只含进簿委托 (即时全成交的主动单不出现), 深市为全量。
# 该标记随日频汇总落表, 防止下游把两市的委托笔数当同口径分母直接比。
COVERAGE = {"SZ": "full", "SH": "book_entering_only", "BJ": "unknown"}

# 每批的目标解压体量。批太小则定向解压的固定开销占比高, 批太大则单 worker 内存尖峰高。
BATCH_BYTES = 500_000_000

# 单批解析的超时 (秒)。worker 猝死时 ProcessPoolExecutor 会抛 BrokenProcessPool,
# 但「活着却卡住」只能靠超时兜。
BATCH_TIMEOUT = 1800


class _MemIO(Py7zIO):
    """把解压出的文件内容收进内存。"""

    __slots__ = ("buf", "_n")

    def __init__(self) -> None:
        self.buf: list[bytes] = []
        self._n = 0

    def write(self, data) -> int:
        b = bytes(data)
        self.buf.append(b)
        self._n += len(b)
        return len(b)

    def read(self, size=None) -> bytes:
        return b""

    def seek(self, offset, whence=0) -> int:
        return 0

    def flush(self) -> None:
        pass

    def close(self) -> None:
        pass

    def size(self) -> int:
        return self._n

    def value(self) -> bytes:
        return b"".join(self.buf)


class _BatchFactory(WriterFactory):
    """只收本批标的的逐笔委托/成交, 其余一律丢弃。

    定向解压 (`extract(targets=...)`) 已经让 py7zr 跳过不含目标的压缩块,
    这里再按文件名过滤一次, 避免同块内其他标的的文件被读进内存。
    """

    def __init__(self, want: set[str]) -> None:
        self.want = want
        self.got: dict[str, dict[str, _MemIO]] = {}

    def create(self, filename: str, mode: str = "wb"):
        parts = filename.split("/")
        if len(parts) != 3:
            return NullIO()
        symbol, base = parts[1], parts[2]
        if symbol not in self.want or base not in (ORDER_FILE, TRADE_FILE):
            return NullIO()
        io = _MemIO()
        self.got.setdefault(symbol, {})[base] = io
        return io


def archive_layout(archive: Path) -> dict[str, dict[str, int]]:
    """读归档清单: 每个标的有哪些逐笔文件、各多大 (未压缩字节)。

    只碰 7z 尾部头信息, 不触发解压, 实测 0.2 s。
    """
    layout: dict[str, dict[str, int]] = {}
    with py7zr.SevenZipFile(archive, "r") as z:
        for e in z.list():
            if e.is_directory:
                continue
            parts = e.filename.split("/")
            if len(parts) != 3 or parts[2] not in (ORDER_FILE, TRADE_FILE):
                continue
            layout.setdefault(parts[1], {})[parts[2]] = e.uncompressed or 0
    return layout


def make_batches(layout: dict[str, dict[str, int]], keep, target_bytes: int
                 ) -> list[list[str]]:
    """按解压体量把标的切成批, 每批内标的保持代码序 (便于产出按标的成块)。"""
    syms = sorted(s for s in layout if keep(s))
    batches: list[list[str]] = []
    cur: list[str] = []
    cur_bytes = 0
    for s in syms:
        sz = sum(layout[s].values())
        if cur and cur_bytes + sz > target_bytes:
            batches.append(cur)
            cur, cur_bytes = [], 0
        cur.append(s)
        cur_bytes += sz
    if cur:
        batches.append(cur)
    return batches


def _work_batch(args):
    """worker: 对**本地**归档定向解压一批标的, 逐个重建盘口并配对撤单。

    返回紧凑结果 (列数组 + 日频行 + 统计), 不把原始 CSV 送回主进程。
    """
    archive, date, symbols = args
    want = set(symbols)
    targets = [f"{date}/{s}/{f}" for s in symbols for f in (ORDER_FILE, TRADE_FILE)]
    factory = _BatchFactory(want)
    with py7zr.SevenZipFile(archive, "r") as z:
        z.extract(targets=targets, factory=factory)

    cols: dict[str, list] = {k: [] for k in W.PAIR_SCHEMA.names}
    daily_rows: list[dict] = []
    errors: dict[str, dict] = {}
    prefix_hits: dict[str, int] = {}
    tot = {k: 0 for k in _TOT_KEYS}

    for raw_name in symbols:
        slot = factory.got.get(raw_name)
        if not slot or ORDER_FILE not in slot:
            errors[raw_name] = {"missing": "order_file"}
            continue
        symbol = normalize_symbol(raw_name)
        try:
            ev = E.build(symbol, slot[ORDER_FILE].value(),
                         slot[TRADE_FILE].value() if TRADE_FILE in slot else b"",
                         exchange=exchange_of(raw_name))
            if len(ev) == 0:
                errors[symbol] = {"empty": 1}
                continue
            cp = B.replay(ev)
            cp.daily["exchange"] = ev.exchange
        except Exception as exc:                              # noqa: BLE001
            errors[symbol] = {"error": f"{type(exc).__name__}: {exc}"}
            continue

        ex = cp.daily.get("exchange", symbol[-2:])
        key = f"{symbol[:3]}.{ex}:{classify(symbol)}"
        prefix_hits[key] = prefix_hits.get(key, 0) + 1
        for k, v in _pair_arrays(date, symbol, ex, cp).items():
            cols[k].append(v)
        daily_rows.append(_daily_row(date, symbol, ex, cp))
        for k in tot:
            tot[k] += cp.daily.get(k, 0)
        tot["_by_ex"] = tot.get("_by_ex", 0)

    packed = {k: (np.concatenate(v) if v else np.empty(0, _COL_DTYPE[k]))
              for k, v in cols.items() if k in _COL_DTYPE}
    # 用 chain 而不是 sum(..., []) —— 后者对 N 个列表是 O(N^2) 拷贝
    packed["_str"] = {k: list(chain.from_iterable(cols[k])) for k in _STR_COLS}
    return packed, daily_rows, tot, errors, prefix_hits


_TOT_KEYS = ("orders", "cancels", "trades", "matched", "cancel_unmatched",
             "level_underflow", "seq_time_inversions", "same_ms_cross_table",
             "auction_uncross_trades", "stale_levels_evicted", "order_qty",
             "cancel_qty", "trade_qty")

_STR_COLS = ("date", "symbol", "exchange", "order_type")
_COL_DTYPE = {
    "order_id": np.int64, "direction": np.int8, "order_time_ms": np.int64,
    "cancel_time_ms": np.int64, "order_price": np.int64,
    "order_quantity": np.int64, "quantity": np.int64,
    "orderbook_distance_at_order": np.int32,
    "orderbook_distance_at_cancel": np.int32,
}


def _pair_arrays(date: str, symbol: str, ex: str, cp) -> dict:
    """一个标的的撤单对转成列数组, 行内按 order_id 排序。

    委托号随时间自增, 排完时间列近乎有序, 压缩率明显更好
    (实测单日 384 MB vs 按撤单时刻排的 419 MB)。
    纯派生列 (latency_ms / amount / filled_before_cancel) 不落库, 见 `writer.py`。
    """
    n = len(cp)
    o = np.argsort(cp.order_id, kind="stable")
    return {
        "date": [date] * n,
        "symbol": [symbol] * n,
        "exchange": [ex] * n,
        "order_type": cp.otype[o].tolist(),
        "order_id": cp.order_id[o],
        "direction": cp.side[o],
        "order_time_ms": cp.order_time_ms[o],
        "cancel_time_ms": cp.cancel_time_ms[o],
        "order_price": cp.order_price[o],
        "order_quantity": cp.order_qty[o],
        "quantity": cp.cancel_qty[o],
        "orderbook_distance_at_order": cp.dist_at_order[o],
        "orderbook_distance_at_cancel": cp.dist_at_cancel[o],
    }


def _daily_row(date: str, symbol: str, ex: str, cp) -> dict:
    d = cp.daily
    return {
        "date": date, "symbol": symbol, "exchange": ex,
        "order_coverage": COVERAGE.get(ex, "unknown"),
        "orders": d.get("orders", 0), "order_quantity": d.get("order_qty", 0),
        "cancels": d.get("cancels", 0), "cancel_quantity": d.get("cancel_qty", 0),
        "cancel_buy": d.get("cancel_buy", 0), "cancel_sell": d.get("cancel_sell", 0),
        "trades": d.get("trades", 0), "trade_quantity": d.get("trade_qty", 0),
        "trade_amount": d.get("trade_amount", 0) // 10_000,
        "market_orders": d.get("market_orders", 0),
        "best_own_orders": d.get("best_own_orders", 0),
        "cancel_unmatched": d.get("cancel_unmatched", 0),
        "level_underflow": d.get("level_underflow", 0),
        "max_order_price": int(cp.order_price.max()) if len(cp) else 0,
    }


def _batch_table(packed: dict) -> pa.Table:
    """把 worker 返回的列数组拼成 arrow Table (按 PAIR_SCHEMA 列序)。"""
    strs = packed.pop("_str")
    arrays = []
    for name in W.PAIR_SCHEMA.names:
        typ = W.PAIR_SCHEMA.field(name).type
        src = strs[name] if name in strs else packed[name]
        arrays.append(pa.array(src, typ))
    return pa.Table.from_arrays(arrays, schema=W.PAIR_SCHEMA)


def fetch_archive(src: Path, local_dir: Path) -> Path:
    """把归档顺序拷到本地 —— 这是整个流程里**唯一**一次读 NAS, 真正的单流。"""
    local_dir.mkdir(parents=True, exist_ok=True)
    dst = local_dir / src.name
    tmp = dst.with_suffix(".part")
    if dst.exists() and dst.stat().st_size == src.stat().st_size:
        return dst
    shutil.copyfile(src, tmp)
    tmp.replace(dst)
    return dst


def build_day(date: str, archive: Path, raw_ugreen: Path, *, workers: int = 6,
              universe: str = DEFAULT_UNIVERSE, dry_run: bool = False,
              local_dir: Path | None = None, local_archive: Path | None = None,
              keep_local: bool = False) -> dict:
    """加工一个交易日, 返回质检字典。

    ``local_archive`` 已由预取线程拷好时直接复用, 否则现拷。
    """
    t0 = time.time()
    keep = make_filter(universe)
    local_dir = local_dir or (Path.cwd() / ".data" / "tmp" / "l2_archive")

    t_fetch = time.time()
    la = local_archive if (local_archive and local_archive.exists()) \
        else fetch_archive(archive, local_dir)
    fetch_s = time.time() - t_fetch

    layout = archive_layout(la)
    batches = make_batches(layout, keep, BATCH_BYTES)
    n_kept = sum(len(b) for b in batches)

    pair_path = None
    writer = None
    daily_rows: list[dict] = []
    errors: dict = {}
    prefix_hits: dict[str, int] = {}
    tot = {k: 0 for k in _TOT_KEYS}
    per_ex = {"SZ": {k: 0 for k in _TOT_KEYS}, "SH": {k: 0 for k in _TOT_KEYS}}
    n_rows = 0
    ctx = mp.get_context("spawn")

    try:
        with cf.ProcessPoolExecutor(max_workers=workers, mp_context=ctx) as ex_pool:
            # 滑动窗口提交: 已完成但还没被消费的结果最多积压 workers*2 批,
            # 内存因此有界 (每批紧凑结果约 100-150 MB)。
            window = max(workers * 2, 4)
            futs: list = []
            nxt = 0
            for i in range(len(batches)):
                while nxt < len(batches) and len(futs) - i < window:
                    futs.append(ex_pool.submit(_work_batch, (str(la), date, batches[nxt])))
                    nxt += 1
                packed, drows, btot, berr, bhits = futs[i].result(timeout=BATCH_TIMEOUT)
                tbl = _batch_table(packed)
                if not dry_run and tbl.num_rows:
                    if writer is None:
                        pair_path, writer = W.open_pair_writer(raw_ugreen, date)
                    writer.write_table(tbl)
                n_rows += tbl.num_rows
                daily_rows.extend(drows)
                errors.update(berr)
                for k, v in bhits.items():
                    prefix_hits[k] = prefix_hits.get(k, 0) + v
                for k in tot:
                    tot[k] += btot.get(k, 0)
                del packed, tbl
    finally:
        if writer is not None:
            writer.close()

    # 分市场汇总由日频行还原 (worker 侧不按所拆分, 避免多传一份)
    for row in daily_rows:
        e = row["exchange"]
        if e not in per_ex:
            per_ex[e] = {k: 0 for k in _TOT_KEYS}
        per_ex[e]["orders"] += row["orders"]
        per_ex[e]["cancels"] += row["cancels"]
        per_ex[e]["trades"] += row["trades"]
        per_ex[e]["cancel_unmatched"] += row["cancel_unmatched"]
        per_ex[e]["level_underflow"] += row["level_underflow"]

    daily_table = pa.Table.from_pylist(daily_rows, schema=W.DAILY_SCHEMA)
    unmatched = tot["cancel_unmatched"]
    denom = tot["cancels"] + unmatched
    ratio = (unmatched / denom) if denom else 0.0

    qc = {
        "date": date,
        "dataset": W.DATASET_PAIR,
        "universe": universe,
        "symbols": len(daily_rows),
        "symbols_in_archive": len(layout),
        "symbols_in_universe": n_kept,
        "batches": len(batches),
        "cancel_pairs": n_rows,
        # 撤单配不到原委托 = 归档的逐笔委托流丢了记录 (源缺陷, 非加工问题)。
        # 实测 2022-01-06 下午丢了 13 段委托号, 全市场 4597 个标的同时受影响
        # (深市委托号是全交易所统一自增的, 丢一段即命中所有标的)。
        # 不剔除数据, 只在这里显式标出, 让下游能按天筛。
        "cancel_unmatched_ratio": round(ratio, 6),
        "data_quality_warning": "order_stream_gap" if ratio > 0.001 else None,
        "sz": per_ex.get("SZ", {}), "sh": per_ex.get("SH", {}), "total": tot,
        "universe_prefix_hits": dict(sorted(prefix_hits.items())),
        "errors": errors,
        "workers": workers,
        "fetch_s": round(fetch_s, 1),
        "elapsed_s": round(time.time() - t0, 1),
    }
    if dry_run:
        qc["dry_run"] = True
    else:
        qc.update(W.finish_day(raw_ugreen, date, pair_path, daily_table, qc))
    if not keep_local and la.parent == local_dir:
        la.unlink(missing_ok=True)
    return qc


class Prefetcher:
    """后台把下一天的归档拷到本地, 与当天的计算重叠。

    NAS 侧 SMB 并发读是负收益, 所以同一时刻只允许一条拷贝流;
    当天的计算全部在本地进行, 不与拷贝抢网络。
    """

    def __init__(self, local_dir: Path) -> None:
        self.local_dir = local_dir
        self._t: threading.Thread | None = None
        self._res: Path | None = None
        self._date: str | None = None

    def start(self, date: str, src: Path) -> None:
        if self._t is not None:
            return
        self._date = date

        def _run():
            try:
                self._res = fetch_archive(src, self.local_dir)
            except Exception:                                  # noqa: BLE001
                self._res = None

        self._t = threading.Thread(target=_run, daemon=True)
        self._t.start()

    def take(self, date: str) -> Path | None:
        if self._t is None or self._date != date:
            return None
        self._t.join()
        res, self._t, self._res, self._date = self._res, None, None, None
        return res
