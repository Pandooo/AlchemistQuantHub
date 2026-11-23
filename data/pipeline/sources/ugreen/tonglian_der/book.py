"""逐笔委托重建订单簿 → 3 秒快照 (通联快照类 DER 的原料; 用户 2026-11-22 裁定 AQH 自建)。

只维护各价位挂单总量 (不跟踪单笔委托): 挂单 +委托量, 成交按买卖两侧委托价各 −成交量, 撤单按委托价 −撤单量。
三路事件 (挂单 / 成交 / 撤单) 各自按 (标的, 时刻) 排序后在 numba 内归并, 同一毫秒 挂单 → 成交 → 撤单。
挂单来源 = 成交配对中每笔委托的首笔成交行 (一笔委托一行, 带委托价量时刻) ∪ 撤单配对中从未成交的委托 (撤单量 = 委托量)。

口径与已知盲区:
- 只进限价委托 (深市市价 / 本方最优不进簿, 其成交也不扣)
- 沪市委托量是进簿量 (已扣掉立即成交部分): 成交时刻 ≤ 委托时刻的那部分成交不再扣
- 全天既未成交也未撤的委托不可见 (收盘仍挂着), 深度偏少; 沪市 2021-07-23 前无委托流, 无法重建
快照: 09:30:00 起每 3 秒至 11:30:00, 13:00:00 ~ 14:57:00; 买卖各 NLEV 档价格与挂单量 + 最新成交价 + 累计成交量额。
"""
from __future__ import annotations

from pathlib import Path

import duckdb
import numpy as np
from numba import njit

NLEV = 5
SNAP_MS = np.r_[np.arange(34200000, 41400001, 3000), np.arange(46800000, 53820001, 3000)].astype(np.int64)
NS = len(SNAP_MS)


def _connect(tp: Path, mem: str, threads: int):
    con = duckdb.connect()
    con.execute(f"SET threads={threads}")
    con.execute(f"SET memory_limit='{mem}'")
    con.execute("SET preserve_insertion_order=false")
    con.execute("SET enable_progress_bar=false")
    tmpdir = Path(tp).parent / f"duck_tmp_book_{Path(tp).stem}"
    tmpdir.mkdir(parents=True, exist_ok=True)
    con.execute(f"SET temp_directory='{tmpdir}'")
    return con, tmpdir


def stage_events(con, tp: Path, cp: Path) -> int:
    """在 DuckDB 里建三张精简事件表 (挂单 / 成交 / 撤单, 可溢写), 返回标的数。价格一律 BIGINT 分。"""
    con.execute(f"CREATE TEMP TABLE sym AS SELECT thscode, CAST(row_number() OVER (ORDER BY thscode) - 1 AS INTEGER) sid FROM (SELECT DISTINCT thscode FROM '{tp}' UNION SELECT DISTINCT thscode FROM '{cp}')")
    lim = "(ty = 'L' OR ty IS NULL)"
    # 沪市委托量是进簿量: 立即部分成交后剩余被撤的委托, 撤单量 = 委托量, 但它在成交配对里已有首笔成交行 —— 撤单侧要排除, 否则重复挂单
    con.execute(f"""CREATE TEMP TABLE shf AS
        SELECT thscode, 1 side, buy_order_id oid FROM '{tp}' WHERE buy_fill_seq = 1 AND NOT buy_order_missing AND right(thscode, 2) = 'SH'
        UNION ALL SELECT thscode, -1, sell_order_id FROM '{tp}' WHERE sell_fill_seq = 1 AND NOT sell_order_missing AND right(thscode, 2) = 'SH'""")
    px = lambda c: f"CAST(round(least({c}, 1e7) * 100) AS BIGINT)"
    con.execute(f"""CREATE TEMP TABLE ev_add AS
      SELECT sid, CAST(ot AS BIGINT) ot, CAST(side AS TINYINT) side, tick, CAST(oq AS BIGINT) oq FROM (
        SELECT thscode, buy_order_time_ms ot, 1 side, {px('buy_order_price')} tick, buy_order_quantity oq, buy_order_type ty
          FROM '{tp}' WHERE buy_fill_seq = 1 AND NOT buy_order_missing AND buy_order_price > 0
        UNION ALL SELECT thscode, sell_order_time_ms, -1, {px('sell_order_price')}, sell_order_quantity, sell_order_type
          FROM '{tp}' WHERE sell_fill_seq = 1 AND NOT sell_order_missing AND sell_order_price > 0
        UNION ALL SELECT c.thscode, c.order_time_ms, c.direction, {px('c.order_price')}, c.order_quantity, c.order_type
          FROM '{cp}' c ANTI JOIN shf ON c.thscode = shf.thscode AND c.direction = shf.side AND c.order_id = shf.oid
          WHERE c.cancel_quantity = c.order_quantity AND c.order_price > 0
      ) JOIN sym USING (thscode) WHERE {lim}""")
    con.execute("DROP TABLE shf")
    con.execute(f"""CREATE TEMP TABLE ev_fill AS
      SELECT sid, CAST(trade_time_ms AS BIGINT) ms, trade_seq seq, CAST(trade_quantity AS BIGINT) q, {px('trade_price')} px,
        CASE WHEN buy_order_missing OR buy_order_price <= 0 OR NOT (buy_order_type = 'L' OR buy_order_type IS NULL)
             THEN -1 ELSE {px('buy_order_price')} END btick,
        CASE WHEN sell_order_missing OR sell_order_price <= 0 OR NOT (sell_order_type = 'L' OR sell_order_type IS NULL)
             THEN -1 ELSE {px('sell_order_price')} END stick
      FROM '{tp}' JOIN sym USING (thscode) WHERE trade_quantity > 0 AND trade_price > 0""")
    con.execute(f"""CREATE TEMP TABLE ev_cxl AS
      SELECT sid, CAST(cancel_time_ms AS BIGINT) ms, CAST(direction AS TINYINT) side, {px('order_price')} tick, CAST(cancel_quantity AS BIGINT) q
      FROM '{cp}' JOIN sym USING (thscode) WHERE order_price > 0 AND (order_type = 'L' OR order_type IS NULL)""")
    return con.execute("SELECT count(*) FROM sym").fetchone()[0]


