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

# 流式模式每攒多少个标的写一个 parquet row group
STREAM_FLUSH = 200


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
        got = entry_parts(filename)
        if got is None:
            return NullIO()
        symbol, base = got
        if symbol not in self.want or base not in (ORDER_FILE, TRADE_FILE):
            return NullIO()
        io = _MemIO()
        self.got.setdefault(symbol, {})[base] = io
        return io


class _StreamIO(_MemIO):
    """流式模式的收集器: 按累计字节数判「写完」并回调。"""

    __slots__ = ("_expect", "_on_done", "_fired")

    def __init__(self, expect: int, on_done) -> None:
        super().__init__()
        self._expect = expect
        self._on_done = on_done
        self._fired = False

    def write(self, data) -> int:
        n = super().write(data)
        if self._n >= self._expect and not self._fired:
            self._fired = True
            self._on_done()
        return n

    def close(self) -> None:
        if not self._fired:
            self._fired = True
            self._on_done()


class _StreamFactory(WriterFactory):
    """流式模式 (固实 / 少块归档): 整包顺序解压, 每收齐一个标的的两个文件就派发。

    只在 folder 数 ≤ STREAM_MAX_FOLDERS 时使用 —— py7zr 的线程数 = folder 数,
    少块归档解压近乎有序、在途标的天然有界; 多块归档必须走分批定向解压
    (见模块 docstring 里 3122 线程的教训)。收齐判据是「每个文件都**写完**」。
    """

    def __init__(self, layout, keep, on_symbol) -> None:
        self.layout = layout
        self.keep = keep
        self.on_symbol = on_symbol
        self.lock = threading.Lock()
        self.pending: dict[str, dict[str, _StreamIO]] = {}
        self.done: dict[str, set[str]] = {}
        self.max_pending = 0
        self.truncated_files = 0

    def _fire(self, symbol: str, base: str) -> None:
        ready = None
        with self.lock:
            slot = self.pending.get(symbol)
            if slot is None:
                return
            self.done.setdefault(symbol, set()).add(base)
            if self.done[symbol] >= set(self.layout.get(symbol, {})):
                ready = self.pending.pop(symbol)
                self.done.pop(symbol, None)
        if ready is not None:
            exp = self.layout.get(symbol, {})
            bad = sum(1 for b, io in ready.items() if io.size() != exp.get(b, io.size()))
            if bad:
                with self.lock:
                    self.truncated_files += bad
            o, t = ready.get(ORDER_FILE), ready.get(TRADE_FILE)
            self.on_symbol(symbol, o.value() if o else b"", t.value() if t else b"")

    def create(self, filename: str, mode: str = "wb"):
        got = entry_parts(filename)
        if got is None:
            return NullIO()
        symbol, base = got
        if base not in (ORDER_FILE, TRADE_FILE) or not self.keep(symbol):
            return NullIO()
        # 归档里只有逐笔成交、没有逐笔委托的标的 (2021-07-23 前的全部沪市) 不进口径:
        # 它们不是解析失败, 是数据源本来就没发布委托流, 计入 errors 会误触产出下限守卫
        if ORDER_FILE not in self.layout.get(symbol, {}):
            return NullIO()
        expect = self.layout.get(symbol, {}).get(base, 0)
        io = _StreamIO(expect, lambda: self._fire(symbol, base))
        with self.lock:
            self.pending.setdefault(symbol, {})[base] = io
            self.max_pending = max(self.max_pending, len(self.pending))
        if expect == 0:
            io.close()
        return io

    def finish(self) -> None:
        with self.lock:
            left, self.pending, self.done = self.pending, {}, {}
        for symbol, slot in left.items():
            if ORDER_FILE in slot:
                o, t = slot.get(ORDER_FILE), slot.get(TRADE_FILE)
                self.on_symbol(symbol, o.value(), t.value() if t else b"")


