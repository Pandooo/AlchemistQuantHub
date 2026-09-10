"""两所 level2 CSV → 统一事件模型。

## 为什么需要这一层

沪深两所把「撤单」放在**不同的文件**里, 字段名相同但语义不同, 直接按列名对齐会错:

| | 深交所 | 上交所 (2021-07-23 起才有逐笔委托) |
|---|---|---|
| 新增委托 | 逐笔委托 全部行 (委托类型 0 限价 / 1 市价 / U 本方最优) | 逐笔委托 委托类型 `A` |
| 撤单     | **逐笔成交** 成交代码 `C`, 由 叫卖序号/叫买序号 指向原委托 | **逐笔委托** 委托类型 `D`, 交易所委托号即原委托号 |
| 成交     | 逐笔成交 成交代码 `0` | 逐笔成交 (成交代码为空) |
| 委托覆盖 | **全量** — 含即时成交的主动单 (成交引用命中率 100%) | **只含进簿委托** — 即时全成交的主动单不出现 (主动方引用未命中 91.5%) |
| 事件定序 | 委托号与成交号**同属一条自增序列** (实测两表交集 0、按序号排序零时间逆序) | 两套独立序列, 只能按毫秒定序 |

覆盖范围的差异决定了成交如何扣减盘口量, 见 `book.py`:
深市按 `叫买/叫卖序号` 逐单归属扣量; 沪市主动单不在簿内, 只在**被动方**
(`BS标志` 的反向) 按成交价扣量。

## 统一事件模型

一个标的一天的事件按 `kind` 分三类, 已按撮合先后排好序:

- ``KIND_ADD``    新增委托入簿
- ``KIND_TRADE``  成交
- ``KIND_CANCEL`` 撤单

## 上交所同毫秒定序约定

沪市委托号与成交号不同源, 同一毫秒内跨表先后不可判定 (实测 10%–18% 事件落在
这种毫秒里)。约定按 **新增 → 成交 → 撤单** 处理: 前两条是因果必需 (被引用的委托
必须先存在), 撤单排最后可避免撤掉尚未扣减的量。落 qc.json 的 `same_ms_cross_table`。
"""

from __future__ import annotations

import io
from dataclasses import dataclass, field

import numpy as np
import pyarrow as pa
import pyarrow.compute as pac
import pyarrow.csv as pc

KIND_ADD = 0
KIND_TRADE = 1
KIND_CANCEL = 2

BUY, SELL = 1, -1

OTYPE_LIMIT_SZ = "0"
OTYPE_MARKET_SZ = "1"
OTYPE_BEST_OWN_SZ = "U"
OTYPE_ADD_SH = "A"
OTYPE_DEL_SH = "D"


class BadFile(Exception):
    """CSV 结构不符合预期; 当日该标的跳过并计入 qc。"""


def _read_csv(raw: bytes, need: dict[int, str]) -> dict[str, pa.Array]:
    """按列下标读 CSV。

    归档内同一份数据存在两种行尾: 2017–2023 每行带尾逗号 (多出一空列),
    2024 起无尾逗号。列数从表头实测, 不写死。
    """
    if not raw:
        return {}
    nl = raw.find(b"\n")
    if nl < 0:
        return {}
    ncol = raw.count(b",", 0, nl) + 1
    if ncol <= max(need):
        raise BadFile(f"列数 {ncol} 不足, 需要下标 {max(need)}")
    names = [f"c{i}" for i in range(ncol)]
    tbl = pc.read_csv(
        io.BytesIO(raw),
        read_options=pc.ReadOptions(column_names=names, skip_rows=1, block_size=1 << 24),
        parse_options=pc.ParseOptions(newlines_in_values=False),
        convert_options=pc.ConvertOptions(
            column_types={n: pa.string() for n in names},
            include_columns=[f"c{i}" for i in sorted(need)],
        ),
    )
    return {need[i]: tbl.column(f"c{i}") for i in need}


def _as_int(arr: pa.Array) -> np.ndarray:
    """字符串列转 int64; 空串转 0 (只出现在行尾补位列)。"""
    return pac.cast(pac.if_else(pac.equal(arr, ""), "0", arr),
                    pa.int64(), safe=False).to_numpy(zero_copy_only=False)