def fetch_chunk(con, a: int, b: int):
    w = f"sid >= {a} AND sid < {b}"
    adds = con.execute(f"SELECT sid, ot, side, tick, oq FROM ev_add WHERE {w} ORDER BY sid, ot").fetchnumpy()
    fills = con.execute(f"SELECT sid, ms, q, px, btick, stick FROM ev_fill WHERE {w} ORDER BY sid, ms, seq").fetchnumpy()
    cxl = con.execute(f"SELECT sid, ms, side, tick, q FROM ev_cxl WHERE {w} ORDER BY sid, ms").fetchnumpy()
    syms = con.execute(f"SELECT thscode FROM sym WHERE {w} ORDER BY sid").fetchnumpy()["thscode"]
    return np.asarray(syms), adds, fills, cxl


def _bounds(sid: np.ndarray, n: int) -> np.ndarray:
    return np.searchsorted(sid, np.arange(n + 1))


@njit(cache=True)
def _emit(s, j, bid, ask, base, bb, ba, W, L, nlev, last, cv, ca, out_bp, out_bq, out_ap, out_aq, out_last, out_cv, out_ca):
    c = 0
    p = bb
    while p >= 0 and c < nlev:
        if bid[base + p] > 0:
            out_bp[s, j, c] = (p + L) / 100.0
            out_bq[s, j, c] = bid[base + p]
            c += 1
        p -= 1
    c = 0
    p = ba
    while p < W and c < nlev:
        if ask[base + p] > 0:
            out_ap[s, j, c] = (p + L) / 100.0
            out_aq[s, j, c] = ask[base + p]
            c += 1
        p += 1
    out_last[s, j] = last
    out_cv[s, j] = cv
    out_ca[s, j] = ca