def entry_parts(filename: str) -> tuple[str, str] | None:
    """归档条目名 → (标的代码, 文件名); 不是标的文件则返回 None。

    常规导出是 ``<日期>/<标的>/<文件>.csv``; 个别交易日 (已知 2024-11-27) 少了
    顶层日期目录, 直接是 ``<标的>/<文件>.csv``。两种都认 —— 缺前缀那天原先会
    被整天判空 (layout 空 → 无批次 → 撤单对 0), 属静默丢日。
    """
    parts = filename.split("/")
    if len(parts) == 3:
        return parts[1], parts[2]
    if len(parts) == 2:
        return parts[0], parts[1]
    return None


def archive_folders(archive: Path) -> int:
    """归档的压缩块 (folder) 数 —— 决定走流式还是分批。"""
    with py7zr.SevenZipFile(archive, "r") as z:
        return len({e.compressed for e in z.list() if e.compressed})


# folder 数不超过此值走流式, 超过走分批。实测: 13 块的 2022-01-04 分批 116s vs 流式 152s
# (8 个 worker 并行抵消了重复解压); 但 2 块的 2020 归档若分批, 每批都要从块头重解
# 7 GB, 50 批就是几百 GB 解压量 —— 所以 2020 (2 块) / 2021 (8 块) 必须流式。
STREAM_MAX_FOLDERS = 10


def archive_layout(archive: Path) -> tuple[dict[str, dict[str, int]], str]:
    """读归档清单: 每个标的有哪些逐笔文件、各多大 (未压缩字节), 外加条目前缀。

    只碰 7z 尾部头信息, 不触发解压, 实测 0.2 s。前缀是定向解压拼 target 路径
    用的 —— 常规归档为 ``"<日期>/"``, 缺日期目录的那类归档为空串。
    """
    layout: dict[str, dict[str, int]] = {}
    prefix = ""
    with py7zr.SevenZipFile(archive, "r") as z:
        for e in z.list():
            if e.is_directory:
                continue
            got = entry_parts(e.filename)
            if got is None or got[1] not in (ORDER_FILE, TRADE_FILE):
                continue
            if not prefix and e.filename.count("/") == 2:
                prefix = e.filename.split("/")[0] + "/"
            layout.setdefault(got[0], {})[got[1]] = e.uncompressed or 0
    return layout, prefix


def make_batches(layout: dict[str, dict[str, int]], keep, target_bytes: int
                 ) -> list[list[str]]:
    """按解压体量把标的切成批, 每批内标的保持代码序 (便于产出按标的成块)。"""
    syms = sorted(s for s in layout if keep(s) and ORDER_FILE in layout[s])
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


def _process_symbol(raw_name: str, date: str, order_raw: bytes, trade_raw: bytes,
                    full_orders: bool = False):
    """一个标的: 事件归一 + 盘口重建, 返回 (symbol, cols, daily_row, tot, err, prefix_key)。

    批处理与流式两条路径共用, 保证两种归档形态产出逐笔一致。
    """
    symbol = normalize_symbol(raw_name)
    try:
        ev = E.build(symbol, order_raw, trade_raw, exchange=exchange_of(raw_name),
                     with_trade_refs=full_orders)
        if len(ev) == 0:
            return symbol, None, None, None, {"empty": 1}, None
        cp = B.replay(ev, full_orders=full_orders)
        cp.daily["exchange"] = ev.exchange
    except Exception as exc:                              # noqa: BLE001
        return symbol, None, None, None, {"error": f"{type(exc).__name__}: {exc}"}, None
    ex = cp.daily.get("exchange", symbol[-2:])
    key = f"{symbol[:3]}.{ex}:{classify(symbol)}"
    tot = {k: cp.daily.get(k, 0) for k in _TOT_KEYS}
    arrays = (_order_arrays if full_orders else _pair_arrays)(date, symbol, ex, cp)
    return symbol, arrays, _daily_row(date, symbol, ex, cp), tot, None, key


def _pack(cols: dict[str, list]) -> dict:
    packed = {k: (np.concatenate(v) if v else np.empty(0, _COL_DTYPE[k]))
              for k, v in cols.items() if k in _COL_DTYPE}
    # 用 chain 而不是 sum(..., []) —— 后者对 N 个列表是 O(N^2) 拷贝
    packed["_str"] = {k: list(chain.from_iterable(cols[k])) for k in _STR_COLS}
    return packed


