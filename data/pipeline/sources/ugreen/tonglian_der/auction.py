"""开盘集合竞价虚拟撮合 → 09:15~09:25 每 3 秒的虚拟成交价 / 可成交量 / 买卖未成交量 (通联竞价表的原料)。

竞价委托 = 委托时刻 ∈ [09:15, 09:25) 的限价委托, 来源同订单簿 (成交配对首笔成交行 ∪ 撤单配对中从未成交的委托;
沪市排除已在成交配对出现的委托); 撤单在撤单时刻之后生效。已知盲区: 竞价期挂入、全天既未成交也未撤的委托不可见。
均衡价: 可成交量最大 → 未成交量 (|买 − 卖|) 最小 → 最接近前收 (沪深规则的简化)。
"""
from __future__ import annotations

from pathlib import Path

import duckdb
import numpy as np
from numba import njit

T0, T1 = 33300000, 33900000
SNAP = np.arange(T0, T1 + 1, 3000).astype(np.int64)   # 09:15:00 ~ 09:25:00, 201 个时点


def load(tp: Path, cp: Path, threads: int = 4, mem: str = "4GB"):
    con = duckdb.connect()
    con.execute(f"SET threads={threads}")
    con.execute(f"SET memory_limit='{mem}'")
    con.execute("SET enable_progress_bar=false")
    tmpdir = Path(tp).parent / f"duck_tmp_auc_{Path(tp).stem}"
    tmpdir.mkdir(parents=True, exist_ok=True)
    con.execute(f"SET temp_directory='{tmpdir}'")
    con.execute(f"""CREATE TEMP TABLE shf AS
        SELECT thscode, 1 side, buy_order_id oid FROM '{tp}' WHERE buy_fill_seq = 1 AND NOT buy_order_missing AND right(thscode, 2) = 'SH' AND buy_order_time_ms < {T1}
        UNION ALL SELECT thscode, -1, sell_order_id FROM '{tp}' WHERE sell_fill_seq = 1 AND NOT sell_order_missing AND right(thscode, 2) = 'SH' AND sell_order_time_ms < {T1}""")
    con.execute(f"""CREATE TEMP TABLE ao AS
        SELECT thscode, buy_order_time_ms ot, 1 side, CAST(round(least(buy_order_price, 1e7) * 100) AS BIGINT) tick, buy_order_quantity q, -1 AS ct
          FROM '{tp}' WHERE buy_fill_seq = 1 AND NOT buy_order_missing AND buy_order_price > 0 AND buy_order_time_ms >= {T0} AND buy_order_time_ms < {T1}
        UNION ALL SELECT thscode, sell_order_time_ms, -1, CAST(round(least(sell_order_price, 1e7) * 100) AS BIGINT), sell_order_quantity, -1
          FROM '{tp}' WHERE sell_fill_seq = 1 AND NOT sell_order_missing AND sell_order_price > 0 AND sell_order_time_ms >= {T0} AND sell_order_time_ms < {T1}
        UNION ALL SELECT c.thscode, c.order_time_ms, c.direction, CAST(round(least(c.order_price, 1e7) * 100) AS BIGINT), c.order_quantity, c.cancel_time_ms
          FROM '{cp}' c ANTI JOIN shf ON c.thscode = shf.thscode AND c.direction = shf.side AND c.order_id = shf.oid
          WHERE c.cancel_quantity = c.order_quantity AND c.order_price > 0 AND c.order_time_ms >= {T0} AND c.order_time_ms < {T1}""")
    con.execute("CREATE TEMP TABLE sym AS SELECT thscode, CAST(row_number() OVER (ORDER BY thscode) - 1 AS INTEGER) sid FROM (SELECT DISTINCT thscode FROM ao)")
    ev = con.execute("SELECT sid, ot, side, tick, q, ct FROM ao JOIN sym USING (thscode) ORDER BY sid, ot").fetchnumpy()
    syms = con.execute("SELECT thscode FROM sym ORDER BY sid").fetchnumpy()["thscode"]
    con.close()
    import shutil

    shutil.rmtree(tmpdir, ignore_errors=True)
    return np.asarray(syms), ev


@njit(cache=True)
def _match(bounds, ot, side, tick, q, ct, prev_tick, snap, out_p, out_v, out_db, out_ds):
    nsym = bounds.shape[0] - 1
    ns = snap.shape[0]
    for s in range(nsym):
        a, b = bounds[s], bounds[s + 1]
        if b <= a:
            continue
        lo = tick[a]
        hi = tick[a]
        for i in range(a, b):
            if tick[i] < lo:
                lo = tick[i]
            if tick[i] > hi:
                hi = tick[i]
        W = hi - lo + 1
        if W > 100000:
            continue
        for j in range(ns):
            t = snap[j]
            buy = np.zeros(W, np.int64)
            sell = np.zeros(W, np.int64)
            for i in range(a, b):
                if ot[i] > t:
                    break
                if ct[i] >= 0 and ct[i] <= t:
                    continue
                k = tick[i] - lo
                if side[i] == 1:
                    buy[k] += q[i]
                else:
                    sell[k] += q[i]
            # D(p) = Σ 买价 ≥ p; S(p) = Σ 卖价 ≤ p
            D = np.zeros(W, np.int64)
            S = np.zeros(W, np.int64)
            acc = 0
            for k in range(W - 1, -1, -1):
                acc += buy[k]
                D[k] = acc
            acc = 0
            for k in range(W):
                acc += sell[k]
                S[k] = acc
            bestv = 0
            bestk = -1
            bestimb = 0
            bestd = 0
            for k in range(W):
                v = D[k] if D[k] < S[k] else S[k]
                if v <= 0:
                    continue
                imb = abs(D[k] - S[k])
                dist = abs(k + lo - prev_tick[s])
                if v > bestv or (v == bestv and (imb < bestimb or (imb == bestimb and dist < bestd))):
                    bestv, bestk, bestimb, bestd = v, k, imb, dist
            if bestk >= 0:
                out_p[s, j] = (bestk + lo) / 100.0
                out_v[s, j] = bestv
                out_db[s, j] = D[bestk] - bestv
                out_ds[s, j] = S[bestk] - bestv


def run(tp: Path, cp: Path, prev_close: dict) -> dict:
    syms, ev = load(tp, cp)
    n = len(syms)
    sid = ev["sid"].astype(np.int64)
    bounds = np.searchsorted(sid, np.arange(n + 1))
    prev = np.array([round(prev_close.get(s, np.nan) * 100) if np.isfinite(prev_close.get(s, np.nan)) else -1 for s in syms], np.int64)
    out = {k: np.full((n, len(SNAP)), np.nan) for k in ("p", "v", "db", "ds")}
    i64 = lambda a: np.ascontiguousarray(a, dtype=np.int64)
    _match(bounds, i64(ev["ot"]), i64(ev["side"]), i64(ev["tick"]), i64(ev["q"]), i64(ev["ct"]), prev, SNAP,
           out["p"], out["v"], out["db"], out["ds"])
    out["symbols"] = syms
    out["snap_ms"] = SNAP
    return out
