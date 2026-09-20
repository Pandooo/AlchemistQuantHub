"""盘口重建质量校验 — 用同一归档里的十档行情快照当真值。

`行情.csv` 是交易所下发的快照 (连续竞价段约 3 秒一帧, 含十档量价), 与逐笔流同源同档,
是现成的真值。校验逐帧比较重建出的最优买/卖价与快照的 `申买价1`/`申卖价1`。

只在连续竞价段比 (09:30–14:50): 集合竞价期间盘口按定义是倒挂的, 快照的买一卖一也不是
连续竞价语义, 两者不可比。

按逐笔委托文件大小分层抽样, 覆盖从最活跃到最清淡的标的 —— 只验龙头股会漏掉
流动性差的标的上的问题。

## 必须做时移扫描

**快照的时间戳普遍领先其内容约 1–1.5 秒**, 且各标的不一致。不校正就会把时点误差
误判成盘口算错: 300760.SZ (345 元高价股) 零时移只有 50.5%, 前移 1.5 秒即达 99.0%;
300618.SZ 73.8% → 98.9%。价格越高、成交越活跃的标的受影响越大 (同样时长内跳的价位更多)。

故每只标的都扫一遍时移取最优, 同时报告零时移与最优时移两个口径:
**最优时移下的命中率才是盘口质量**, 零时移与最优时移的差值是快照对齐误差。
"""

from __future__ import annotations

import tempfile
from pathlib import Path

import numpy as np
import py7zr

from . import book as B
from .daily import archive_layout, entry_parts
from . import events as E
from .events import _as_int, _read_csv, hhmmssmmm_to_ms
from .universe import exchange_of, make_filter, normalize_symbol

QUOTE_FILE = "行情.csv"
CONT_START, CONT_END = 34_200_000, 53_400_000     # 09:30:00 ~ 14:50:00

# 行情.csv 列下标: 时间 / 申卖价1 / 申买价1
Q_TIME, Q_ASK1, Q_BID1 = 3, 17, 37

# 探针时移扫描范围 (毫秒)。**必须双向且留够余量** —— 快照与逐笔流的相对时序会随年份反向:
# 2022 年最优时移中位 −1500 ms (快照领先), 2026 年变成 +500 ms 以上 (快照滞后)。
# 若扫描范围把最优点卡在边界上, 报出来的命中率就是被低估的。
SHIFTS = (-3000, -2500, -2000, -1500, -1000, -500, 0, 500, 1000, 1500, 2000, 2500, 3000)


def sample_symbols(archive: Path, n: int, universe: str) -> list[str]:
    """按逐笔委托文件大小分层抽 n 个标的 (覆盖活跃到清淡)。"""
    keep = make_filter(universe)
    sizes: dict[str, int] = {}
    prefix = ""
    with py7zr.SevenZipFile(archive, "r") as z:
        for e in z.list():
            if e.is_directory:
                continue
            got = entry_parts(e.filename)
            if got and got[1] == E_ORDER and keep(got[0]):
                sizes[got[0]] = e.uncompressed or 0
                if not prefix and e.filename.count("/") == 2:
                    prefix = e.filename.split("/")[0] + "/"
    if not sizes:
        return []
    ranked = [s for s, _ in sorted(sizes.items(), key=lambda kv: -kv[1])]
    idx = np.linspace(0, len(ranked) - 1, min(n, len(ranked))).astype(int)
    return [ranked[i] for i in dict.fromkeys(idx.tolist())]


E_ORDER = "逐笔委托.csv"
E_TRADE = "逐笔成交.csv"