def _work_batch(args):
    """worker (分批模式): 对**本地**归档定向解压一批标的, 逐个处理。

    返回紧凑结果 (列数组 + 日频行 + 统计), 不把原始 CSV 送回主进程。
    """
    archive, date, symbols, prefix, full_orders = args
    want = set(symbols)
    targets = [f"{prefix}{s}/{f}" for s in symbols for f in (ORDER_FILE, TRADE_FILE)]
    factory = _BatchFactory(want)
    with py7zr.SevenZipFile(archive, "r") as z:
        z.extract(targets=targets, factory=factory)

    _names = (W.ORDER_SCHEMA if full_orders else W.PAIR_SCHEMA).names
    cols: dict[str, list] = {k: [] for k in _names}
    daily_rows: list[dict] = []
    errors: dict[str, dict] = {}
    prefix_hits: dict[str, int] = {}
    tot = {k: 0 for k in _TOT_KEYS}
    for raw_name in symbols:
        slot = factory.got.get(raw_name)
        if not slot or ORDER_FILE not in slot:
            errors[raw_name] = {"missing": "order_file"}
            continue
        symbol, pc_, drow, ptot, err, key = _process_symbol(
            raw_name, date, slot[ORDER_FILE].value(),
            slot[TRADE_FILE].value() if TRADE_FILE in slot else b"", full_orders)
        if err:
            errors[symbol] = err
            continue
        prefix_hits[key] = prefix_hits.get(key, 0) + 1
        for k, v in pc_.items():
            cols[k].append(v)
        daily_rows.append(drow)
        for k in tot:
            tot[k] += ptot.get(k, 0)
    return _pack(cols), daily_rows, tot, errors, prefix_hits


def _work_symbol(args):
    """worker (流式模式): 一个标的的字节已由主进程解压好, 这里只做解析。"""
    raw_name, date, order_raw, trade_raw, full_orders = args
    symbol, pc_, drow, ptot, err, key = _process_symbol(raw_name, date, order_raw,
                                                        trade_raw, full_orders)
    if err:
        return symbol, None, None, None, err, None
    return symbol, pc_, drow, ptot, None, key


_TOT_KEYS = ("orders", "cancels", "trades", "matched", "cancel_unmatched",
             "level_underflow", "seq_time_inversions", "same_ms_cross_table",
             "auction_uncross_trades", "stale_levels_evicted", "order_qty",
             "cancel_qty", "trade_qty", "status_rows", "trade_code_unknown",
             "cancel_ref_both", "cancel_ref_none", "seq_fallback_time",
             "coerced_columns", "coerced_rowwise")


class DayRejected(RuntimeError):
    """当日产出未过合理性下限 —— 判失败而不是落一个空/残缺文件。"""

_STR_COLS = ("date", "symbol", "exchange", "order_type")
_COL_DTYPE = {
    "order_id": np.int64, "direction": np.int8, "order_time_ms": np.int64,
    "cancel_time_ms": np.int64, "order_price": np.int64,
    "order_quantity": np.int64, "quantity": np.int64,
    "orderbook_distance_at_order": np.int32,
    "orderbook_distance_at_cancel": np.int32,
    # 订单对专有
    "filled_quantity": np.int64, "filled_amount": np.int64, "fill_count": np.int32,
    "first_fill_time_ms": np.int64, "last_fill_time_ms": np.int64,
    "immediate_filled_quantity": np.int64, "ref_price_at_order": np.int64,
    "cancel_quantity": np.int64,
}

# 两个 schema 的**每个非字符串列**都必须在 _COL_DTYPE 里, 否则 `_pack` 会静默把它
# 过滤掉, 直到 `_batch_table` 才炸 KeyError。加 schema 列时忘了加 dtype 是必然发生的,
# 让它在 import 期就失败, 而不是跑完一整天解压再失败。
for _s in (W.PAIR_SCHEMA, W.ORDER_SCHEMA):
    _missing = [n for n in _s.names if n not in _STR_COLS and n not in _COL_DTYPE]
    assert not _missing, f"_COL_DTYPE 缺列: {_missing}"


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


