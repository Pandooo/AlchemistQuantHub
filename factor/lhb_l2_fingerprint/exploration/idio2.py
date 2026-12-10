"""特征池扩充 + 跨日季节性滤波 (SPEC §4.20 二)。只读本地第一层与第二层, 不读 NAS。

每个 (股票, 方向, 半小时) 132 个特征 = 第二层原有的 32 个 + 100 个「笔数本身」(第一层各类行为的笔数, 取 ln(1 + n)):
  撤单 × 存活时间 16 / 撤单 × 金额档 5 / 委托 × 金额细档 14 / 委托 × 成交结局 × 金额档 25 / 委托 × 价位 13 / 委托 × 成交等待 6 / 委托 × 成交笔数 7 / 被吃挂单 × 挂出时长 9 / 被吃挂单 × 金额档 5
滤波同 idio.py (此前 60 日同一半小时的 0.2 / 0.5 / 0.8 分位), 但落盘时不截尾 (只在 ±1000 防溢出), 压缩在读入时做 (squash)。

从项目根运行:
    PYTHONPATH=$PWD .venv/bin/python3 factor/panyue/lhb_l2_fingerprint/exploration/idio2.py raw SZ      # 第一步: 读入原始特征
    PYTHONPATH=$PWD .venv/bin/python3 factor/panyue/lhb_l2_fingerprint/exploration/idio2.py filter SZ   # 第二步: 滤波
产出 (试验缓存, 非持久, 不入 git): logs/runs/lhb_l2_trial/idio2/idio2_<市场>.npy  [交易日, 股票, 16 = 方向 × 半小时, 132]  float16  + idio2_<市场>.json
"""
from __future__ import annotations

import json
import os
import sys
import time
from multiprocessing import Pool
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
import cagg as C  # noqa: E402
import dagg as D  # noqa: E402
import idio as Q  # noqa: E402
import intraday as I  # noqa: E402

OUT = I.OUT / "idio2"
START, END = Q.START, Q.END
REF, MIN_REF, FLOOR_Q, CAP = 60, 20, 0.05, 1000.0
NB, NJ = Q.NB, Q.NJ
PROCS = int(os.environ.get("LHBFP_PROCS", "2"))   # 并行进程数; 每个进程约 2 GB 内存
CHUNK = 40                                   # 滤波时每批股票数 (每批约 2 GB 内存)
SIDE = {1: 0, -1: 1}                         # 第一层的方向编码 → 0 买 / 1 卖

# 存活时间 46 档 → 16 段
LB_BAND = np.full(46, -1, np.int64)
for _b, _ids in enumerate([[1], [2], [3, 4], [5], [6], [7], [8], [9], [10, 11], list(range(12, 20)), list(range(20, 28)), list(range(28, 37)), [37, 38, 39], [40, 41], [42, 43], [44, 45]]):
    LB_BAND[_ids] = _b
LIFE_NAME = ["lt21ms", "21_90ms", "100ms", "111_240ms", "250ms", "261_490ms", "500ms", "511_990ms", "sec1", "sec2_9", "sec10_60", "1_10s_off", "10_60s_off", "1_5min", "5_30min", "gt30min"]
FATE_ID = {0: 0, 2: 1, 4: 2, 5: 3, 7: 4}
FATE_NAME = ["sweep", "full", "part_rest", "part_cancel", "all_cancel"]
# (组名, 第一层表, 该组的档数, 取数 SQL 里的档号表达式)
GROUPS = [
    ("can_life", "life", 16, None),                      # 档号在 Python 里由 lb 映射
    ("can_sz", "life", 5, "sz5"),
    ("ord_sz", "size", 14, "sz // 3"),
    ("fate", "fate", 25, None),                          # fate × sz5
    ("ord_px", "pricesz", 13, "pc"),
    ("wait", "wait", 6, "CASE WHEN wt = 0 THEN 0 ELSE 1 + (wt - 1) // 5 END"),
    ("nfill", "nfill", 7, "nf"),
    ("hit_age", "hit", 9, "age"),
    ("hit_sz", "hit", 5, "hsz5"),
]
COUNT_FEATS = ([f"n_can_life_{x}" for x in LIFE_NAME] + [f"n_can_sz{k}" for k in range(5)] + [f"n_ord_sz{k}" for k in range(14)]
               + [f"n_fate_{a}_sz{k}" for a in FATE_NAME for k in range(5)] + [f"n_ord_px{k}" for k in range(13)] + [f"n_wait{k}" for k in range(6)]
               + [f"n_fill{k}" for k in range(7)] + [f"n_hit_age{k}" for k in range(9)] + [f"n_hit_sz{k}" for k in range(5)])