def _as_chr(arr: pa.Array) -> np.ndarray:
    """单字符列转定长 U1 数组。"""
    return arr.to_numpy(zero_copy_only=False).astype("U1")


def hhmmssmmm_to_ms(t: np.ndarray) -> np.ndarray:
    """`HHMMSSmmm` 整数 → 当日 00:00 起毫秒偏移。"""
    ms = t % 1000
    s = (t // 1000) % 100
    m = (t // 100_000) % 100
    h = t // 10_000_000
    return ((h * 3600 + m * 60 + s) * 1000 + ms).astype(np.int64)


@dataclass
class SymbolEvents:
    """一个标的一天的全部事件, 已按撮合先后排序。

    ``ref_buy`` / ``ref_sell`` 只在深市 TRADE 行有意义 (指向成交双方的委托号);
    沪市 TRADE 行的 ``side`` 存**被动方**方向, ref 两列恒为 0。
    """

    symbol: str
    exchange: str
    kind: np.ndarray          # int8
    time_ms: np.ndarray       # int64
    order_id: np.ndarray      # int64  ADD/CANCEL 的委托号; TRADE 为 0
    side: np.ndarray          # int8   ADD/CANCEL 方向; 沪市 TRADE 为被动方方向
    price: np.ndarray         # int64  0.0001 元
    qty: np.ndarray           # int64
    otype: np.ndarray         # U1     仅 ADD 有意义
    ref_buy: np.ndarray       # int64  深市 TRADE 的叫买序号
    ref_sell: np.ndarray      # int64  深市 TRADE 的叫卖序号
    stats: dict = field(default_factory=dict)

    def __len__(self) -> int:
        return int(self.kind.shape[0])


def _empty(symbol: str, exchange: str, stats: dict) -> SymbolEvents:
    z64 = np.empty(0, np.int64)
    return SymbolEvents(symbol, exchange, np.empty(0, np.int8), z64, z64,
                        np.empty(0, np.int8), z64, z64, np.empty(0, "U1"),
                        z64, z64, stats)


def build_sz(symbol: str, order_raw: bytes, trade_raw: bytes) -> SymbolEvents:
    """深市: 委托来自逐笔委托, 撤单与成交来自逐笔成交, 按统一自增序号定序。"""
    stats: dict = {"orders": 0, "trades": 0, "cancels": 0, "trade_code_unknown": 0,
                   "cancel_ref_both": 0, "cancel_ref_none": 0,
                   "seq_time_inversions": 0, "seq_collisions": 0}
    o = _read_csv(order_raw, {3: "t", 5: "oid", 6: "otype", 7: "code", 8: "px", 9: "qty"})
    t = _read_csv(trade_raw, {3: "t", 4: "seq", 5: "tcode", 8: "px", 9: "qty",
                              10: "sell_id", 11: "buy_id"})
    if not o:
        return _empty(symbol, "SZ", stats)

    o_t = hhmmssmmm_to_ms(_as_int(o["t"]))
    o_id = _as_int(o["oid"])
    o_ty = _as_chr(o["otype"])
    o_px = _as_int(o["px"])
    o_qy = _as_int(o["qty"])
    o_side = np.where(_as_chr(o["code"]) == "B", BUY, SELL).astype(np.int8)
    stats["orders"] = int(o_id.size)

    if t:
        t_t = hhmmssmmm_to_ms(_as_int(t["t"]))
        t_seq = _as_int(t["seq"])
        t_code = _as_chr(t["tcode"])
        t_px = _as_int(t["px"])
        t_qy = _as_int(t["qty"])
        sell_id = _as_int(t["sell_id"])
        buy_id = _as_int(t["buy_id"])
    else:
        t_t = t_seq = t_px = t_qy = sell_id = buy_id = np.empty(0, np.int64)
        t_code = np.empty(0, "U1")

    # 成交代码只认两个已知值: "C" 撤单 / "0" 成交。其余一律计入 trade_code_unknown
    # 并排除出事件流 —— 若某年归档换了撤单标识 (比如 D 或小写 c), "非 C 即成交"
    # 会把撤单当成交价 0 的成交, 触发陈旧价位清除把整个买盘删光, 而 cancels 与
    # cancel_unmatched 同时归零使告警失效, 跑完 299 天才可能发现深市撤单全丢。
    is_c = t_code == "C"
    is_f = t_code == "0"
    unknown = ~(is_c | is_f)
    stats["trade_code_unknown"] = int(unknown.sum())
    stats["trades"] = int(is_f.sum())
    stats["cancels"] = int(is_c.sum())

    # 撤单: 叫卖序号非零 → 撤的是卖单; 否则买单。
    # 两个序号同时非零或同时为零都是不该出现的形态, 各自计数 —— 否则它们会混进
    # cancel_unmatched, 与「归档丢失成段委托」这个真正的数据源缺陷无法区分。
    c_sell, c_buy = sell_id[is_c], buy_id[is_c]
    stats["cancel_ref_both"] = int(((c_sell != 0) & (c_buy != 0)).sum())
    stats["cancel_ref_none"] = int(((c_sell == 0) & (c_buy == 0)).sum())
    c_oid = np.where(c_sell != 0, c_sell, c_buy)
    c_side = np.where(c_sell != 0, SELL, BUY).astype(np.int8)

    n_add, n_trd, n_cnl = int(o_id.size), int(is_f.sum()), int(is_c.sum())
    zt8, zt64 = np.zeros(n_trd, np.int8), np.zeros(n_trd, np.int64)
    kind = np.concatenate([np.full(n_add, KIND_ADD, np.int8),
                           np.full(n_trd, KIND_TRADE, np.int8),
                           np.full(n_cnl, KIND_CANCEL, np.int8)])
    time_ms = np.concatenate([o_t, t_t[is_f], t_t[is_c]])
    oid = np.concatenate([o_id, zt64, c_oid])
    side = np.concatenate([o_side, zt8, c_side])
    price = np.concatenate([o_px, t_px[is_f], t_px[is_c]])
    qty = np.concatenate([o_qy, t_qy[is_f], t_qy[is_c]])
    otype = np.concatenate([o_ty, np.full(n_trd, "", "U1"), np.full(n_cnl, "", "U1")])
    ref_buy = np.concatenate([np.zeros(n_add, np.int64), buy_id[is_f],
                              np.zeros(n_cnl, np.int64)])
    ref_sell = np.concatenate([np.zeros(n_add, np.int64), sell_id[is_f],
                               np.zeros(n_cnl, np.int64)])
    # 定序键 = 交易所自增序列 (委托用交易所委托号, 成交/撤单用成交编号)
    seq = np.concatenate([o_id, t_seq[is_f], t_seq[is_c]])

    ix = np.lexsort((kind, seq))
    ev = SymbolEvents(symbol, "SZ", kind[ix], time_ms[ix], oid[ix], side[ix],
                      price[ix], qty[ix], otype[ix], ref_buy[ix], ref_sell[ix], stats)
    # 定序自检: 序号同源假设成立时, 按序号排完时间必须单调不减
    stats["seq_time_inversions"] = int((np.diff(ev.time_ms) < 0).sum())
    stats["seq_collisions"] = int(seq.size - np.unique(seq).size)
    return ev


def build_sh(symbol: str, order_raw: bytes, trade_raw: bytes) -> SymbolEvents:
    """沪市: 新增与撤单同在逐笔委托 (A/D), 成交单独一表, 按毫秒 + 类别定序。"""
    stats: dict = {"orders": 0, "trades": 0, "cancels": 0,
                   "status_rows": 0, "same_ms_cross_table": 0}
    o = _read_csv(order_raw, {3: "t", 5: "oid", 6: "otype", 7: "code", 8: "px", 9: "qty"})
    t = _read_csv(trade_raw, {3: "t", 7: "bs", 8: "px", 9: "qty"})
    if not o:
        return _empty(symbol, "SH", stats)

    o_t = hhmmssmmm_to_ms(_as_int(o["t"]))
    o_id = _as_int(o["oid"])
    o_ty = _as_chr(o["otype"])
    o_px = _as_int(o["px"])
    o_qy = _as_int(o["qty"])
    o_side = np.where(_as_chr(o["code"]) == "B", BUY, SELL).astype(np.int8)

    is_add = o_ty == OTYPE_ADD_SH
    is_del = o_ty == OTYPE_DEL_SH
    stats["orders"] = int(is_add.sum())
    stats["cancels"] = int(is_del.sum())
    stats["status_rows"] = int((~(is_add | is_del)).sum())

    if t:
        t_t = hhmmssmmm_to_ms(_as_int(t["t"]))
        t_px = _as_int(t["px"])
        t_qy = _as_int(t["qty"])
        # BS标志 = 主动方; 被动方是它的反向, 只有被动方在簿内
        t_passive = np.where(_as_chr(t["bs"]) == "B", SELL, BUY).astype(np.int8)
    else:
        t_t = t_px = t_qy = np.empty(0, np.int64)
        t_passive = np.empty(0, np.int8)
    stats["trades"] = int(t_t.size)

    n_add, n_trd, n_cnl = int(is_add.sum()), int(t_t.size), int(is_del.sum())
    kind = np.concatenate([np.full(n_add, KIND_ADD, np.int8),
                           np.full(n_trd, KIND_TRADE, np.int8),
                           np.full(n_cnl, KIND_CANCEL, np.int8)])
    time_ms = np.concatenate([o_t[is_add], t_t, o_t[is_del]])
    oid = np.concatenate([o_id[is_add], np.zeros(n_trd, np.int64), o_id[is_del]])
    side = np.concatenate([o_side[is_add], t_passive, o_side[is_del]])
    price = np.concatenate([o_px[is_add], t_px, o_px[is_del]])
    qty = np.concatenate([o_qy[is_add], t_qy, o_qy[is_del]])
    otype = np.concatenate([o_ty[is_add], np.full(n_trd, "", "U1"), o_ty[is_del]])
    zeros = np.zeros(n_add + n_trd + n_cnl, np.int64)
    # 文件内序作稳定次键, 保住同毫秒同表的原始先后
    within = np.concatenate([np.arange(n_add), np.arange(n_trd), np.arange(n_cnl)])

    ix = np.lexsort((within, kind, time_ms))
    ev = SymbolEvents(symbol, "SH", kind[ix], time_ms[ix], oid[ix], side[ix],
                      price[ix], qty[ix], otype[ix], zeros, zeros.copy(), stats)
    if n_trd and (n_add or n_cnl):
        stats["same_ms_cross_table"] = int(
            np.isin(t_t, np.unique(o_t[is_add | is_del])).sum())
    return ev


def detect_format(order_raw: bytes, probe_rows: int = 40) -> str:
    """从逐笔委托的「委托类型」值域判定原始格式: ``SZ`` / ``SH`` / ``""`` (无法判定)。

    归档的目录名与「万得代码」列把沪市 ETF、可转债一律标成 `.SZ`, 后缀不可信;
    但两所的委托类型值域互不重叠 (深市 `0/1/U`, 沪市 `A/D/S`), 用它判格式是可靠的。
    """
    lines = order_raw.split(b"\n", probe_rows + 1)[1:probe_rows + 1]
    seen: set[bytes] = set()
    for ln in lines:
        f = ln.split(b",")
        if len(f) > 6:
            seen.add(f[6])
    if seen & {b"A", b"D"}:
        return "SH"
    if seen & {b"0", b"1", b"U"}:
        return "SZ"
    return ""


def build(symbol: str, order_raw: bytes, trade_raw: bytes,
          exchange: str | None = None) -> SymbolEvents:
    """分派到对应交易所的归一逻辑。

    ``exchange`` 由调用方按**代码前缀**推定 (见 `universe.exchange_of`);
    这里再用实际数据格式复核一次, 两者冲突时以数据为准并记进 ``stats``。
    """
    detected = detect_format(order_raw)
    ex = exchange or symbol[-2:]
    mismatch = bool(detected) and detected != ex
    if mismatch:
        ex = detected
    if ex == "SZ":
        ev = build_sz(symbol, order_raw, trade_raw)
    elif ex == "SH":
        ev = build_sh(symbol, order_raw, trade_raw)
    else:
        raise BadFile(f"无法判定交易所: {symbol} (推定={exchange} 实测={detected})")
    if mismatch:
        ev.stats["exchange_mismatch"] = 1
    return ev