def _order_arrays(date: str, symbol: str, ex: str, op) -> dict:
    """一个标的的**订单对**转成列数组, 行内按 order_id 排序 (同撤单对, 压缩率更优)。

    纯派生列一律不落: 存活时长 / 委托金额 / 撤单金额 / 均价 / 是否被撤 / 激进度,
    以及原单量 (深=order_quantity, 沪=order_quantity+immediate) —— 见 ORDER_PAIR_DESIGN.md。
    """
    n = len(op)
    o = np.argsort(op.order_id, kind="stable")
    return {
        "date": [date] * n,
        "symbol": [symbol] * n,
        "exchange": [ex] * n,
        "order_type": op.otype[o].tolist(),
        "order_id": op.order_id[o],
        "direction": op.side[o],
        "order_time_ms": op.order_time_ms[o],
        "order_price": op.order_price[o],
        "order_quantity": op.order_qty[o],
        "filled_quantity": op.filled_qty[o],
        "filled_amount": op.filled_amount[o],
        "fill_count": op.fill_count[o],
        "first_fill_time_ms": op.first_fill_ms[o],
        "last_fill_time_ms": op.last_fill_ms[o],
        "immediate_filled_quantity": op.immediate_qty[o],
        "cancel_time_ms": op.cancel_time_ms[o],
        "cancel_quantity": op.cancel_qty[o],
        "orderbook_distance_at_order": op.dist_at_order[o],
        "orderbook_distance_at_cancel": op.dist_at_cancel[o],
        "ref_price_at_order": op.ref_price_at_order[o],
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


def _batch_table(packed: dict, full_orders: bool = False) -> pa.Table:
    """把 worker 返回的列数组拼成 arrow Table (按目标 schema 列序)。"""
    schema = W.ORDER_SCHEMA if full_orders else W.PAIR_SCHEMA
    strs = packed.pop("_str")
    arrays = []
    for name in schema.names:
        typ = schema.field(name).type
        src = strs[name] if name in strs else packed[name]
        arrays.append(pa.array(src, typ))
    return pa.Table.from_arrays(arrays, schema=schema)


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
              keep_local: bool = False, full_orders: bool = False) -> dict:
    """加工一个交易日, 返回质检字典。

    ``local_archive`` 已由预取线程拷好时直接复用, 否则现拷。
    ``full_orders=True`` 产出**订单对** (每笔委托一行) 而非撤单对, 落另一个数据集;
    撤单对是它筛 ``cancel_quantity>0`` 的子集, 两者逐行一致 (见 ORDER_PAIR_DESIGN.md)。
    """
    t0 = time.time()
    keep = make_filter(universe)
    local_dir = local_dir or (Path.cwd() / ".data" / "tmp" / "l2_archive")

    t_fetch = time.time()
    la = local_archive if (local_archive and local_archive.exists()) \
        else fetch_archive(archive, local_dir)
    fetch_s = time.time() - t_fetch

    layout, entry_prefix = archive_layout(la)
    n_folders = archive_folders(la)
    stream = n_folders <= STREAM_MAX_FOLDERS
    batches = [] if stream else make_batches(layout, keep, BATCH_BYTES)
    n_kept = (sum(1 for sym in layout if keep(sym) and ORDER_FILE in layout[sym])
              if stream else sum(len(b) for b in batches))
    n_no_order_file = sum(1 for sym in layout if keep(sym) and ORDER_FILE not in layout[sym])

    pair_path = None
    writer = None
    daily_rows: list[dict] = []
    errors: dict = {}
    prefix_hits: dict[str, int] = {}
    tot = {k: 0 for k in _TOT_KEYS}
    per_ex = {"SZ": {k: 0 for k in _TOT_KEYS}, "SH": {k: 0 for k in _TOT_KEYS}}
    n_rows = 0
    max_pending = 0
    truncated = 0
    ctx = mp.get_context("spawn")

    def _absorb(packed, drows, btot, berr, bhits):
        nonlocal writer, pair_path, n_rows
        tbl = _batch_table(packed, full_orders)
        if not dry_run and tbl.num_rows:
            if writer is None:
                pair_path, writer = (W.open_order_writer if full_orders
                                     else W.open_pair_writer)(raw_ugreen, date)
            writer.write_table(tbl)
        n_rows += tbl.num_rows
        daily_rows.extend(drows)
        errors.update(berr)
        for k, v in bhits.items():
            prefix_hits[k] = prefix_hits.get(k, 0) + v
        for k in tot:
            tot[k] += btot.get(k, 0)

    try:
        with cf.ProcessPoolExecutor(max_workers=workers, mp_context=ctx) as ex_pool:
            if not stream:
                # 分批模式: 滑动窗口提交, 已完成未消费的结果最多积压 workers*2 批
                window = max(workers * 2, 4)
                futs: list = []
                nxt = 0
                for i in range(len(batches)):
                    while nxt < len(batches) and len(futs) - i < window:
                        futs.append(ex_pool.submit(_work_batch, (str(la), date, batches[nxt],
                                                            entry_prefix, full_orders)))
                        nxt += 1
                    _absorb(*futs[i].result(timeout=BATCH_TIMEOUT))
                    futs[i] = None
            else:
                # 流式模式: 主进程顺序解压本地归档, 每收齐一个标的派发一个 worker;
                # 结果按派发序消费, 每攒 STREAM_FLUSH 个标的写一个 row group
                sem = threading.Semaphore(workers * 2)
                futs_q: list = []
                qlock = threading.Lock()

                def dispatch(symbol, order_raw, trade_raw):
                    sem.acquire()
                    f = ex_pool.submit(_work_symbol,
                                       (symbol, date, order_raw, trade_raw, full_orders))
                    f.add_done_callback(lambda _f: sem.release())
                    with qlock:
                        futs_q.append(f)

                factory = _StreamFactory(layout, keep, dispatch)
                with py7zr.SevenZipFile(la, "r") as z:
                    z.extract(factory=factory)
                factory.finish()
                max_pending, truncated = factory.max_pending, factory.truncated_files

                _names = (W.ORDER_SCHEMA if full_orders else W.PAIR_SCHEMA).names
                cols: dict[str, list] = {k: [] for k in _names}
                buf_rows: list[dict] = []
                buf_tot = {k: 0 for k in _TOT_KEYS}
                buf_hits: dict[str, int] = {}
                buf_err: dict = {}
                n_buf = 0
                for f in futs_q:
                    symbol, pc_, drow, ptot, err, key = f.result(timeout=BATCH_TIMEOUT)
                    if err:
                        buf_err[symbol] = err
                        continue
                    buf_hits[key] = buf_hits.get(key, 0) + 1
                    for k, v in pc_.items():
                        cols[k].append(v)
                    buf_rows.append(drow)
                    for k in buf_tot:
                        buf_tot[k] += ptot.get(k, 0)
                    n_buf += 1
                    if n_buf >= STREAM_FLUSH:
                        _absorb(_pack(cols), buf_rows, buf_tot, buf_err, buf_hits)
                        cols = {k: [] for k in _names}
                        buf_rows, buf_tot, buf_hits, buf_err, n_buf = [], {k: 0 for k in _TOT_KEYS}, {}, {}, 0
                if n_buf or buf_err:
                    _absorb(_pack(cols), buf_rows, buf_tot, buf_err, buf_hits)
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

    # ── 产出合理性下限 ──────────────────────────────────────────────
    # 没有这道门时, 「归档换了导出格式导致全天解析失败」会以 status=ok 收场:
    # 实测 2025-03-07 的委托价格变成 '104700.00' 带小数, 6201 个标的全部解析失败,
    # 产出 0 行, 而跑批日志、qc、退出码全部显示正常, 只有事后比对日期集合才发现缺日。
    n_err = len(errors)
    err_ratio = n_err / n_kept if n_kept else 1.0
    kind = "订单对" if full_orders else "撤单对"
    if n_kept and (n_rows == 0 or err_ratio > 0.05):
        raise DayRejected(
            f"{date} 产出未过下限: {kind} {n_rows}, 解析失败标的 {n_err}/{n_kept} "
            f"({err_ratio:.1%}); 样本错误 {list(errors.items())[:2]}")

    # 订单对专有下限: 它按定义是撤单对的超集, 行数少于同日撤单对就是产出残缺。
    # 上面那道门只拦"0 行", 拦不住"少了一半标的" —— 而归档换格式恰恰是部分标的
    # 解析失败 (2025-03-07 全失败是运气好, 真正危险的是失败率卡在 5% 以下)。
    if full_orders and n_rows and not dry_run:
        import pyarrow.parquet as _pq
        _cp = raw_ugreen / W.DATASET_PAIR / f"{date}.parquet"
        if _cp.exists():
            n_cp = _pq.ParquetFile(_cp).metadata.num_rows
            if n_rows < n_cp:
                raise DayRejected(
                    f"{date} 订单对 {n_rows:,} 行 < 同日撤单对 {n_cp:,} 行; "
                    f"订单对须为撤单对超集, 产出残缺")

    daily_table = pa.Table.from_pylist(daily_rows, schema=W.DAILY_SCHEMA)
    unmatched = tot["cancel_unmatched"]
    denom = tot["cancels"] + unmatched
    ratio = (unmatched / denom) if denom else 0.0

    qc = {
        "date": date,
        "dataset": W.DATASET_ORDER if full_orders else W.DATASET_PAIR,
        "universe": universe,
        "symbols": len(daily_rows),
        "symbols_in_archive": len(layout),
        "symbols_in_universe": n_kept,
        "symbols_without_order_file": n_no_order_file,   # 2021-07-23 前的沪市标的落在这里
        "mode": "stream" if stream else "batch",
        "folders": n_folders,
        "batches": len(batches),
        "max_pending_symbols": max_pending,
        "truncated_files": truncated,
        ("order_pairs" if full_orders else "cancel_pairs"): n_rows,
        # 撤单配不到原委托 = 归档的逐笔委托流丢了记录 (源缺陷, 非加工问题)。
        # 实测 2022-01-06 下午丢了 13 段委托号, 全市场 4597 个标的同时受影响
        # (深市委托号是全交易所统一自增的, 丢一段即命中所有标的)。
        # 不剔除数据, 只在这里显式标出, 让下游能按天筛。
        "cancel_unmatched_ratio": round(ratio, 6),
        "error_symbols": len(errors),
        "error_ratio": round(len(errors) / n_kept, 6) if n_kept else None,
        "data_quality_warning": _warnings(ratio, tot, errors, n_kept),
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
        qc.update(W.finish_day(raw_ugreen, date, pair_path, daily_table, qc, full_orders))
    if not keep_local and la.parent == local_dir:
        la.unlink(missing_ok=True)
    return qc


def _warnings(ratio: float, tot: dict, errors: dict, n_kept: int) -> list[str] | None:
    """把各类需要下游知情的异常收成一个清单 (原来只有单值, 会互相盖掉)。"""
    w: list[str] = []
    if ratio > 0.001:
        w.append("order_stream_gap")            # 归档丢失成段委托记录 (源缺陷)
    if tot.get("seq_fallback_time"):
        w.append("seq_fallback_time")           # 深市成交编号不可用, 已退回按时间定序
    if tot.get("coerced_columns") or tot.get("coerced_rowwise"):
        w.append("coerced_numeric")             # 数值列有畸形写法, 已按回退规则解析
    if tot.get("trade_code_unknown"):
        w.append("trade_code_unknown")          # 成交代码出现表外取值
    if n_kept and len(errors) / n_kept > 0.001:
        w.append("symbol_parse_errors")
    return w or None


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