FEATS = Q.FEATS + COUNT_FEATS
NF = len(FEATS)
assert len(COUNT_FEATS) == 100 and NF == 132


def counts_day(date: str, market: str, ci: pd.Index) -> np.ndarray:
    """某 (交易日, 市场) 的 100 个笔数特征 → [股票, 2, 8, 100] (笔数, 未取对数)。"""
    con = duckdb.connect()
    n = len(ci)
    out = np.zeros((n, 2, NB, 100), np.float32)
    off = 0
    for name, table, width, expr in GROUPS:
        f = C.grid_file(table, date, market)
        if name == "can_life":
            df = con.sql(f"SELECT thscode, side, hb, lb AS g, sum(n) AS n FROM '{f}' GROUP BY ALL").df()
            df["g"] = LB_BAND[df["g"].to_numpy()]
        elif name == "fate":
            df = con.sql(f"SELECT thscode, side, hb, fate, sz5, sum(n) AS n FROM '{f}' GROUP BY ALL").df()
            df["g"] = df["fate"].map(FATE_ID).fillna(-1).astype(int) * 5 + df["sz5"]
            df.loc[~df["fate"].isin(list(FATE_ID)), "g"] = -1
        else:
            df = con.sql(f"SELECT thscode, side, hb, ({expr})::INT AS g, sum(n) AS n FROM '{f}' GROUP BY ALL").df()
        i = ci.get_indexer(df["thscode"])
        ok = (i >= 0) & (df["g"].to_numpy() >= 0) & (df["g"].to_numpy() < width)
        s = df["side"].map(SIDE).to_numpy()
        flat = ((i[ok] * 2 + s[ok]) * NB + df["hb"].to_numpy()[ok]) * width + df["g"].to_numpy()[ok]
        out[..., off:off + width] += np.bincount(flat, weights=df["n"].to_numpy(dtype=float)[ok], minlength=n * 2 * NB * width).reshape(n, 2, NB, width)
        off += width
    con.close()
    return out


def raw_day(args: tuple) -> int:
    path, shape, k, date, market, codes = args
    ci = pd.Index(codes)
    t = Q.read_day(date, market)                                      # 原有 32 个 (委托不足 30 笔的块已置缺失)
    x = np.full((len(codes), 2, NB, NF), np.nan, np.float32)
    i = ci.get_indexer(t["thscode"])
    s = t["side"].map({"buy": 0, "sell": 1}).to_numpy()
    b = t["w"].to_numpy() - I.HALF[0]
    x[i, s, b, :len(Q.FEATS)] = t[Q.FEATS].to_numpy(dtype=np.float32)
    cnt = np.log1p(counts_day(date, market, ci))
    live = np.isfinite(x[..., Q.FEATS.index("ln_n_ord")])            # 只在委托够 30 笔的块上给笔数特征
    x[..., len(Q.FEATS):] = np.where(live[..., None], cnt, np.nan)
    m = np.load(path, mmap_mode="r+")
    m[k] = x.reshape(len(codes), NJ, NF)
    m.flush()
    return k


def build_raw(market: str, lo: str = START, hi: str = END) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    ds = Q.days(market, lo, hi)
    _, meta = Q.load(market) if (Q.OUT / f"idio_{market}.json").exists() else (None, None)
    codes = meta["codes"] if meta and meta["days"] == ds else None
    if codes is None:
        import pyarrow.parquet as pq
        cs: set[str] = set()
        for d in ds:
            cs.update(pq.read_table(D.feat_file(d, market), columns=["thscode"]).column("thscode").unique().to_pylist())
        codes = sorted(cs)
    shape = (len(ds), len(codes), NJ, NF)
    path = OUT / f"raw2_{market}.npy"
    m = np.lib.format.open_memmap(path, mode="w+", dtype=np.float32, shape=shape)
    del m
    t0 = time.time()
    with Pool(PROCS) as pool:
        for n, _ in enumerate(pool.imap_unordered(raw_day, [(str(path), shape, k, d, market, codes) for k, d in enumerate(ds)], chunksize=4)):
            if n % 50 == 0:
                print(f"  [{market}] 读入 {n + 1}/{len(ds)}, {time.time() - t0:.0f}s", flush=True)
    (OUT / f"idio2_{market}.json").write_text(json.dumps({"market": market, "days": ds, "codes": codes, "sides": ["buy", "sell"], "blocks": I.HALF, "feats": FEATS, "ref": REF, "min_ref": MIN_REF,
                                                         "cap": CAP, "layout": "[day, code, side*8+block, feat]"}, ensure_ascii=False), encoding="utf-8")
    print(f"[{market}] 原始特征 {shape} 读入完成, {time.time() - t0:.0f}s", flush=True)