def verify_symbols(archive: Path, date: str, symbols: list[str]) -> list[dict]:
    """抽取样本标的的三个文件, 重建盘口并与快照逐帧比对。"""
    prefix = archive_layout(archive)[1]
    targets = [f"{prefix}{s}/{f}" for s in symbols for f in (E_ORDER, E_TRADE, QUOTE_FILE)]
    rows: list[dict] = []
    with tempfile.TemporaryDirectory() as td:
        out = Path(td)
        with py7zr.SevenZipFile(archive, "r") as z:
            z.extract(path=str(out), targets=targets)
        for raw_name in symbols:
            d = out / date / raw_name
            fo, ft, fq = d / E_ORDER, d / E_TRADE, d / QUOTE_FILE
            if not fo.exists() or not fq.exists():
                continue
            symbol = normalize_symbol(raw_name)
            ev = E.build(symbol, fo.read_bytes(),
                         ft.read_bytes() if ft.exists() else b"",
                         exchange=exchange_of(raw_name))
            q = _read_csv(fq.read_bytes(), {Q_TIME: "t", Q_ASK1: "a", Q_BID1: "b"})
            if not q:
                continue
            qt = hhmmssmmm_to_ms(_as_int(q["t"]))
            qb, qa = _as_int(q["b"]), _as_int(q["a"])
            sel = (qt >= CONT_START) & (qt <= CONT_END) & (qb > 0) & (qa > 0)
            if sel.sum() < 30:
                continue
            base = qt[sel]
            sb, sa = qb[sel], qa[sel]
            best = None
            zero = None      # 某标的在 shift=0 这轮被跳过时不能沿用上一只的值
            for shift in SHIFTS:
                _cp, pb = B.replay(ev, probe_ms=base + shift)
                mb, ma = pb[:, 0], pb[:, 1]
                ok = (mb > 0) & (ma > 0)
                if ok.sum() < 30:
                    continue
                r = {
                    "shift_ms": shift,
                    "snapshots": int(ok.sum()),
                    "bid_exact": float(np.mean(mb[ok] == sb[ok])),
                    "ask_exact": float(np.mean(ma[ok] == sa[ok])),
                    "bid_within_tick": float(np.mean(np.abs(mb[ok] - sb[ok]) <= 100)),
                    "ask_within_tick": float(np.mean(np.abs(ma[ok] - sa[ok]) <= 100)),
                }
                if shift == 0:
                    zero = r
                if best is None or r["bid_exact"] + r["ask_exact"] > best["bid_exact"] + best["ask_exact"]:
                    best = r
            if best is None or zero is None:
                continue
            rows.append({
                "symbol": symbol,
                "exchange": ev.exchange,
                "orders": ev.stats.get("orders", 0),
                "snapshots": best["snapshots"],
                "best_shift_ms": best["shift_ms"],
                "bid_exact": best["bid_exact"],
                "ask_exact": best["ask_exact"],
                "bid_within_tick": best["bid_within_tick"],
                "ask_within_tick": best["ask_within_tick"],
                "bid_exact_noshift": zero["bid_exact"],
                "ask_exact_noshift": zero["ask_exact"],
            })
    return rows


def summarize(rows: list[dict]) -> dict:
    """按交易所汇总, 并列出最差的几只。"""
    out: dict = {"symbols_verified": len(rows)}
    for ex in ("SZ", "SH"):
        sub = [r for r in rows if r["exchange"] == ex]
        if not sub:
            continue
        w = np.array([r["snapshots"] for r in sub], float)
        out[ex] = {
            "symbols": len(sub),
            "snapshots": int(w.sum()),
            "bid_exact_weighted": round(float(np.average([r["bid_exact"] for r in sub], weights=w)), 4),
            "ask_exact_weighted": round(float(np.average([r["ask_exact"] for r in sub], weights=w)), 4),
            "bid_within_tick_weighted": round(float(np.average([r["bid_within_tick"] for r in sub], weights=w)), 4),
            "ask_within_tick_weighted": round(float(np.average([r["ask_within_tick"] for r in sub], weights=w)), 4),
            "bid_exact_min": round(min(r["bid_exact"] for r in sub), 4),
            "bid_exact_weighted_noshift": round(float(np.average(
                [r["bid_exact_noshift"] for r in sub], weights=w)), 4),
                "median_best_shift_ms": int(np.median([r["best_shift_ms"] for r in sub])),
            "at_shift_boundary": int(sum(1 for r in sub
                                         if abs(r["best_shift_ms"]) == max(abs(x) for x in SHIFTS))),
        }
    worst = sorted(rows, key=lambda r: min(r["bid_exact"], r["ask_exact"]))[:5]
    out["worst"] = [{k: (round(v, 4) if isinstance(v, float) else v)
                     for k, v in r.items()} for r in worst]
    return out