@njit(cache=True)
def _replay(ab, a_ms, a_side, a_tick, a_q, fb, f_ms, f_q, f_px, f_bt, f_st, cb, c_ms, c_side, c_tick, c_q,
            lo, hi, snap_ms, nlev, out_bp, out_bq, out_ap, out_aq, out_last, out_cv, out_ca):
    nsym = lo.shape[0]
    ns = snap_ms.shape[0]
    big = 1 << 62
    for s in range(nsym):
        L = lo[s]
        W = hi[s] - lo[s] + 1
        if W <= 0 or W > 200000:
            continue
        bid = np.zeros(W, np.int64)
        ask = np.zeros(W, np.int64)
        bb = -1
        ba = W
        last = np.nan
        cv = 0.0
        ca = 0.0
        ia, ea = ab[s], ab[s + 1]
        jf, ef = fb[s], fb[s + 1]
        kc, ec = cb[s], cb[s + 1]
        j = 0
        while True:
            ta = a_ms[ia] if ia < ea else big
            tf = f_ms[jf] if jf < ef else big
            tc = c_ms[kc] if kc < ec else big
            t = min(ta, tf, tc)
            while j < ns and snap_ms[j] < t:
                _emit(s, j, bid, ask, 0, bb, ba, W, L, nlev, last, cv, ca, out_bp, out_bq, out_ap, out_aq, out_last, out_cv, out_ca)
                j += 1
            if t == big:
                break
            if ta == t:
                tk = a_tick[ia] - L
                if 0 <= tk < W:
                    if a_side[ia] == 1:
                        bid[tk] += a_q[ia]
                        if tk > bb:
                            bb = tk
                    else:
                        ask[tk] += a_q[ia]
                        if tk < ba:
                            ba = tk
                ia += 1
            elif tf == t:
                last = f_px[jf] / 100.0
                cv += f_q[jf]
                ca += f_q[jf] * f_px[jf] / 100.0
                tk = f_bt[jf] - L
                if f_bt[jf] >= 0 and 0 <= tk < W:
                    bid[tk] -= f_q[jf]
                tk = f_st[jf] - L
                if f_st[jf] >= 0 and 0 <= tk < W:
                    ask[tk] -= f_q[jf]
                jf += 1
            else:
                tk = c_tick[kc] - L
                if 0 <= tk < W:
                    if c_side[kc] == 1:
                        bid[tk] -= c_q[kc]
                    else:
                        ask[tk] -= c_q[kc]
                kc += 1
            while bb >= 0 and bid[bb] <= 0:
                bb -= 1
            while ba < W and ask[ba] <= 0:
                ba += 1


def _replay_chunk(a: int, syms, adds, fills, cxl, nlev: int) -> dict:
    n = len(syms)
    loc = lambda arr: (arr["sid"].astype(np.int64) - a)
    lo = np.full(n, np.iinfo(np.int64).max, np.int64)
    hi = np.full(n, -1, np.int64)
    for arr, col in ((adds, "tick"), (fills, "px")):
        sid = loc(arr)
        if len(sid):
            np.minimum.at(lo, sid, arr[col].astype(np.int64))
            np.maximum.at(hi, sid, arr[col].astype(np.int64))
    lo = np.where(hi >= 0, lo, 0)
    shp = (n, NS, nlev)
    out = {k: np.full(shp, np.nan, np.float32) for k in ("bp", "ap")}
    out.update({k: np.zeros(shp, np.float32) for k in ("bq", "aq")})
    out.update({k: np.full((n, NS), np.nan, np.float64) for k in ("last", "cv", "ca")})
    i64 = lambda x: np.ascontiguousarray(x, dtype=np.int64)
    _replay(_bounds(loc(adds), n), i64(adds["ot"]), i64(adds["side"]), i64(adds["tick"]), i64(adds["oq"]),
            _bounds(loc(fills), n), i64(fills["ms"]), i64(fills["q"]), i64(fills["px"]), i64(fills["btick"]), i64(fills["stick"]),
            _bounds(loc(cxl), n), i64(cxl["ms"]), i64(cxl["side"]), i64(cxl["tick"]), i64(cxl["q"]),
            lo, hi, SNAP_MS, nlev, out["bp"], out["bq"], out["ap"], out["aq"], out["last"], out["cv"], out["ca"])
    out["symbols"] = syms
    out["snap_ms"] = SNAP_MS
    return out


def rebuild_chunks(tp: Path, cp: Path, n_chunks: int = 4, nlev: int = NLEV, mem: str = "4GB", threads: int = 4):
    """分批 (按标的) 重建订单簿, 逐批 yield 快照 dict (省内存: 不保留全天全市场的大数组)。"""
    import shutil

    con, tmpdir = _connect(tp, mem, threads)
    try:
        n = stage_events(con, tp, cp)
        edges = np.linspace(0, n, n_chunks + 1).astype(int)
        for a, b in zip(edges[:-1], edges[1:]):
            if b <= a:
                continue
            syms, adds, fills, cxl = fetch_chunk(con, int(a), int(b))
            yield _replay_chunk(int(a), syms, adds, fills, cxl, nlev)
            del adds, fills, cxl
    finally:
        con.close()
        shutil.rmtree(tmpdir, ignore_errors=True)


def rebuild(tp: Path, cp: Path, nlev: int = NLEV) -> dict:
    """单块全市场版 (研究 / 小样本用); 生产走 rebuild_chunks。"""
    parts = list(rebuild_chunks(tp, cp, n_chunks=1, nlev=nlev))
    return parts[0]