def _quantiles(x: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """x = [交易日, 序列]; 返回每个序列此前 60 日 (不含当日) 的 q20 / q50 / q80。"""
    r = pd.DataFrame(x.astype(np.float64)).shift(1).rolling(REF, min_periods=MIN_REF)
    return r.quantile(0.2).to_numpy(), r.quantile(0.5).to_numpy(), r.quantile(0.8).to_numpy()


def _chunk(args: tuple) -> tuple[int, float]:
    praw, pout, pfloor, shape, a, b = args
    x = np.asarray(np.load(praw, mmap_mode="r")[:, a:b]).reshape(shape[0], -1)            # [天, (b−a) × 16 × 132]
    q20, q50, q80 = _quantiles(x)
    floor = np.tile(np.load(pfloor), (1, b - a))                                            # [天, 16 × 132] → 按股票平铺
    with np.errstate(all="ignore"):
        u = (x - q50) / np.maximum(q80 - q20, floor)
    u = np.clip(u, -CAP, CAP).astype(np.float16)
    out = np.load(pout, mmap_mode="r+")
    out[:, a:b] = u.reshape(shape[0], b - a, NJ, NF)
    out.flush()
    return a, float(np.isfinite(u).mean())


def build_filter(market: str) -> None:
    meta = json.loads((OUT / f"idio2_{market}.json").read_text(encoding="utf-8"))
    shape = (len(meta["days"]), len(meta["codes"]), NJ, NF)
    praw, pout, pfloor = OUT / f"raw2_{market}.npy", OUT / f"idio2_{market}.npy.tmp", OUT / f"floor_{market}.npy"
    t0 = time.time()
    # 下限: 逐日、逐 (方向 × 半小时, 特征), 各股票 (q80 − q20) 的 5% 分位 —— 用每 32 只取 1 只的固定子样本估 (省内存) (分位只用过去数据)
    sub = np.arange(0, shape[1], 32)
    x = np.asarray(np.load(praw, mmap_mode="r")[:, sub]).reshape(shape[0], -1)
    q20, _, q80 = _quantiles(x)
    sp = (q80 - q20).reshape(shape[0], len(sub), NJ * NF)
    with np.errstate(all="ignore"):
        fl = np.nanquantile(np.where(sp > 0, sp, np.nan), FLOOR_Q, axis=1)
    np.save(pfloor, np.where(np.isfinite(fl), fl, np.nan))
    del x, q20, q80, sp
    print(f"[{market}] 下限估好 ({len(sub)} 只子样本), {time.time() - t0:.0f}s", flush=True)
    o = np.lib.format.open_memmap(pout, mode="w+", dtype=np.float16, shape=shape)
    del o
    jobs = [(str(praw), str(pout), str(pfloor), shape, a, min(a + CHUNK, shape[1])) for a in range(0, shape[1], CHUNK)]
    cover = []
    with Pool(PROCS) as pool:
        for n, (_, c) in enumerate(pool.imap_unordered(_chunk, jobs)):
            cover.append(c)
            if n % 10 == 0:
                print(f"  [{market}] 滤波 {n + 1}/{len(jobs)}, {time.time() - t0:.0f}s", flush=True)
    pout.replace(OUT / f"idio2_{market}.npy")
    praw.unlink(); pfloor.unlink()
    print(f"[{market}] 滤波完成, {time.time() - t0:.0f}s; 有值占比 {np.mean(cover):.3f}", flush=True)


def load(market: str) -> tuple[np.ndarray, dict]:
    return np.load(OUT / f"idio2_{market}.npy", mmap_mode="r"), json.loads((OUT / f"idio2_{market}.json").read_text(encoding="utf-8"))


def squash(u: np.ndarray, knee: float = 3.0, cap: float | None = None) -> np.ndarray:
    """读入时的尾部处理: cap 给定则硬封顶 (对照用); 否则超过 knee 的部分取对数, 保留大小顺序。缺失 → 0 (= 正常)。"""
    u = np.nan_to_num(u.astype(np.float32))
    if cap is not None:
        return np.clip(u, -cap, cap)
    a = np.abs(u)
    return np.where(a <= knee, u, np.sign(u) * (knee + np.log1p(a - knee))).astype(np.float32)


if __name__ == "__main__":
    if len(sys.argv) >= 3 and sys.argv[1] == "raw":
        build_raw(sys.argv[2], *(sys.argv[3:5] if len(sys.argv) >= 5 else ()))
    elif len(sys.argv) >= 3 and sys.argv[1] == "filter":
        build_filter(sys.argv[2])
    else:
        print(__doc__)
