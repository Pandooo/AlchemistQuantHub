"""第四版 (SPEC §4.22, E19): 摒弃两层 —— 席位披露金额对总量类特征的事件回归。只读本地第一层, 不读 NAS。

    raw     逐日读第一层各表 → 每个 (股票, 方向, 半小时) 143 个总量 (笔数 / 金额), 取 ln(1 + 总量)
    events  只在上榜票-日上算特异性残差 (此前 60 日同一半小时的中位数与 20% / 80% 分位), 全天 8 个半小时加总 → 事件表
    fit     互斥性筛除 → 8 个域各自回归 (训练 2021-11 ~ 2023-12) → 2024 / 2025 检验 (预测延续 / 系数延续 / 8 × 8 交叉 / 基准)
    events2 / fit3   定型 (§4.24, E21): 占比从面板精确重算 (含 20 日前的特征) → 不筛除, 总量 + 占比一起回归 → 显著性检验 (按月 t / 排对概率 / 五分组 / 放量对照 / 20 日前对照 / 在不在的猜对率)
    refresh / fit4   (§4.25, E22): 事件表金额换成修正后的矩阵值并加上榜上最后一名金额 → 「上榜但不在前五」作为上限观测进入训练 (截尾回归), 检验在不在 / 多少
    readout          (§4.26, E23): 定型 —— 「在不在」(带上限观测的回归) 与「多少」(只在榜事件的回归) 两个读数, 落模型系数 e23_model.npz 与结果表 e23_readout.parquet
    foreign          (§4.35, E34): 外资投行 (高盛 / 瑞银 / 摩根大通) 合并为一个群体, 同 roll 按年滚动 → research 结果域 foreign/ 两张强度表
    rawall / xall / roll   (§4.27, E24; §4.33 扩到 2020-01 ~ 2026-10): 全 A 原始面板 → 全部票-日的特征 → 按年滚动训练 (过去 2 年 → 下一年) → 8 张强度表落 research 结果域
    fit2    修订 (§4.23, E20): 两市合并, Y = 占当日成交比例的对数, 总量基 / 构成基 (合计 + 各档占比) / 合并基 并列比较

从项目根运行:
    LHBFP_PROCS=4 PYTHONPATH=$PWD .venv/bin/python3 factor/panyue/lhb_l2_fingerprint/exploration/amtreg.py raw SZ
    LHBFP_PROCS=4 PYTHONPATH=$PWD .venv/bin/python3 factor/panyue/lhb_l2_fingerprint/exploration/amtreg.py events SZ
    PYTHONPATH=$PWD .venv/bin/python3 factor/panyue/lhb_l2_fingerprint/exploration/amtreg.py fit SZ
产出 (试验缓存, 非持久, 不入 git): logs/runs/lhb_l2_trial/amtreg/{raw3_<市场>.npy (events 之后可删), ev_<市场>.parquet, e19_<市场>_*.csv}
"""
from __future__ import annotations

import json
import os
import sys
import time
import warnings
from multiprocessing import Pool
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
import cagg as C  # noqa: E402
import idio2 as Q2  # noqa: E402
import intraday as I  # noqa: E402
import sample as S  # noqa: E402

warnings.filterwarnings("ignore")
OUT = I.OUT / "amtreg"
START, END = "20210802", "20251231"
TRAIN = ("2021-11-01", "2023-12-31")
TESTS = {"2024": ("2024-01-01", "2024-12-31"), "2025": ("2025-01-01", "2025-12-31")}
REF, MIN_REF, FLOOR_Q, KNEE = 60, 20, 0.05, 3.0
NB = 8
PROCS = int(os.environ.get("LHBFP_PROCS", "3"))
CHUNK = 40
THRS = (0.5, 0.7, 0.9)
T_SIG = 2.0
MIN_NZ = 0.05
GROUPS = ("inst", "quant", "lasa", "connect")
DOMAINS = [f"{g}_{s}" for g in GROUPS for s in ("buy", "sell")]
NAME = {"inst": "机构", "quant": "量化通道", "lasa": "散户", "connect": "北向", "buy": "买入", "sell": "卖出"}
SZ5 = ["不足1万", "1–10万", "10–100万", "100–1000万", "1000万以上"]
LIFE = ["不足21毫秒", "21–90毫秒", "整100毫秒", "111–240毫秒", "整250毫秒", "261–490毫秒", "整500毫秒", "511–990毫秒", "整1秒", "整2–9秒", "整10–60秒",
        "1–10秒非整", "10–60秒非整", "1–5分钟", "5–30分钟", "30分钟以上"]
FATE = ["一笔扫完", "全部成交", "部分成交余单留簿", "部分成交后撤", "全部撤掉", "未成交留簿"]
FATE_ID = {0: 0, 2: 1, 4: 2, 5: 3, 7: 4, 6: 5}
PX = ["保守5%以上", "保守2–5%", "保守1–2%", "保守0.5–1%", "保守0.2–0.5%", "保守0.2%以内", "等于最新价", "激进0.2%以内", "激进0.2–0.5%", "激进0.5–1%", "激进1–2%", "激进2%以上", "无参考价"]   # 保守 = 买单低于 / 卖单高于最新成交价
WAIT = ["主动成交", "等待不足0.17秒", "等待0.17–3秒", "等待3–56秒", "等待56秒–17分钟", "等待17分钟以上"]
NFILL = ["成交1笔", "成交2笔", "成交3–4笔", "成交5–8笔", "成交9–16笔", "成交17–32笔", "成交33笔以上"]
AGE = ["挂出不足10毫秒", "挂出10–100毫秒", "挂出0.1–0.3秒", "挂出0.3–1秒", "挂出1–3秒", "挂出3–10秒", "挂出10–60秒", "挂出1–10分钟", "挂出10分钟以上"]


def _names() -> list[str]:
    n = ["委托笔数", "委托金额", "撤单笔数", "撤单金额", "成交金额", "主动吃单笔数", "主动吃单金额"]
    n += [f"委托笔数·{k}" for k in SZ5] + [f"委托金额·{k}" for k in SZ5]
    n += [f"撤单笔数·存活{k}" for k in LIFE] + [f"撤单金额·存活{k}" for k in LIFE]
    n += [f"撤单笔数·{k}" for k in SZ5] + [f"撤单金额·{k}" for k in SZ5]
    n += [f"委托笔数·{k}" for k in FATE] + [f"成交金额·{k}" for k in FATE[:4]]
    n += [f"委托笔数·价位{k}" for k in PX] + [f"委托金额·价位{k}" for k in PX]
    n += [f"委托笔数·{k}" for k in WAIT]
    n += [f"委托笔数·{k}" for k in NFILL] + [f"成交金额·{k}" for k in NFILL]
    n += [f"吃单笔数·对手{k}" for k in AGE] + [f"吃单金额·对手{k}" for k in AGE]
    n += [f"吃单笔数·对手单{k}" for k in SZ5] + [f"吃单金额·对手单{k}" for k in SZ5]
    return n


BASE = _names()
NF = len(BASE)
assert NF == 143
FEATS = [f"{s}·{n}" for s in ("买方", "卖方") for n in BASE]   # 事件表里的 286 列 (全天加总后)
SIDE = {1: 0, -1: 1}


# ───────────────────────── 一 原始总量 ─────────────────────────
def totals_day(date: str, market: str, ci: pd.Index) -> np.ndarray:
    """某 (交易日, 市场) 的 143 个总量 → [股票, 2, 8, 143] (未取对数)。"""
    con = duckdb.connect(config={"threads": 2})
    n = len(ci)
    out = np.zeros((n, 2, NB, NF), np.float64)

    def put(df: pd.DataFrame, g: np.ndarray, width: int, off: int, col: str) -> None:
        i = ci.get_indexer(df["thscode"])
        hb = df["hb"].to_numpy()
        ok = (i >= 0) & (g >= 0) & (g < width) & (hb >= 0) & (hb < NB)
        s = df["side"].map(SIDE).to_numpy()
        flat = ((i[ok] * 2 + s[ok]) * NB + hb[ok]) * width + g[ok]
        out[..., off:off + width] += np.bincount(flat, weights=df[col].to_numpy(dtype=float)[ok], minlength=n * 2 * NB * width).reshape(n, 2, NB, width)

    f = lambda t: C.grid_file(t, date, market)   # noqa: E731
    zero = lambda df: np.zeros(len(df), np.int64)   # noqa: E731
    sz = con.sql(f"SELECT thscode, side, hb, ((sz >= 9)::INT + (sz >= 17)::INT + (sz >= 25)::INT + (sz >= 33)::INT) AS g, sum(n) AS n, sum(amt) AS a FROM '{f('size')}' GROUP BY ALL").df()
    put(sz, zero(sz), 1, 0, "n"); put(sz, zero(sz), 1, 1, "a")
    put(sz, sz["g"].to_numpy(), 5, 7, "n"); put(sz, sz["g"].to_numpy(), 5, 12, "a")
    lf = con.sql(f"SELECT thscode, side, hb, lb, sz5, sum(n) AS n, sum(can_amt) AS a FROM '{f('life')}' GROUP BY ALL").df()
    put(lf, zero(lf), 1, 2, "n"); put(lf, zero(lf), 1, 3, "a")
    band = Q2.LB_BAND[lf["lb"].to_numpy()]
    put(lf, band, 16, 17, "n"); put(lf, band, 16, 33, "a")
    put(lf, lf["sz5"].to_numpy(), 5, 49, "n"); put(lf, lf["sz5"].to_numpy(), 5, 54, "a")
    ft = con.sql(f"SELECT thscode, side, hb, fate, sum(n) AS n, sum(fill_amt) AS a FROM '{f('fate')}' GROUP BY ALL").df()
    put(ft, zero(ft), 1, 4, "a")
    g = ft["fate"].map(FATE_ID).fillna(-1).astype(int).to_numpy()
    put(ft, g, 6, 59, "n"); put(ft, g, 4, 65, "a")
    px = con.sql(f"SELECT thscode, side, hb, pc AS g, sum(n) AS n, sum(amt) AS a FROM '{f('pricesz')}' GROUP BY ALL").df()
    put(px, px["g"].to_numpy(), 13, 69, "n"); put(px, px["g"].to_numpy(), 13, 82, "a")
    wt = con.sql(f"SELECT thscode, side, hb, (CASE WHEN wt = 0 THEN 0 ELSE 1 + (wt - 1) // 5 END)::INT AS g, sum(n) AS n FROM '{f('wait')}' GROUP BY ALL").df()
    put(wt, wt["g"].to_numpy(), 6, 95, "n")
    nf = con.sql(f"SELECT thscode, side, hb, nf AS g, sum(n) AS n, sum(fill_amt) AS a FROM '{f('nfill')}' GROUP BY ALL").df()
    put(nf, nf["g"].to_numpy(), 7, 101, "n"); put(nf, nf["g"].to_numpy(), 7, 108, "a")
    ht = con.sql(f"SELECT thscode, side, hb, age, hsz5, sum(n) AS n, sum(famt) AS a FROM '{f('hit')}' GROUP BY ALL").df()
    put(ht, zero(ht), 1, 5, "n"); put(ht, zero(ht), 1, 6, "a")
    put(ht, ht["age"].to_numpy(), 9, 115, "n"); put(ht, ht["age"].to_numpy(), 9, 124, "a")
    put(ht, ht["hsz5"].to_numpy(), 5, 133, "n"); put(ht, ht["hsz5"].to_numpy(), 5, 138, "a")
    con.close()
    return out


def raw_day(args: tuple) -> int:
    path, k, date, market, codes = args
    x = totals_day(date, market, pd.Index(codes))
    live = x[..., 0] >= 30                                            # 委托不足 30 笔的半小时整块记缺失
    v = np.where(live[..., None], np.log1p(x), np.nan).astype(np.float32)
    m = np.load(path, mmap_mode="r+")
    m[k] = v.reshape(len(codes), 2 * NB, NF)
    m.flush()
    return k


def all_days(market: str, lo: str = START, hi: str = END) -> list[str]:
    need = ("size", "life", "fate", "pricesz", "wait", "nfill", "hit")
    sets = [{p.stem.split("_")[-1] for p in (C.GRID / t).glob(f"{t}_{market}_*.parquet")} for t in need]
    return sorted(d for d in set.intersection(*sets) if lo <= d <= hi)


def seats(market: str, ds: list[str]):
    """席位披露金额 [交易日 × 股票] 与日线成交额。返回 (米筐代码列表, 同花顺代码列表, {域: DataFrame}, 成交额 DataFrame, 是否上榜 DataFrame)。"""
    cache = OUT / f"seats_{market}_{ds[0]}_{ds[-1]}_{len(ds)}.pkl"      # 逐日小文件读一遍要几分钟, 试验期间缓存一份
    if cache.exists():
        return pd.read_pickle(cache)
    out = _seats(market, ds)
    pd.to_pickle(out, cache)
    return out


def _seats(market: str, ds: list[str]):
    from quant_core.matrix import MatrixAdapter
    suffix, prefixes, ths, _, _ = S.MARKETS[market]
    idx = pd.to_datetime(ds)
    st, lab = S._read(MatrixAdapter(), str(idx[0].date()), str(idx[-1].date()))
    cols = [c for c in lab["inst_buy"].columns if c.endswith(suffix) and c[:3] in prefixes and not c.startswith("68")]
    amt = {d: lab[d].reindex(index=idx, columns=cols) for d in DOMAINS}
    listed = pd.concat([lab[f"{g}_{s}"].reindex(index=idx, columns=cols).notna() for g in S.GROUPS for s in S.SIDES]).groupby(level=0).any()
    to = st["turnover_amt"].reindex(columns=cols)
    return cols, [c[:6] + ths for c in cols], amt, to, listed


def build_raw(market: str) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    ds = all_days(market)
    rq, ths, amt, _, _ = seats(market, ds)
    ever = np.zeros(len(rq), bool)
    for d in DOMAINS:
        ever |= (np.nan_to_num(amt[d].to_numpy(dtype=float)) > 0).any(axis=0)
    codes = [c for c, e in zip(ths, ever) if e]
    shape = (len(ds), len(codes), 2 * NB, NF)
    path = OUT / f"raw3_{market}.npy"
    m = np.lib.format.open_memmap(path, mode="w+", dtype=np.float32, shape=shape)
    del m
    (OUT / f"raw3_{market}.json").write_text(json.dumps({"market": market, "days": ds, "codes": codes, "feats": BASE, "layout": "[day, code, side*8+block, feat]"}, ensure_ascii=False), encoding="utf-8")
    t0 = time.time()
    with Pool(PROCS) as pool:
        for n, _ in enumerate(pool.imap_unordered(raw_day, [(str(path), k, d, market, codes) for k, d in enumerate(ds)], chunksize=4)):
            if n % 50 == 0:
                print(f"  [{market}] 读入 {n + 1}/{len(ds)}, {time.time() - t0:.0f}s", flush=True)
    print(f"[{market}] 原始总量 {shape} 读入完成, {time.time() - t0:.0f}s, {path.stat().st_size / 1e9:.1f} GB", flush=True)


# ───────────────────────── 二 事件上的特异性残差 ─────────────────────────
def squash(u: np.ndarray) -> np.ndarray:
    a = np.abs(u)
    return np.where(a <= KNEE, u, np.sign(u) * (KNEE + np.log1p(a - KNEE)))


def _spread_chunk(args: tuple) -> np.ndarray:
    praw, cols = args
    x = np.asarray(np.load(praw, mmap_mode="r")[:, cols]).astype(np.float64)
    D = x.shape[0]
    r = pd.DataFrame(x.reshape(D, -1)).shift(1).rolling(REF, min_periods=MIN_REF)
    return (r.quantile(0.8).to_numpy() - r.quantile(0.2).to_numpy()).reshape(D, len(cols), -1).astype(np.float32)


def _event_chunk(args: tuple) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    praw, pfloor, a, b, ev = args                       # ev: [事件, 2] = (交易日序号, 股票序号), 股票序号在 [a, b)
    x = np.asarray(np.load(praw, mmap_mode="r")[:, a:b]).astype(np.float64)       # [天, 股票, 16, 143]
    floor = np.load(pfloor, mmap_mode="r")
    n = len(ev)
    xs, xm, nbar = np.zeros((n, 2, NF), np.float32), np.zeros((n, 2, NF), np.float32), np.zeros((n, 2), np.int8)
    ok = np.zeros(n, bool)
    for e, (d, i) in enumerate(ev):
        if d < MIN_REF:
            continue
        cur, hist = x[d, i - a], x[max(d - REF, 0):d, i - a]                       # [16, 143], [≤60, 16, 143]
        cnt = np.isfinite(hist).sum(axis=0)
        q20, q50, q80 = np.nanquantile(hist, [0.2, 0.5, 0.8], axis=0)
        bad = (cnt < MIN_REF) | ~np.isfinite(cur)
        fl = np.asarray(floor[d]).reshape(2 * NB, NF)
        with np.errstate(all="ignore"):
            res = cur - q50
            u = squash(res / np.maximum(q80 - q20, np.where(np.isfinite(fl), fl, 1e-3)))
        u[bad], res[bad] = 0.0, 0.0
        xs[e] = u.reshape(2, NB, NF).sum(axis=1)
        xm[e] = res.reshape(2, NB, NF).sum(axis=1)
        nbar[e] = (~bad[:, 0]).reshape(2, NB).sum(axis=1)
        ok[e] = True
    return ev, xs, xm, nbar, ok


def build_events(market: str) -> None:
    meta = json.loads((OUT / f"raw3_{market}.json").read_text(encoding="utf-8"))
    ds, codes = meta["days"], meta["codes"]
    praw, pfloor = str(OUT / f"raw3_{market}.npy"), str(OUT / f"floor3_{market}.npy")
    D, N = len(ds), len(codes)
    t0 = time.time()
    sub = list(range(0, N, 16))                                                    # 下限: 每 16 只取 1 只的固定子样本, 各股票 (80% − 20% 分位差) 的 5% 分位
    with Pool(PROCS) as pool:
        sp = np.concatenate(pool.map(_spread_chunk, [(praw, sub[k:k + 20]) for k in range(0, len(sub), 20)]), axis=1)
    with np.errstate(all="ignore"):
        fl = np.nanquantile(np.where(sp > 0, sp, np.nan), FLOOR_Q, axis=1)
    np.save(pfloor, fl.astype(np.float32))
    del sp
    print(f"[{market}] 下限估好 ({len(sub)} 只子样本), {time.time() - t0:.0f}s", flush=True)

    rq, ths, amt, to, listed = seats(market, ds)
    pos = pd.Index(ths).get_indexer(codes)
    L = listed.to_numpy()[:, pos]
    med = to.shift(1).rolling(REF, min_periods=MIN_REF).median().reindex(pd.to_datetime(ds)).to_numpy()[:, pos]
    today = to.reindex(pd.to_datetime(ds)).to_numpy()[:, pos]
    dd, ii = np.nonzero(L)
    jobs = []
    for a in range(0, N, CHUNK):
        m = (ii >= a) & (ii < a + CHUNK)
        if m.any():
            jobs.append((praw, pfloor, a, min(a + CHUNK, N), np.stack([dd[m], ii[m]], axis=1)))
    parts = []
    with Pool(PROCS) as pool:
        for k, r in enumerate(pool.imap_unordered(_event_chunk, jobs)):
            parts.append(r)
            if k % 10 == 0:
                print(f"  [{market}] 事件 {k + 1}/{len(jobs)} 批, {time.time() - t0:.0f}s", flush=True)
    ev = np.concatenate([p[0] for p in parts]); ok = np.concatenate([p[4] for p in parts])
    xs = np.concatenate([p[1] for p in parts]).reshape(len(ev), -1); xm = np.concatenate([p[2] for p in parts]).reshape(len(ev), -1)
    nbar = np.concatenate([p[3] for p in parts])
    df = pd.DataFrame({"date": pd.to_datetime(np.array(ds)[ev[:, 0]]), "thscode": np.array(codes)[ev[:, 1]], "nbar_buy": nbar[:, 0], "nbar_sell": nbar[:, 1],
                       "turnover": today[ev[:, 0], ev[:, 1]], "turnover_med60": med[ev[:, 0], ev[:, 1]]})
    for d in DOMAINS:
        df[d] = np.nan_to_num(amt[d].to_numpy(dtype=float)[:, pos][ev[:, 0], ev[:, 1]])
    df = pd.concat([df, pd.DataFrame(xs, columns=[f"s|{f}" for f in FEATS]), pd.DataFrame(xm, columns=[f"m|{f}" for f in FEATS])], axis=1)
    df = df[ok & (df[["nbar_buy", "nbar_sell"]].min(axis=1).to_numpy() >= 4)].sort_values(["date", "thscode"]).reset_index(drop=True)
    df.to_parquet(OUT / f"ev_{market}.parquet", index=False)
    print(f"[{market}] 事件表 {len(df)} 行 (上榜票-日 {len(ev)}), {time.time() - t0:.0f}s", flush=True)
    print(df.assign(year=df["date"].dt.year).groupby("year")[DOMAINS].agg(lambda s: int((s > 0).sum())).to_string(), flush=True)


# ───────────────────────── 三 筛除 / 回归 / 检验 ─────────────────────────
def screen(x: np.ndarray, thr: float) -> list[int]:
    """互斥性筛除: 反复找相关系数绝对值最高且超过阈值的一对, 去掉「与其余特征平均相关更高」的那个。"""
    sd = x.std(axis=0)
    keep = [j for j in range(x.shape[1]) if sd[j] > 1e-9 and (x[:, j] != 0).mean() >= MIN_NZ]   # 恒定或几乎恒为 0 的特征 (残差非零的事件不足 5%) 先去掉
    a = np.abs(np.corrcoef(x[:, keep].T))
    np.fill_diagonal(a, 0.0)
    alive = np.ones(len(keep), bool)
    while True:
        sub = np.where(alive[:, None] & alive[None, :], a, 0.0)
        k = int(sub.argmax())
        i, j = divmod(k, len(keep))
        if sub[i, j] < thr:
            break
        mi, mj = sub[i].sum() / (alive.sum() - 1), sub[j].sum() / (alive.sum() - 1)
        alive[i if mi >= mj else j] = False
    return [keep[k] for k in range(len(keep)) if alive[k]]


def ols(x: np.ndarray, y: np.ndarray, day: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """带截距的最小二乘; 标准误按交易日聚类。返回 (系数含截距, t 值含截距)。"""
    X = np.column_stack([np.ones(len(y)), x])
    xtx = np.linalg.pinv(X.T @ X)
    b = xtx @ X.T @ y
    e = y - X @ b
    g = pd.DataFrame(X * e[:, None]).groupby(day).sum().to_numpy()
    G, n, k = len(g), len(y), X.shape[1]
    v = xtx @ (g.T @ g) @ xtx * (G / (G - 1)) * ((n - 1) / max(n - k, 1))
    return b, b / np.sqrt(np.maximum(np.diag(v), 1e-30))


def ytrans(df: pd.DataFrame, dom: str, kind: str) -> np.ndarray:
    a = df[dom].to_numpy(dtype=float)
    if kind == "元":
        return a
    if kind == "对数":
        return np.log(a)
    if kind == "占当日成交对数":                       # 事后加的诊断口径: 扣掉「当天成交比平常放大了多少」之后剩下的部分
        return np.log(a / df["turnover"].to_numpy(dtype=float))
    r = a / df["turnover_med60"].to_numpy(dtype=float)
    return r if kind == "相对常态" else np.log(r)


YKINDS = ("元", "对数", "相对常态", "相对常态对数", "占当日成交对数")
MAIN = {"y": "相对常态对数", "thr": 0.7, "x": "s"}


def rank_corr(a: np.ndarray, b: np.ndarray) -> float:
    return float(pd.Series(a).corr(pd.Series(b), method="spearman")) if len(a) >= 10 else np.nan


def between(df: pd.DataFrame, win: tuple) -> pd.DataFrame:
    return df[(df["date"] >= win[0]) & (df["date"] <= win[1])]


def fit(market: str) -> None:
    ev = pd.read_parquet(OUT / f"ev_{market}.parquet")
    ev = ev[np.isfinite(ev["turnover_med60"]) & (ev["turnover_med60"] > 0)].reset_index(drop=True)
    tr_all = between(ev, TRAIN)
    rows, coef_rows, cross_rows, info = [], [], [], {"market": market, "训练事件": len(tr_all), "筛后": {}}
    base = [FEATS.index("买方·成交金额"), FEATS.index("卖方·成交金额")]
    for xk in ("s", "m"):
        cols = [f"{xk}|{f}" for f in FEATS]
        Xall = ev[cols].to_numpy(dtype=np.float64)
        Xtr = tr_all[cols].to_numpy(dtype=np.float64)
        live = (Xtr.std(axis=0) > 1e-9) & ((Xtr != 0).mean(axis=0) >= MIN_NZ)
        c = np.abs(np.corrcoef(Xtr[:, live].T))
        iu = np.triu_indices_from(c, 1)
        info[f"两两相关_{xk}"] = {"中位": float(np.median(c[iu])), "超过0.5的占比": float((c[iu] > 0.5).mean()), "超过0.7的占比": float((c[iu] > 0.7).mean()), "超过0.9的占比": float((c[iu] > 0.9).mean()),
                                "可用特征数": int(live.sum()), "因稀疏去掉": [FEATS[j] for j in np.flatnonzero(~live)]}
        for thr in THRS:
            sel = screen(Xtr, thr)
            info["筛后"][f"{xk}_{thr}"] = [FEATS[j] for j in sel]
            for sel_name, use in (("多特征", sel), ("基准", base)):
                mu, sd = Xtr[:, use].mean(axis=0), Xtr[:, use].std(axis=0)
                Z = (Xall[:, use] - mu) / sd
                for yk in YKINDS:
                    models = {}
                    for dom in DOMAINS:
                        dm = (ev[dom] > 0).to_numpy()
                        trm = dm & ((ev["date"] >= TRAIN[0]) & (ev["date"] <= TRAIN[1])).to_numpy()
                        y = ytrans(ev[trm], dom, yk)
                        b, t = ols(Z[trm], y, ev.loc[trm, "date"].to_numpy())
                        models[dom] = b
                        fitted = b[0] + Z[trm] @ b[1:]
                        r = {"市场": market, "X口径": xk, "阈值": thr, "模型": sel_name, "Y口径": yk, "域": dom, "特征数": len(use), "训练事件": int(trm.sum()),
                             "显著个数": int((np.abs(t[1:]) >= T_SIG).sum()), "训练R2": float(1 - ((y - fitted) ** 2).sum() / ((y - y.mean()) ** 2).sum())}
                        for yr, win in TESTS.items():
                            tem = dm & ((ev["date"] >= win[0]) & (ev["date"] <= win[1])).to_numpy()
                            if tem.sum() < 30:
                                continue
                            yt = ytrans(ev[tem], dom, yk)
                            pred = b[0] + Z[tem] @ b[1:]
                            r[f"{yr}事件"] = int(tem.sum())
                            r[f"{yr}秩相关"] = rank_corr(pred, yt)
                            r[f"{yr}线性相关"] = float(np.corrcoef(pred, yt)[0, 1])
                            r[f"{yr}样本外解释"] = float(1 - ((yt - pred) ** 2).sum() / ((yt - yt.mean()) ** 2).sum())
                            if sel_name == "多特征":
                                b2, _ = ols(Z[tem], yt, ev.loc[tem, "date"].to_numpy())
                                sig = np.abs(t[1:]) >= T_SIG
                                r[f"{yr}显著特征同号占比"] = float((np.sign(b2[1:][sig]) == np.sign(b[1:][sig])).mean()) if sig.any() else np.nan
                                r[f"{yr}系数相关"] = float(np.corrcoef(b[1:], b2[1:])[0, 1])
                                if (xk, thr) == (MAIN["x"], MAIN["thr"]) and yk in (MAIN["y"], "占当日成交对数"):
                                    for j, f in enumerate(use):
                                        coef_rows.append({"Y口径": yk, "域": dom, "特征": FEATS[f], "年": yr, "训练系数": b[1 + j], "训练t": t[1 + j], "检验年重估系数": b2[1 + j]})
                        rows.append(r)
                    if sel_name == "多特征" and (xk, thr) == (MAIN["x"], MAIN["thr"]) and yk == MAIN["y"]:
                        main_Z, main_sel, main_models = Z.copy(), list(use), dict(models)
                    if sel_name == "多特征" and (xk, thr) == (MAIN["x"], MAIN["thr"]) and yk in (MAIN["y"], "占当日成交对数"):
                        for yr, win in TESTS.items():
                            inwin = ((ev["date"] >= win[0]) & (ev["date"] <= win[1])).to_numpy()
                            for dj in DOMAINS:
                                tem = (ev[dj] > 0).to_numpy() & inwin
                                if tem.sum() < 30:
                                    continue
                                yt = ytrans(ev[tem], dj, yk)
                                for dk in DOMAINS:
                                    cross_rows.append({"Y口径": yk, "年": yr, "模型的域": dk, "被预测的域": dj, "秩相关": rank_corr(models[dk][0] + Z[tem] @ models[dk][1:], yt)})
    pair_rows, pair_coef = [], []
    intr = ((ev["date"] >= TRAIN[0]) & (ev["date"] <= TRAIN[1])).to_numpy()
    for side in ("buy", "sell"):
        for a in range(len(GROUPS)):
            for c in range(a + 1, len(GROUPS)):
                dk, dj = f"{GROUPS[a]}_{side}", f"{GROUPS[c]}_{side}"
                both = ((ev[dk] > 0) & (ev[dj] > 0)).to_numpy()
                y = np.where(both, np.log(ev[dk].to_numpy(dtype=float).clip(1)) - np.log(ev[dj].to_numpy(dtype=float).clip(1)), np.nan)
                trm = both & intr
                r = {"市场": market, "方向": side, "甲": GROUPS[a], "乙": GROUPS[c], "训练事件": int(trm.sum())}
                if trm.sum() < 200:
                    pair_rows.append(r); continue
                b, t = ols(main_Z[trm], y[trm], ev.loc[trm, "date"].to_numpy())
                sig = np.abs(t[1:]) >= T_SIG
                r["显著个数"] = int(sig.sum())
                for yr, win in TESTS.items():
                    tem = both & ((ev["date"] >= win[0]) & (ev["date"] <= win[1])).to_numpy()
                    if tem.sum() < 50:
                        continue
                    r[f"{yr}事件"] = int(tem.sum())
                    r[f"{yr}秩相关_直接学相对金额"] = rank_corr(b[0] + main_Z[tem] @ b[1:], y[tem])
                    r[f"{yr}秩相关_两个域模型相减"] = rank_corr(main_Z[tem] @ (main_models[dk][1:] - main_models[dj][1:]), y[tem])
                    b2, _ = ols(main_Z[tem], y[tem], ev.loc[tem, "date"].to_numpy())
                    r[f"{yr}显著特征同号占比"] = float((np.sign(b2[1:][sig]) == np.sign(b[1:][sig])).mean()) if sig.any() else np.nan
                    for j, f in enumerate(main_sel):
                        pair_coef.append({"方向": side, "甲": GROUPS[a], "乙": GROUPS[c], "特征": FEATS[f], "年": yr, "训练系数": b[1 + j], "训练t": t[1 + j], "检验年重估系数": b2[1 + j]})
                pair_rows.append(r)
    pd.DataFrame(pair_rows).to_csv(OUT / f"e19_{market}_pair.csv", index=False)
    pd.DataFrame(pair_coef).to_csv(OUT / f"e19_{market}_pair_coef.csv", index=False)
    res = pd.DataFrame(rows)
    res.to_csv(OUT / f"e19_{market}_fit.csv", index=False)
    pd.DataFrame(coef_rows).to_csv(OUT / f"e19_{market}_coef.csv", index=False)
    pd.DataFrame(cross_rows).to_csv(OUT / f"e19_{market}_cross.csv", index=False)
    (OUT / f"e19_{market}_info.json").write_text(json.dumps(info, ensure_ascii=False, indent=1), encoding="utf-8")
    report(market)


def report(market: str) -> None:
    pd.set_option("display.width", 260); pd.set_option("display.max_columns", 40)
    res = pd.read_csv(OUT / f"e19_{market}_fit.csv")
    info = json.loads((OUT / f"e19_{market}_info.json").read_text(encoding="utf-8"))
    print(f"\n===== {market} =====  训练事件 {info['训练事件']}")
    for xk in ("s", "m"):
        print(f"X 口径 {xk}: 两两相关 {info[f'两两相关_{xk}']}; 筛后个数 " + ", ".join(f"{thr}: {len(info['筛后'][f'{xk}_{thr}'])}" for thr in THRS))
    m = res[(res["X口径"] == MAIN["x"]) & (res["阈值"] == MAIN["thr"]) & (res["Y口径"] == MAIN["y"])]
    a, b = m[m["模型"] == "多特征"].set_index("域"), m[m["模型"] == "基准"].set_index("域")
    t = a[["训练事件", "特征数", "显著个数", "训练R2", "2024事件", "2024秩相关", "2024样本外解释", "2024显著特征同号占比", "2024系数相关", "2025秩相关", "2025显著特征同号占比"]].copy()
    t.insert(6, "2024基准秩相关", b["2024秩相关"]); t["2025基准秩相关"] = b["2025秩相关"]
    print("\n主口径 (Y = ln(金额 ÷ 常态成交额), 阈值 0.7, 标准化残差):"); print(t.round(3).to_string())
    cr_all = pd.read_csv(OUT / f"e19_{market}_cross.csv")
    cr = cr_all[cr_all["Y口径"] == MAIN["y"]]
    for yr in TESTS:
        p = cr[cr["年"].astype(str) == yr].pivot(index="模型的域", columns="被预测的域", values="秩相关").reindex(index=DOMAINS, columns=[d for d in DOMAINS if d in set(cr["被预测的域"])])
        own = pd.Series({d: p.loc[d, d] for d in p.columns})
        oth = pd.Series({d: p[d].drop(d).mean() for d in p.columns})
        print(f"\n{yr} 交叉 (行 = 用哪个域的模型, 列 = 预测哪个域的金额):"); print(p.round(2).to_string())
        print("本域模型 − 其他域模型平均:", (own - oth).round(3).to_dict())
        if yr == "2024":
            j1 = int(((a["2024秩相关"] >= 0.20) & (a["2024秩相关"] - b["2024秩相关"] >= 0.03)).sum())
            j2 = int((a["2024显著特征同号占比"] >= 0.70).sum())
            j3 = int(((own - oth) >= 0.05).sum())
            print(f"判据: 甲 延续 {j1}/8, 乙 系数延续 {j2}/8, 丙 特定性 {j3}/8")
    m5 = res[(res["X口径"] == MAIN["x"]) & (res["阈值"] == MAIN["thr"]) & (res["Y口径"] == "占当日成交对数")]
    a5, b5 = m5[m5["模型"] == "多特征"].set_index("域"), m5[m5["模型"] == "基准"].set_index("域")
    t5 = a5[["显著个数", "训练R2", "2024秩相关", "2024样本外解释", "2024显著特征同号占比", "2025秩相关"]].copy()
    t5.insert(3, "2024基准秩相关", b5["2024秩相关"])
    print("\n[事后加] Y = ln(金额 ÷ 当日成交额) —— 扣掉「当天成交放大了多少」:"); print(t5.round(3).to_string())
    c5 = cr_all[(cr_all["Y口径"] == "占当日成交对数") & (cr_all["年"].astype(str) == "2024")].pivot(index="模型的域", columns="被预测的域", values="秩相关").reindex(index=DOMAINS, columns=DOMAINS)
    print("2024 交叉 (同上口径):"); print(c5.round(2).to_string())
    print("本域模型 − 其他域模型平均:", {d: round(float(c5.loc[d, d] - c5[d].drop(d).mean()), 3) for d in DOMAINS})
    pr = pd.read_csv(OUT / f"e19_{market}_pair.csv")
    print("\n[事后加] 两类席位同在榜上同一侧时, 谁的金额更大 (Y = 两者金额之比的对数):"); print(pr.round(3).to_string())
    print("\n各口径 2024 年秩相关 (多特征 / 基准, 8 个域平均):")
    g = res.groupby(["X口径", "阈值", "Y口径", "模型"])[["特征数", "2024秩相关", "2025秩相关", "2024样本外解释", "2024显著特征同号占比"]].mean().round(3)
    print(g.to_string())


# ───────────────────────── 四 修订 (SPEC §4.23, E20): 两市合并 + 金额占当日成交的比例 + 占比特征的校验 ─────────────────────────
DEN = np.full(NF, -1, np.int64)                       # 每个分档特征所属的合计 (基础 7 个为 −1)
for _lo, _hi, _d in ((7, 12, 0), (12, 17, 1), (17, 33, 2), (33, 49, 3), (49, 54, 2), (54, 59, 3), (59, 65, 0), (65, 69, 4), (69, 82, 0), (82, 95, 1),
                     (95, 101, 0), (101, 108, 0), (108, 115, 4), (115, 124, 5), (124, 133, 6), (133, 138, 5), (138, 143, 6)):
    DEN[_lo:_hi] = _d
Y2 = "占当日成交对数"


def fit2() -> None:
    ev = pd.concat([pd.read_parquet(OUT / f"ev_{mk}.parquet").assign(mk=mk) for mk in ("SZ", "SH")], ignore_index=True)
    ev = ev[np.isfinite(ev["turnover"]) & (ev["turnover"] > 0)].sort_values(["date", "thscode"]).reset_index(drop=True)
    day = ev["date"].to_numpy()
    intr = ((ev["date"] >= TRAIN[0]) & (ev["date"] <= TRAIN[1])).to_numpy()
    inwin = {yr: ((ev["date"] >= w[0]) & (ev["date"] <= w[1])).to_numpy() for yr, w in TESTS.items()}
    M = ev[[f"m|{f}" for f in FEATS]].to_numpy(dtype=np.float64)
    S_ = ev[[f"s|{f}" for f in FEATS]].to_numpy(dtype=np.float64)
    den = np.concatenate([DEN, np.where(DEN >= 0, DEN + NF, -1)])
    part = np.flatnonzero(den >= 0)
    Cp = M[:, part] - M[:, den[part]]                                   # 该档占比的对数的残差 (近似: 残差之差)
    cn = [f"{FEATS[j]}·占比" for j in part]
    lvl = np.flatnonzero(den < 0)
    variants = {"总量(标准化残差)": (S_, FEATS), "总量": (M, FEATS), "构成": (np.hstack([M[:, lvl], Cp]), [FEATS[j] for j in lvl] + cn), "合并": (np.hstack([M, Cp]), FEATS + cn)}
    base = [FEATS.index("买方·成交金额"), FEATS.index("卖方·成交金额")]
    Y = {d: np.where(ev[d] > 0, np.log(ev[d].clip(lower=1).to_numpy(dtype=float) / ev["turnover"].to_numpy(dtype=float)), np.nan) for d in DOMAINS}
    dm = {d: (ev[d] > 0).to_numpy() for d in DOMAINS}
    rows, coef_rows, cross_rows, info = [], [], [], {"训练事件": int(intr.sum()), "事件": {mk: int((ev["mk"] == mk).sum()) for mk in ("SZ", "SH")}, "筛后": {}}

    def run(vname: str, thr, X: np.ndarray, names: list[str], use: list[int], tag: str) -> None:
        Xtr = X[intr][:, use]
        Z = (X[:, use] - Xtr.mean(axis=0)) / Xtr.std(axis=0)
        c = np.abs(np.corrcoef(Xtr.T)); iu = np.triu_indices_from(c, 1)
        models = {}
        for d in DOMAINS:
            trm = dm[d] & intr
            b, t = ols(Z[trm], Y[d][trm], day[trm])
            models[d] = b
            sig = np.abs(t[1:]) >= T_SIG
            r = {"基": vname, "阈值": thr, "模型": tag, "域": d, "特征数": len(use), "筛后两两相关中位": float(np.median(c[iu])), "训练事件": int(trm.sum()), "显著个数": int(sig.sum())}
            for yr in TESTS:
                tem = dm[d] & inwin[yr]
                pred = b[0] + Z[tem] @ b[1:]
                r[f"{yr}秩相关"] = rank_corr(pred, Y[d][tem])
                for mk in ("SZ", "SH"):
                    k = tem & (ev["mk"] == mk).to_numpy()
                    r[f"{yr}秩相关_{mk}"] = rank_corr(b[0] + Z[k] @ b[1:], Y[d][k])
                if tag == "多特征" and thr is not None:
                    b2, _ = ols(Z[tem], Y[d][tem], day[tem])
                    r[f"{yr}显著特征同号占比"] = float((np.sign(b2[1:][sig]) == np.sign(b[1:][sig])).mean()) if sig.any() else np.nan
                    if thr == 0.7:
                        for j, f in enumerate(use):
                            coef_rows.append({"基": vname, "域": d, "特征": names[f], "年": yr, "训练系数": b[1 + j], "训练t": t[1 + j], "检验年重估系数": b2[1 + j]})
            rows.append(r)
        if tag == "多特征":
            for yr in TESTS:
                for dj in DOMAINS:
                    tem = dm[dj] & inwin[yr]
                    for dk in DOMAINS:
                        cross_rows.append({"基": vname, "阈值": thr, "年": yr, "模型的域": dk, "被预测的域": dj, "秩相关": rank_corr(models[dk][0] + Z[tem] @ models[dk][1:], Y[dj][tem])})

    run("基准(两个成交金额)", None, M, FEATS, base, "基准")
    for vname, (X, names) in variants.items():
        Xtr = X[intr]
        live = np.flatnonzero((Xtr.std(axis=0) > 1e-9) & ((Xtr != 0).mean(axis=0) >= MIN_NZ))
        c = np.abs(np.corrcoef(Xtr[:, live].T)); iu = np.triu_indices_from(c, 1)
        info[f"两两相关_{vname}"] = {"可用特征数": len(live), "中位": float(np.median(c[iu])), "超过0.5的占比": float((c[iu] > 0.5).mean()), "超过0.7的占比": float((c[iu] > 0.7).mean())}
        for thr in THRS + (None,):
            if thr is None and vname == "合并":
                continue
            use = list(live) if thr is None else screen(Xtr, thr)
            info["筛后"][f"{vname}_{thr}"] = [names[j] for j in use]
            run(vname, thr, X, names, use, "多特征")
            print(f"  {vname} 阈值 {thr}: {len(use)} 个特征", flush=True)
    pd.DataFrame(rows).to_csv(OUT / "e20_fit.csv", index=False)
    pd.DataFrame(coef_rows).to_csv(OUT / "e20_coef.csv", index=False)
    pd.DataFrame(cross_rows).to_csv(OUT / "e20_cross.csv", index=False)
    (OUT / "e20_info.json").write_text(json.dumps(info, ensure_ascii=False, indent=1), encoding="utf-8")
    report2()


def report2() -> None:
    pd.set_option("display.width", 260); pd.set_option("display.max_columns", 40); pd.set_option("display.max_rows", 200)
    res, cr = pd.read_csv(OUT / "e20_fit.csv"), pd.read_csv(OUT / "e20_cross.csv")
    info = json.loads((OUT / "e20_info.json").read_text(encoding="utf-8"))
    res["阈值"], cr["阈值"] = res["阈值"].fillna(1.0), cr["阈值"].fillna(1.0)        # 1.0 = 不筛除
    print("事件:", info["事件"], "训练事件:", info["训练事件"])
    for k, v in info.items():
        if k.startswith("两两相关"):
            print(k, v)
    own = []
    for (v, thr, yr), g in cr.groupby(["基", "阈值", "年"]):
        p = g.pivot(index="模型的域", columns="被预测的域", values="秩相关").reindex(index=DOMAINS, columns=DOMAINS)
        diag = np.diag(p.to_numpy()); off = (p.to_numpy().sum(axis=0) - diag) / 7
        own.append({"基": v, "阈值": thr, "年": yr, "对角平均": diag.mean(), "非对角平均": off.mean(), "本域高出": (diag - off).mean()})
    own = pd.DataFrame(own).pivot(index=["基", "阈值"], columns="年")
    g = res.groupby(["基", "阈值"])[["特征数", "筛后两两相关中位", "显著个数", "2024秩相关", "2025秩相关", "2024秩相关_SZ", "2024秩相关_SH", "2024显著特征同号占比", "2025显著特征同号占比"]].mean()
    g["2024本域高出"], g["2025本域高出"], g["2024非对角平均"] = own[("本域高出", 2024)], own[("本域高出", 2025)], own[("非对角平均", 2024)]
    print("\n8 个域平均 (Y = 占当日成交比例的对数; 阈值 1.0 = 不筛除):"); print(g.round(3).to_string())
    for v in ("总量", "构成"):
        m = res[(res["基"] == v) & (res["阈值"] == 0.7)].set_index("域")
        print(f"\n{v}, 阈值 0.7 逐域:"); print(m[["训练事件", "特征数", "显著个数", "2024秩相关", "2025秩相关", "2024秩相关_SZ", "2024秩相关_SH", "2024显著特征同号占比", "2025显著特征同号占比"]].round(3).to_string())
        p = cr[(cr["基"] == v) & (cr["阈值"] == 0.7) & (cr["年"] == 2024)].pivot(index="模型的域", columns="被预测的域", values="秩相关").reindex(index=DOMAINS, columns=DOMAINS)
        print("2024 交叉 (行 = 用哪个域的模型, 列 = 预测哪个域):"); print(p.round(2).to_string())


# ───────────────────────── 五 定型 (SPEC §4.24, E21): 精确占比 + 不筛除 + 显著性检验 ─────────────────────────
PART = np.flatnonzero(DEN >= 0)                       # 136 个分档特征 (单个方向内)
LAG = 20
SHARE_FEATS = [f"{s_}·{BASE[j]}·占比" for s_ in ("买方", "卖方") for j in PART]


def _resid(x: np.ndarray, d: int) -> tuple[np.ndarray, np.ndarray, np.ndarray] | None:
    """某只股票 x = [天, 16, 143] 在第 d 天: 总量残差、占比残差 (各自全天加总, 按方向) 与每个方向有值的半小时数。"""
    if d < MIN_REF:
        return None
    cur, hist = x[d], x[max(d - REF, 0):d]
    bad = (np.isfinite(hist[..., 0]).sum(axis=0) < MIN_REF) | ~np.isfinite(cur[:, 0])        # [16] 半小时块是否不可用 (块内各特征同时有值或同时缺失)
    with np.errstate(all="ignore"):
        rt = cur - np.nanmedian(hist, axis=0)
        rs = (cur[:, PART] - cur[:, DEN[PART]]) - np.nanmedian(hist[:, :, PART] - hist[:, :, DEN[PART]], axis=0)
    rt[bad], rs[bad] = 0.0, 0.0
    rt, rs = np.nan_to_num(rt), np.nan_to_num(rs)
    return rt.reshape(2, NB, NF).sum(axis=1), rs.reshape(2, NB, len(PART)).sum(axis=1), (~bad).reshape(2, NB).sum(axis=1)


def _event2_chunk(args: tuple):
    praw, a, b, ev = args
    x = np.asarray(np.load(praw, mmap_mode="r")[:, a:b]).astype(np.float64)
    n = len(ev)
    out = {k: np.zeros((n, 2, w), np.float32) for k, w in (("t", NF), ("r", len(PART)), ("lt", NF), ("lr", len(PART)))}
    nb, lnb = np.zeros((n, 2), np.int8), np.zeros((n, 2), np.int8)
    for e, (d, i) in enumerate(ev):
        r = _resid(x[:, i - a], d)
        if r is not None:
            out["t"][e], out["r"][e], nb[e] = r
        r = _resid(x[:, i - a], d - LAG)
        if r is not None:
            out["lt"][e], out["lr"][e], lnb[e] = r
    return ev, out, nb, lnb


def build_events2(market: str) -> None:
    meta = json.loads((OUT / f"raw3_{market}.json").read_text(encoding="utf-8"))
    ds, codes = meta["days"], meta["codes"]
    praw = str(OUT / f"raw3_{market}.npy")
    N = len(codes)
    t0 = time.time()
    rq, ths, amt, to, listed = seats(market, ds)
    pos = pd.Index(ths).get_indexer(codes)
    today = to.reindex(pd.to_datetime(ds)).to_numpy()[:, pos]
    dd, ii = np.nonzero(listed.to_numpy()[:, pos])
    jobs = []
    for a in range(0, N, CHUNK):
        m = (ii >= a) & (ii < a + CHUNK)
        if m.any():
            jobs.append((praw, a, min(a + CHUNK, N), np.stack([dd[m], ii[m]], axis=1)))
    parts = []
    with Pool(PROCS) as pool:
        for k, r in enumerate(pool.imap_unordered(_event2_chunk, jobs)):
            parts.append(r)
            if k % 10 == 0:
                print(f"  [{market}] 事件 {k + 1}/{len(jobs)} 批, {time.time() - t0:.0f}s", flush=True)
    ev = np.concatenate([p_[0] for p_ in parts])
    nb, lnb = np.concatenate([p_[2] for p_ in parts]), np.concatenate([p_[3] for p_ in parts])
    df = pd.DataFrame({"date": pd.to_datetime(np.array(ds)[ev[:, 0]]), "thscode": np.array(codes)[ev[:, 1]], "mk": market, "nbar": nb.min(axis=1), "nbar_lag": lnb.min(axis=1),
                       "turnover": today[ev[:, 0], ev[:, 1]]})
    for d in DOMAINS:
        df[d] = np.nan_to_num(amt[d].to_numpy(dtype=float)[:, pos][ev[:, 0], ev[:, 1]])
    blocks = [df]
    for k, names in (("t", FEATS), ("r", SHARE_FEATS), ("lt", FEATS), ("lr", SHARE_FEATS)):
        blocks.append(pd.DataFrame(np.concatenate([p_[1][k] for p_ in parts]).reshape(len(ev), -1), columns=[f"{k}|{f}" for f in names]))
    df = pd.concat(blocks, axis=1)
    df = df[df["nbar"] >= 4].sort_values(["date", "thscode"]).reset_index(drop=True)
    df.to_parquet(OUT / f"ev2_{market}.parquet", index=False)
    print(f"[{market}] 事件表 {len(df)} 行, 其中 20 日前也有值的 {int((df['nbar_lag'] >= 4).sum())} 行, {time.time() - t0:.0f}s", flush=True)
    old = pd.read_parquet(OUT / f"ev_{market}.parquet", columns=["date", "thscode"] + [f"m|{f}" for f in FEATS[:20]])
    j = df.merge(old, on=["date", "thscode"])
    print(f"[{market}] 与 E19 事件表核对 (前 20 个总量残差的最大差): {max(float((j[f't|{f}'] - j[f'm|{f}']).abs().max()) for f in FEATS[:20]):.2e}, 共同行 {len(j)}", flush=True)


def auc(score: np.ndarray, label: np.ndarray) -> float:
    """任取一个「在」的、一个「不在」的, 「在」的那个分数更高的概率。"""
    ok = np.isfinite(score)
    score, label = score[ok], label[ok]
    n1, n0 = int(label.sum()), int((~label).sum())
    if n1 < 10 or n0 < 10:
        return np.nan
    r = pd.Series(score).rank().to_numpy()
    return float((r[label].sum() - n1 * (n1 + 1) / 2) / (n1 * n0))


def fit3() -> None:
    from scipy.stats import kendalltau
    ev = pd.concat([pd.read_parquet(OUT / f"ev2_{mk}.parquet") for mk in ("SZ", "SH")], ignore_index=True)
    ev = ev[np.isfinite(ev["turnover"]) & (ev["turnover"] > 0)].sort_values(["date", "thscode"]).reset_index(drop=True)
    day, month = ev["date"].to_numpy(), ev["date"].dt.strftime("%Y-%m").to_numpy()
    intr = ((ev["date"] >= TRAIN[0]) & (ev["date"] <= TRAIN[1])).to_numpy()
    inwin = {yr: ((ev["date"] >= w[0]) & (ev["date"] <= w[1])).to_numpy() for yr, w in TESTS.items()}
    test_all = inwin["2024"] | inwin["2025"]
    has_lag = (ev["nbar_lag"] >= 4).to_numpy()
    T, R = ev[[f"t|{f}" for f in FEATS]].to_numpy(np.float64), ev[[f"r|{f}" for f in SHARE_FEATS]].to_numpy(np.float64)
    LT, LR = ev[[f"lt|{f}" for f in FEATS]].to_numpy(np.float64), ev[[f"lr|{f}" for f in SHARE_FEATS]].to_numpy(np.float64)
    lvl = [j + o for o in (0, NF) for j in range(7)]
    fill = [FEATS.index("买方·成交金额"), FEATS.index("卖方·成交金额")]
    lv_names = [FEATS[j] for j in lvl]
    variants = {
        "只看当日放量": (T[:, fill], LT[:, fill], [FEATS[j] for j in fill], 0.0),
        "只用总量": (T, LT, FEATS, 0.0),
        "合计+占比": (np.hstack([T[:, lvl], R]), np.hstack([LT[:, lvl], LR]), lv_names + SHARE_FEATS, 0.0),
        "总量+占比": (np.hstack([T, R]), np.hstack([LT, LR]), FEATS + SHARE_FEATS, 0.0),
        "总量+占比(小岭惩罚)": (np.hstack([T, R]), np.hstack([LT, LR]), FEATS + SHARE_FEATS, 1e-3),
    }
    Y = {d: np.where(ev[d] > 0, np.log(ev[d].clip(lower=1).to_numpy(dtype=float) / ev["turnover"].to_numpy(dtype=float)), np.nan) for d in DOMAINS}
    dm = {d: (ev[d] > 0).to_numpy() for d in DOMAINS}
    rows, coef_rows, single_rows, month_rows = [], [], [], []
    for vname, (X, XL, names, lam) in variants.items():
        Xtr = X[intr]
        live = np.flatnonzero((Xtr.std(axis=0) > 1e-9) & ((Xtr != 0).mean(axis=0) >= MIN_NZ))
        mu, sd = Xtr[:, live].mean(axis=0), Xtr[:, live].std(axis=0)
        Z, ZL = (X[:, live] - mu) / sd, (XL[:, live] - mu) / sd
        for d in DOMAINS:
            trm = dm[d] & intr
            if lam > 0:
                zc, yc = Z[trm] - Z[trm].mean(axis=0), Y[d][trm] - Y[d][trm].mean()
                w = np.linalg.solve(zc.T @ zc + lam * trm.sum() * np.eye(len(live)), zc.T @ yc)
                b, t = np.concatenate([[Y[d][trm].mean() - Z[trm].mean(axis=0) @ w], w]), np.full(len(live) + 1, np.nan)
            else:
                b, t = ols(Z[trm], Y[d][trm], day[trm])
            pred, predL = b[0] + Z @ b[1:], b[0] + ZL @ b[1:]
            sig = np.abs(t[1:]) >= T_SIG
            r = {"模型": vname, "域": d, "特征数": len(live), "训练事件": int(trm.sum()), "显著个数": int(np.nansum(sig))}
            for yr in TESTS:
                tem = dm[d] & inwin[yr]
                y = Y[d][tem]
                r[f"{yr}事件"] = int(tem.sum())
                r[f"{yr}秩相关"] = rank_corr(pred[tem], y)
                r[f"{yr}排对概率"] = float((1 + kendalltau(pred[tem], y).statistic) / 2)
                r[f"{yr}样本外解释"] = float(1 - ((y - pred[tem]) ** 2).sum() / ((y - y.mean()) ** 2).sum())
                q = pd.qcut(pd.Series(pred[tem]).rank(method="first"), 5, labels=False).to_numpy()
                r[f"{yr}最高组是最低组的几倍"] = float(np.exp(y[q == 4].mean() - y[q == 0].mean()))
                k = tem & has_lag
                r[f"{yr}秩相关(有20日前特征的子集)"] = rank_corr(pred[k], Y[d][k])
                r[f"{yr}秩相关(换成20日前的特征)"] = rank_corr(predL[k], Y[d][k])
                r[f"{yr}在不在猜对率"] = auc(pred[inwin[yr]], dm[d][inwin[yr]])
                kk = inwin[yr] & has_lag
                r[f"{yr}在不在猜对率(换成20日前的特征)"] = auc(predL[kk], dm[d][kk])
                if lam == 0 and len(live) > 2:
                    b2, _ = ols(Z[tem], y, day[tem])
                    r[f"{yr}显著特征同号占比"] = float((np.sign(b2[1:][sig]) == np.sign(b[1:][sig])).mean()) if sig.any() else np.nan
            ms = []
            for m in sorted(set(month[test_all])):
                k = dm[d] & (month == m)
                if k.sum() >= 20:
                    ms.append(rank_corr(pred[k], Y[d][k]))
                    month_rows.append({"模型": vname, "域": d, "月": m, "事件": int(k.sum()), "秩相关": ms[-1]})
            ms = np.array(ms)
            r["月数"], r["为正的月数"], r["月均秩相关"], r["月最小"] = len(ms), int((ms > 0).sum()), float(ms.mean()), float(ms.min())
            r["按月t"] = float(ms.mean() / (ms.std(ddof=1) / np.sqrt(len(ms))))
            rows.append(r)
            if vname == "总量+占比":
                for j, f in enumerate(live):
                    coef_rows.append({"域": d, "特征": names[f], "训练系数": b[1 + j], "训练t": t[1 + j]})
                y_tr = Y[d][trm]
                def cr(mask):   # 每个特征单独与 Y 的相关
                    z, y_ = Z[mask], Y[d][mask]
                    zc, yc = z - z.mean(axis=0), y_ - y_.mean()
                    return (zc * yc[:, None]).sum(axis=0) / np.sqrt((zc ** 2).sum(axis=0) * (yc ** 2).sum() + 1e-30)
                r0, r1, r2 = cr(trm), cr(dm[d] & inwin["2024"]), cr(dm[d] & inwin["2025"])
                n = trm.sum()
                for j, f in enumerate(live):
                    single_rows.append({"域": d, "特征": names[f], "训练相关": r0[j], "训练t": r0[j] * np.sqrt(n - 2) / np.sqrt(1 - r0[j] ** 2), "2024相关": r1[j], "2025相关": r2[j]})
        print(f"  {vname}: {len(live)} 个特征", flush=True)
    pd.DataFrame(rows).to_csv(OUT / "e21_fit.csv", index=False)
    pd.DataFrame(coef_rows).to_csv(OUT / "e21_coef.csv", index=False)
    pd.DataFrame(single_rows).to_csv(OUT / "e21_single.csv", index=False)
    pd.DataFrame(month_rows).to_csv(OUT / "e21_month.csv", index=False)
    report3()


def report3() -> None:
    pd.set_option("display.width", 280); pd.set_option("display.max_columns", 60); pd.set_option("display.max_rows", 200)
    res = pd.read_csv(OUT / "e21_fit.csv")
    num = [c for c in res.columns if c not in ("模型", "域")]
    print("8 个域平均:"); print(res.groupby("模型", sort=False)[num].mean().round(3).T.to_string())
    for v in ("总量+占比", "总量+占比(小岭惩罚)", "只看当日放量"):
        print(f"\n{v} 逐域:"); print(res[res["模型"] == v].set_index("域")[num].round(3).T.to_string())
    sg = pd.read_csv(OUT / "e21_single.csv")
    sg["稳"] = (np.sign(sg["2024相关"]) == np.sign(sg["训练相关"])) & (np.sign(sg["2025相关"]) == np.sign(sg["训练相关"]))
    big = sg[sg["训练t"].abs() >= 2]
    print("\n单特征读法: 训练窗 |t| ≥ 2 的个数 / 其中 2024、2025 都同号的占比:")
    print(pd.DataFrame({"显著个数": big.groupby("域").size(), "两年都同号占比": big.groupby("域")["稳"].mean()}).reindex(DOMAINS).round(3).to_string())
    for d in DOMAINS:
        g = sg[(sg["域"] == d) & sg["稳"]].reindex(sg[(sg["域"] == d) & sg["稳"]]["训练t"].abs().sort_values(ascending=False).index).head(8)
        print(d, " | ".join(f"{r['特征']} {r['训练相关']:+.2f}/{r['2024相关']:+.2f}/{r['2025相关']:+.2f}" for _, r in g.iterrows()))


# ───────────────────────── 六 (SPEC §4.25, E22): 「上榜但不在前五」作为上限观测进入训练 ─────────────────────────
def refresh_amounts() -> None:
    """席位金额矩阵 2026-11-17 修正 (同榜多个机构席位求和) 后, 把两张事件表里的 8 个金额列换成矩阵现值, 并加上榜上最后一名的金额。"""
    from quant_core.matrix import MatrixAdapter
    ad = MatrixAdapter()
    names = {d: f"ricequant_cn_eq_stock_abnormal_seat_1d_{d}_amount" for d in DOMAINS + ["last_buy", "last_sell"]}
    mats = {d: ad.get_matrix(n) for d, n in names.items()}
    for mk in ("SZ", "SH"):
        f = OUT / f"ev2_{mk}.parquet"
        ev = pd.read_parquet(f)
        suffix = S.MARKETS[mk][0]
        rq = ev["thscode"].str[:6] + suffix
        for d, m in mats.items():
            ri, ci = m.index.get_indexer(ev["date"]), m.columns.get_indexer(rq)
            v = np.where((ri >= 0) & (ci >= 0), m.to_numpy(dtype=float)[np.clip(ri, 0, None), np.clip(ci, 0, None)], np.nan)
            if d in DOMAINS:
                old = ev[d].to_numpy(dtype=float)
                print(f"  [{mk}] {d}: 变了 {int((np.abs(np.nan_to_num(v) - old) > 1).sum())} / {int((old > 0).sum())} 个在榜事件; 在榜标签变了 {int(((np.nan_to_num(v) > 0) != (old > 0)).sum())}", flush=True)
                ev[d] = np.nan_to_num(v)
            else:
                ev[d] = v
        tmp = f.with_suffix(".tmp")
        ev.to_parquet(tmp, index=False)
        tmp.replace(f)
        print(f"[{mk}] 事件表金额已更新; 最后一名金额缺失 {int(ev['last_buy'].isna().sum())} / {int(ev['last_sell'].isna().sum())}", flush=True)


def tobit(Z: np.ndarray, y: np.ndarray, c: np.ndarray, obs: np.ndarray, lam: float, b0: np.ndarray, s0: float) -> tuple[np.ndarray, float]:
    """带上限观测的线性回归: obs 的行按 y 的取值计入似然, 其余行按「y* < c」的概率计入。返回 (系数含截距, σ)。"""
    from scipy.optimize import minimize
    from scipy.special import log_ndtr
    n, p_ = Z.shape
    pen = lam * n / s0 ** 2
    yo, Zo, Zc, cc = y[obs], Z[obs], Z[~obs], c[~obs]

    def f(th: np.ndarray) -> tuple[float, np.ndarray]:
        a, b, ls = th[0], th[1:-1], th[-1]
        sg = np.exp(ls)
        zo = (yo - a - Zo @ b) / sg
        u = (cc - a - Zc @ b) / sg
        lphi = log_ndtr(u)
        ratio = np.exp(-0.5 * u * u - 0.5 * np.log(2 * np.pi) - lphi)        # φ(u) ÷ Φ(u)
        nll = len(yo) * ls + 0.5 * (zo ** 2).sum() - lphi.sum() + 0.5 * pen * (b ** 2).sum()
        go, gc = -zo / sg, ratio / sg                                         # 对 μ 的导数
        g = np.empty_like(th)
        g[0] = go.sum() + gc.sum()
        g[1:-1] = Zo.T @ go + Zc.T @ gc + pen * b
        g[-1] = len(yo) - (zo ** 2).sum() + (ratio * u).sum()
        return nll / n, g / n

    th0 = np.concatenate([b0, [np.log(s0)]])
    r = minimize(f, th0, jac=True, method="L-BFGS-B", options={"maxiter": 3000, "maxfun": 4000, "ftol": 1e-10, "gtol": 1e-7})
    return r.x[:-1], float(np.exp(r.x[-1]))


def fit4() -> None:
    from scipy.stats import kendalltau, norm
    ev = pd.concat([pd.read_parquet(OUT / f"ev2_{mk}.parquet") for mk in ("SZ", "SH")], ignore_index=True)
    ev = ev[np.isfinite(ev["turnover"]) & (ev["turnover"] > 0) & (ev["last_buy"] > 0) & (ev["last_sell"] > 0)].sort_values(["date", "thscode"]).reset_index(drop=True)
    month = ev["date"].dt.strftime("%Y-%m").to_numpy()
    intr = ((ev["date"] >= TRAIN[0]) & (ev["date"] <= TRAIN[1])).to_numpy()
    inwin = {yr: ((ev["date"] >= w[0]) & (ev["date"] <= w[1])).to_numpy() for yr, w in TESTS.items()}
    has_lag = (ev["nbar_lag"] >= 4).to_numpy()
    T, R = ev[[f"t|{f}" for f in FEATS]].to_numpy(np.float64), ev[[f"r|{f}" for f in SHARE_FEATS]].to_numpy(np.float64)
    LT, LR = ev[[f"lt|{f}" for f in FEATS]].to_numpy(np.float64), ev[[f"lr|{f}" for f in SHARE_FEATS]].to_numpy(np.float64)
    fill = [FEATS.index("买方·成交金额"), FEATS.index("卖方·成交金额")]
    variants = {"只看当日放量": (T[:, fill], LT[:, fill]), "总量+占比": (np.hstack([T, R]), np.hstack([LT, LR]))}
    to = ev["turnover"].to_numpy(dtype=float)
    rows, coef_rows = [], []
    names = FEATS + SHARE_FEATS
    for vname, (X, XL) in variants.items():
        Xtr = X[intr]
        live = np.flatnonzero((Xtr.std(axis=0) > 1e-9) & ((Xtr != 0).mean(axis=0) >= MIN_NZ))
        mu, sd = Xtr[:, live].mean(axis=0), Xtr[:, live].std(axis=0)
        Z, ZL = (X[:, live] - mu) / sd, (XL[:, live] - mu) / sd
        lam = 1e-3 if len(live) > 2 else 0.0
        for d in DOMAINS:
            side = d.split("_")[1]
            present = (ev[d] > 0).to_numpy()
            y = np.where(present, np.log(ev[d].clip(lower=1).to_numpy(dtype=float) / to), np.nan)
            c = np.log(ev[f"last_{side}"].to_numpy(dtype=float) / to)
            # 起点 (也是对照): 只用在榜事件的岭回归 (= E21 的做法)
            trp = intr & present
            zc, yc = Z[trp] - Z[trp].mean(axis=0), y[trp] - y[trp].mean()
            w = np.linalg.solve(zc.T @ zc + max(lam, 1e-9) * trp.sum() * np.eye(len(live)), zc.T @ yc)
            b_ols = np.concatenate([[y[trp].mean() - Z[trp].mean(axis=0) @ w], w])
            s0 = float(np.std(y[trp] - b_ols[0] - Z[trp] @ w))
            t0 = time.time()
            b_tb, sg = tobit(Z[intr], np.nan_to_num(y[intr]), c[intr], present[intr], lam, b_ols, s0)
            for mname, b in (("只用在榜事件", b_ols), ("加入不在榜的上限观测", b_tb)):
                pred, predL = b[0] + Z @ b[1:], b[0] + ZL @ b[1:]
                r = {"特征": vname, "训练方式": mname, "域": d, "特征数": len(live), "训练事件": int(intr.sum()), "其中在榜": int(trp.sum()), "σ": sg if mname.startswith("加入") else s0}
                for yr in TESTS:
                    w_ = inwin[yr]
                    tem = w_ & present
                    r[f"{yr}在榜事件"], r[f"{yr}全部上榜事件"] = int(tem.sum()), int(w_.sum())
                    r[f"{yr}在不在猜对率"] = auc(pred[w_], present[w_])
                    r[f"{yr}在不在猜对率(换成20日前的特征)"] = auc(predL[w_ & has_lag], present[w_ & has_lag])
                    r[f"{yr}在不在猜对率(用上最后一名金额)"] = auc(norm.cdf((pred[w_] - c[w_]) / (sg if mname.startswith("加入") else s0)), present[w_])
                    r[f"{yr}在不在猜对率(只用最后一名金额)"] = auc(-c[w_], present[w_])
                    r[f"{yr}多少_秩相关"] = rank_corr(pred[tem], y[tem])
                    r[f"{yr}多少_排对概率"] = float((1 + kendalltau(pred[tem], y[tem]).statistic) / 2)
                    r[f"{yr}多少_秩相关(换成20日前的特征)"] = rank_corr(predL[tem & has_lag], y[tem & has_lag])
                ms = np.array([auc(pred[month == m], present[month == m]) for m in sorted(set(month[inwin["2024"] | inwin["2025"]]))])
                ms = ms[np.isfinite(ms)]
                r["月数"], r["猜对率高于0.5的月数"], r["月最低猜对率"] = len(ms), int((ms > 0.5).sum()), float(ms.min())
                rows.append(r)
                if vname == "总量+占比" and mname.startswith("加入"):
                    for j, f in enumerate(live):
                        coef_rows.append({"域": d, "特征": names[f], "系数": b[1 + j], "只用在榜事件的系数": b_ols[1 + j]})
            print(f"  {vname} {d}: 在榜 {int(trp.sum())} / {int(intr.sum())}, σ {s0:.2f} → {sg:.2f}, {time.time() - t0:.0f}s", flush=True)
    pd.DataFrame(rows).to_csv(OUT / "e22_fit.csv", index=False)
    pd.DataFrame(coef_rows).to_csv(OUT / "e22_coef.csv", index=False)
    report4()


def report4() -> None:
    pd.set_option("display.width", 280); pd.set_option("display.max_columns", 60); pd.set_option("display.max_rows", 200)
    res = pd.read_csv(OUT / "e22_fit.csv")
    num = [c_ for c_ in res.columns if c_ not in ("特征", "训练方式", "域")]
    print("8 个域平均:"); print(res.groupby(["特征", "训练方式"], sort=False)[num].mean().round(3).T.to_string())
    for key in (("总量+占比", "加入不在榜的上限观测"), ("总量+占比", "只用在榜事件"), ("只看当日放量", "加入不在榜的上限观测")):
        m = res[(res["特征"] == key[0]) & (res["训练方式"] == key[1])].set_index("域")
        print(f"\n{key} 逐域:"); print(m[num].round(3).T.to_string())
    m = res[(res["特征"] == "总量+占比") & (res["训练方式"] == "加入不在榜的上限观测")].set_index("域")
    e = res[(res["特征"] == "总量+占比") & (res["训练方式"] == "只用在榜事件")].set_index("域")
    print("\n判据 (2024): 在不在 ≥0.60 的域数", int((m["2024在不在猜对率"] >= 0.60).sum()), "/ 8, 最低", round(float(m["2024在不在猜对率"].min()), 3),
          "; 多少: 平均", round(float(m["2024多少_秩相关"].mean()), 3), "对 只用在榜事件", round(float(e["2024多少_秩相关"].mean()), 3),
          "; 20 日前猜对率 <0.55 的域数", int((m["2024在不在猜对率(换成20日前的特征)"] < 0.55).sum()))


# ───────────────────────── 七 (SPEC §4.26, E23): 定型 —— 两个读数各用各的模型 ─────────────────────────
def readout() -> None:
    ev = pd.concat([pd.read_parquet(OUT / f"ev2_{mk}.parquet") for mk in ("SZ", "SH")], ignore_index=True)
    ev = ev[np.isfinite(ev["turnover"]) & (ev["turnover"] > 0) & (ev["last_buy"] > 0) & (ev["last_sell"] > 0)].sort_values(["date", "thscode"]).reset_index(drop=True)
    intr = ((ev["date"] >= TRAIN[0]) & (ev["date"] <= TRAIN[1])).to_numpy()
    X = np.hstack([ev[[f"t|{f}" for f in FEATS]].to_numpy(np.float64), ev[[f"r|{f}" for f in SHARE_FEATS]].to_numpy(np.float64)])
    names = FEATS + SHARE_FEATS
    Xtr = X[intr]
    live = np.flatnonzero((Xtr.std(axis=0) > 1e-9) & ((Xtr != 0).mean(axis=0) >= MIN_NZ))
    mu, sd = Xtr[:, live].mean(axis=0), Xtr[:, live].std(axis=0)
    Z = (X[:, live] - mu) / sd
    to = ev["turnover"].to_numpy(dtype=float)
    out = ev[["date", "thscode", "mk"]].copy()
    out["训练窗内"] = intr
    coef_in, coef_amt, sig = {}, {}, {}
    for d in DOMAINS:
        side = d.split("_")[1]
        present = (ev[d] > 0).to_numpy()
        y = np.where(present, np.log(ev[d].clip(lower=1).to_numpy(dtype=float) / to), np.nan)
        c = np.log(ev[f"last_{side}"].to_numpy(dtype=float) / to)
        trp = intr & present
        zc, yc = Z[trp] - Z[trp].mean(axis=0), y[trp] - y[trp].mean()
        w = np.linalg.solve(zc.T @ zc + 1e-3 * trp.sum() * np.eye(len(live)), zc.T @ yc)
        b_amt = np.concatenate([[y[trp].mean() - Z[trp].mean(axis=0) @ w], w])
        s0 = float(np.std(y[trp] - b_amt[0] - Z[trp] @ w))
        b_in, sg = tobit(Z[intr], np.nan_to_num(y[intr]), c[intr], present[intr], 1e-3, b_amt, s0)
        coef_in[d], coef_amt[d], sig[d] = b_in, b_amt, sg
        out[f"{d}|在不在读数"] = b_in[0] + Z @ b_in[1:]
        out[f"{d}|多少读数"] = b_amt[0] + Z @ b_amt[1:]
        out[f"{d}|实际在榜"] = present
        out[f"{d}|实际占比对数"] = y
        print(f"  {d}: 在榜 {int(trp.sum())} / {int(intr.sum())}", flush=True)
    out.to_parquet(OUT / "e23_readout.parquet", index=False)
    np.savez(OUT / "e23_model.npz", live=live, mu=mu, sd=sd, names=np.array(names, dtype=object)[live].astype(str), domains=np.array(DOMAINS),
             coef_in=np.stack([coef_in[d] for d in DOMAINS]), coef_amt=np.stack([coef_amt[d] for d in DOMAINS]), sigma=np.array([sig[d] for d in DOMAINS]),
             train=np.array(TRAIN), note="读数 = coef[0] + ((X[live] − mu) ÷ sd) @ coef[1:]; X = 全天 8 个半小时的 ln(今天 ÷ 平常) 之和 (总量 + 精确占比)")
    report5()


def report5() -> None:
    pd.set_option("display.width", 260); pd.set_option("display.max_columns", 40)
    r = pd.read_parquet(OUT / "e23_readout.parquet")
    yr = r["date"].dt.year.to_numpy()
    rows = []
    for d in DOMAINS:
        row = {"域": d}
        for y in (2024, 2025):
            k = yr == y
            p = r[f"{d}|实际在榜"].to_numpy()
            row[f"{y}在不在猜对率"] = auc(r[f"{d}|在不在读数"].to_numpy()[k], p[k])
            row[f"{y}多少排序相关"] = rank_corr(r[f"{d}|多少读数"].to_numpy()[k & p], r[f"{d}|实际占比对数"].to_numpy()[k & p])
            row[f"{y}两个读数的相关(全部上榜)"] = rank_corr(r[f"{d}|在不在读数"].to_numpy()[k], r[f"{d}|多少读数"].to_numpy()[k])
        rows.append(row)
    print(pd.DataFrame(rows).set_index("域").round(3).to_string())
    for y in (2024, 2025):
        k = yr == y
        m = pd.DataFrame({dj: {dk: auc(r[f"{dk}|在不在读数"].to_numpy()[k], r[f"{dj}|实际在榜"].to_numpy()[k]) for dk in DOMAINS} for dj in DOMAINS})
        print(f"\n{y} 用哪个域的「在不在」读数 (行) 去区分哪个域在不在 (列):"); print(m.round(2).to_string())
        diag = np.diag(m.to_numpy()); off = (m.to_numpy().sum(axis=0) - diag) / 7
        print("本域读数:", np.round(diag, 2).tolist()); print("其他 7 个域的读数平均:", np.round(off, 2).tolist())
        cc = pd.DataFrame({d: r.loc[k, f"{d}|实际在榜"].astype(float) for d in DOMAINS}).corr()
        if y == 2024:
            print("实际在榜与否的两两相关 (2024):"); print(cc.round(2).to_string())


# ───────────────────────── 八 (SPEC §4.27, E24): 全 A 每日强度, 按年滚动 ─────────────────────────
START_ALL, END_ALL = "20200102", "20261022"          # §4.33 (E32): 原 2021-08-02 ~ 2026-03-31
SEAT_LO, SEAT_HI = "2020-01-01", "2026-10-31"      # 席位 / 成交额矩阵读取区间
OUT_LO = "2022-01-01"                              # 强度输出起点 (原 2023-01-01)


def build_raw_all(market: str) -> None:
    """全 A (第一层出现过的全部股票, 含科创板) 的原始总量面板, 2020-01-02 ~ 2026-10-22。"""
    OUT.mkdir(parents=True, exist_ok=True)
    ds = all_days(market, START_ALL, END_ALL)
    codes = [r[0] for r in duckdb.sql(f"SELECT DISTINCT thscode FROM read_parquet('{C.GRID}/size/size_{market}_*.parquet') ORDER BY 1").fetchall()]
    shape = (len(ds), len(codes), 2 * NB, NF)
    path = OUT / f"raw4_{market}.npy"
    m = np.lib.format.open_memmap(path, mode="w+", dtype=np.float32, shape=shape)
    del m
    (OUT / f"raw4_{market}.json").write_text(json.dumps({"market": market, "days": ds, "codes": codes, "feats": BASE, "layout": "[day, code, side*8+block, feat]"}, ensure_ascii=False), encoding="utf-8")
    t0 = time.time()
    with Pool(PROCS) as pool:
        for n, _ in enumerate(pool.imap_unordered(raw_day, [(str(path), k, d, market, codes) for k, d in enumerate(ds)], chunksize=4)):
            if n % 100 == 0:
                print(f"  [{market}] 读入 {n + 1}/{len(ds)}, {time.time() - t0:.0f}s", flush=True)
    print(f"[{market}] 全 A 原始总量 {shape} 读入完成, {time.time() - t0:.0f}s, {path.stat().st_size / 1e9:.1f} GB", flush=True)


NX = 2 * NF + 2 * len(PART)          # 558 = 两个方向 × (143 个总量 + 136 个占比)
XNAMES = FEATS + SHARE_FEATS


def _xall_code(x: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """一只股票 x = [天, 16, 143] (ln(1 + 总量)) → 每天的 558 个特征 (全天加总的残差) 与买卖两个方向里较少的有值半小时数。"""
    D = x.shape[0]
    flat = x.reshape(D, -1).astype(np.float64)
    rt = flat - pd.DataFrame(flat).shift(1).rolling(REF, min_periods=MIN_REF).median().to_numpy()
    sh = (x[:, :, PART] - x[:, :, DEN[PART]]).reshape(D, -1).astype(np.float64)
    rs = sh - pd.DataFrame(sh).shift(1).rolling(REF, min_periods=MIN_REF).median().to_numpy()
    rt, rs = rt.reshape(D, 2 * NB, NF), rs.reshape(D, 2 * NB, len(PART))
    bad = ~np.isfinite(rt[:, :, 0])                                   # 当日该半小时缺失, 或此前 60 日里有值的不足 20 日
    rt, rs = np.nan_to_num(rt), np.nan_to_num(rs)
    rt[bad], rs[bad] = 0.0, 0.0
    t2, r2 = rt.reshape(D, 2, NB, NF).sum(axis=2), rs.reshape(D, 2, NB, len(PART)).sum(axis=2)
    feat = np.concatenate([t2.reshape(D, -1), r2.reshape(D, -1)], axis=1).astype(np.float32)
    return feat, (~bad).reshape(D, 2, NB).sum(axis=2).min(axis=1).astype(np.int8)


def _xall_chunk(args: tuple) -> int:
    praw, px, pnb, a, b = args
    raw = np.load(praw, mmap_mode="r")
    X, NBm = np.load(px, mmap_mode="r+"), np.load(pnb, mmap_mode="r+")
    for i in range(a, b):
        X[i], NBm[i] = _xall_code(np.asarray(raw[:, i]))
    X.flush(); NBm.flush()
    return b - a


def build_xall(market: str) -> None:
    meta = json.loads((OUT / f"raw4_{market}.json").read_text(encoding="utf-8"))
    D, N = len(meta["days"]), len(meta["codes"])
    praw, px, pnb = str(OUT / f"raw4_{market}.npy"), str(OUT / f"xall_{market}.npy"), str(OUT / f"xall_nb_{market}.npy")
    for path, dt, shape in ((px, np.float32, (N, D, NX)), (pnb, np.int8, (N, D))):
        m = np.lib.format.open_memmap(path, mode="w+", dtype=dt, shape=shape)
        del m
    t0, done_ = time.time(), 0
    with Pool(PROCS) as pool:
        for k in pool.imap_unordered(_xall_chunk, [(praw, px, pnb, a, min(a + 10, N)) for a in range(0, N, 10)]):
            done_ += k
            if done_ % 200 < 10:
                print(f"  [{market}] {done_}/{N} 只, {time.time() - t0:.0f}s", flush=True)
    nbm = np.load(pnb, mmap_mode="r")
    print(f"[{market}] 全部票-日的特征 [{N} 只, {D} 天, {NX}] 完成, {time.time() - t0:.0f}s; 可算强度的票-日占比 {float((np.asarray(nbm) >= 4).mean()):.3f}", flush=True)


ROLL = {"2022": ("2020-01-01", "2021-12-31"), "2023": ("2021-01-01", "2022-12-31"), "2024": ("2022-01-01", "2023-12-31"), "2025": ("2023-01-01", "2024-12-31"), "2026": ("2024-01-01", "2025-12-31")}   # 应用年 ← 训练窗


def roll() -> None:
    """按年滚动: 过去 2 年的上榜票-日训练 (带上限观测的回归) → 应用到下一年的全部票-日 → 8 张强度表。"""
    from quant_core.data.adapter.cache_writer import CacheWriter
    from quant_core.matrix import MatrixAdapter
    ad = MatrixAdapter()
    t0 = time.time()
    keys = DOMAINS + ["last_buy", "last_sell"]
    mats = {k: S._wide(ad, f"ricequant_cn_eq_stock_abnormal_seat_1d_{k}_amount", SEAT_LO, SEAT_HI) for k in keys}
    mats["turnover"] = S._wide(ad, S.STATE["turnover_amt"], SEAT_LO, SEAT_HI)
    M = {}
    for mk in ("SZ", "SH"):
        meta = json.loads((OUT / f"raw4_{mk}.json").read_text(encoding="utf-8"))
        days, codes = pd.to_datetime(meta["days"]), meta["codes"]
        rq = [c_[:6] + S.MARKETS[mk][0] for c_ in codes]
        w = {k: m.reindex(index=days, columns=rq).to_numpy(dtype=float).T for k, m in mats.items()}          # [股票, 天]
        nb = np.asarray(np.load(OUT / f"xall_nb_{mk}.npy", mmap_mode="r"))
        ok = nb >= 4
        listed = ok & (w["last_buy"] > 0) & (w["last_sell"] > 0) & (w["turnover"] > 0)
        M[mk] = {"days": days, "rq": rq, "w": w, "ok": ok, "listed": listed, "X": np.load(OUT / f"xall_{mk}.npy", mmap_mode="r")}
        print(f"[{mk}] {len(codes)} 只 × {len(days)} 天; 可算强度的票-日 {int(ok.sum())}; 其中上了单日榜 {int(listed.sum())}; {time.time() - t0:.0f}s", flush=True)

    def events(lo: str, hi: str) -> dict:
        """某时间段内两市的上榜票-日: 特征与 8 个域的 (在榜, y, 上限)。"""
        xs, cols = [], {k: [] for k in keys + ["turnover"]}
        for mk in ("SZ", "SH"):
            m = M[mk]
            dsel = (m["days"] >= lo) & (m["days"] <= hi)
            ii, dd = np.nonzero(m["listed"] & dsel[None, :])
            o = np.lexsort((dd, ii))
            ii, dd = ii[o], dd[o]
            xs.append(np.stack([np.asarray(m["X"][i, d]) for i, d in zip(ii, dd)]).astype(np.float64) if len(ii) else np.zeros((0, NX)))
            for k in cols:
                cols[k].append(m["w"][k][ii, dd])
        out = {k: np.concatenate(v) for k, v in cols.items()}
        out["X"] = np.concatenate(xs)
        return out

    preds = {mk: {d: np.full(M[mk]["ok"].shape, np.nan, np.float32) for d in DOMAINS} for mk in M}       # ln(强度)
    rows = []
    for year, (lo, hi) in ROLL.items():
        tr, te = events(lo, hi), events(f"{year}-01-01", f"{year}-12-31")
        live = np.flatnonzero((tr["X"].std(axis=0) > 1e-9) & ((tr["X"] != 0).mean(axis=0) >= MIN_NZ))
        mu, sd = tr["X"][:, live].mean(axis=0), tr["X"][:, live].std(axis=0)
        Z, Zt = (tr["X"][:, live] - mu) / sd, (te["X"][:, live] - mu) / sd
        B = np.zeros((len(DOMAINS), len(live) + 1))
        for j, d in enumerate(DOMAINS):
            side = d.split("_")[1]
            pres = np.nan_to_num(tr[d]) > 0
            y = np.where(pres, np.log(np.clip(np.nan_to_num(tr[d]), 1, None) / tr["turnover"]), 0.0)
            c = np.log(tr[f"last_{side}"] / tr["turnover"])
            zc, yc = Z[pres] - Z[pres].mean(axis=0), y[pres] - y[pres].mean()
            w0 = np.linalg.solve(zc.T @ zc + 1e-3 * pres.sum() * np.eye(len(live)), zc.T @ yc)
            b0 = np.concatenate([[y[pres].mean() - Z[pres].mean(axis=0) @ w0], w0])
            s0 = float(np.std(y[pres] - b0[0] - Z[pres] @ w0))
            B[j], sg = tobit(Z, y, c, pres, 1e-3, b0, s0)
            pt = B[j][0] + Zt @ B[j][1:]
            pres_t = np.nan_to_num(te[d]) > 0
            yt = np.log(np.clip(np.nan_to_num(te[d]), 1, None) / te["turnover"])
            rows.append({"应用年": year, "训练窗": f"{lo} ~ {hi}", "域": d, "训练上榜票-日": len(y), "其中该类在榜": int(pres.sum()), "可用特征数": len(live),
                         "检验上榜票-日": len(pt), "检验该类在榜": int(pres_t.sum()), "在榜内排序相关": rank_corr(pt[pres_t], yt[pres_t]), "在不在猜对率": auc(pt, pres_t),
                         "强度中位(在榜)": float(np.exp(np.median(pt[pres_t]))), "强度中位(上榜但不在前五)": float(np.exp(np.median(pt[~pres_t]))), "实际占比中位(在榜)": float(np.exp(np.median(yt[pres_t])))})
        np.savez(OUT / f"e24_model_{year}.npz", live=live, mu=mu, sd=sd, names=np.array(XNAMES, dtype=object)[live].astype(str), domains=np.array(DOMAINS), coef=B, train=np.array([lo, hi]))
        for mk in ("SZ", "SH"):                                                                          # 应用到当年的全部票-日
            m = M[mk]
            dsel = np.flatnonzero((m["days"] >= f"{year}-01-01") & (m["days"] <= f"{year}-12-31"))
            if not len(dsel):
                continue
            d0, d1 = dsel[0], dsel[-1] + 1
            for a in range(0, len(m["rq"]), 400):
                x = np.asarray(m["X"][a:a + 400, d0:d1]).astype(np.float64)[:, :, live]
                p_ = ((x - mu) / sd) @ B[:, 1:].T + B[:, 0]                                              # [股票, 天, 8]
                okc = m["ok"][a:a + 400, d0:d1]
                for j, d in enumerate(DOMAINS):
                    preds[mk][d][a:a + 400, d0:d1] = np.where(okc, p_[:, :, j], np.nan)
            nl = m["ok"][:, d0:d1] & ~m["listed"][:, d0:d1]
            for j, d in enumerate(DOMAINS):
                rows.append({"应用年": year, "域": d, "市场": mk, "未上榜票-日": int(nl.sum()), "强度中位(未上榜)": float(np.exp(np.nanmedian(preds[mk][d][:, d0:d1][nl])))})
        print(f"[{year}] 训练 {len(tr['X'])} 个上榜票-日 → 应用完成, {time.time() - t0:.0f}s", flush=True)
    pd.DataFrame(rows).to_csv(OUT / "e24_eval.csv", index=False)

    cw = CacheWriter("panyue", "factor", "lhb_l2_fingerprint")
    lo_out = pd.Timestamp(OUT_LO)
    for d in DOMAINS:
        frames = []
        for mk in ("SZ", "SH"):
            m = M[mk]
            k = m["days"] >= lo_out
            frames.append(pd.DataFrame(np.exp(preds[mk][d][:, k].T.astype(np.float64)).astype(np.float32), index=m["days"][k], columns=m["rq"]))
        df = pd.concat(frames, axis=1).sort_index()
        df.index.name = "date"
        f = cw.write_indicator(f"strength_{d}", df)
        print(f"  {d}: {df.shape}, 有值 {int(df.notna().sum().sum())}, {f}", flush=True)
    cw.finalize(lineage={"data_sources": [f"ricequant_cn_eq_stock_abnormal_seat_1d_{k}_amount" for k in keys] + [S.STATE["turnover_amt"], "L2 第一层 .data/tmp/lhbfp_grid (本地聚合)"]},
                version="v1", extra={"说明": "全 A 每日 8 个买卖强度 = 该类参与者在该侧的金额占当日成交额比例的估计值; 行 = 交易日, 列 = 米筐代码",
                                      "规约": "factor/panyue/lhb_l2_fingerprint/SPEC.md §4.27 (E24)", "滚动": json.dumps(ROLL, ensure_ascii=False),
                                      "范围": "2022-01-04 ~ 2026-10-22; 深市 + 沪市 (含科创板), 不含北交所", "阶段": "试算研究结果, 不是 standard 因子; 未上榜票-日无真值可检验"})
    report6()


def report6() -> None:
    pd.set_option("display.width", 260); pd.set_option("display.max_columns", 40); pd.set_option("display.max_rows", 200)
    r = pd.read_csv(OUT / "e24_eval.csv")
    a = r[r["训练窗"].notna()]
    print(a.pivot(index="域", columns="应用年", values="在榜内排序相关").reindex(DOMAINS).round(3).to_string()); print()
    print(a.pivot(index="域", columns="应用年", values="在不在猜对率").reindex(DOMAINS).round(3).to_string()); print()
    print(a.groupby("应用年")[["训练上榜票-日", "可用特征数", "检验上榜票-日", "在榜内排序相关", "在不在猜对率"]].mean().round(3).to_string()); print()
    print(a.groupby("域")[["强度中位(在榜)", "强度中位(上榜但不在前五)", "实际占比中位(在榜)"]].mean().reindex(DOMAINS).round(4).to_string()); print()
    b = r[r["训练窗"].isna()]
    print(b.groupby("域")[["强度中位(未上榜)"]].mean().reindex(DOMAINS).round(5).to_string())


# ───────────────────────── 十 (SPEC §4.31, E30b): 机构买 / 卖强度, 逐日重训 ─────────────────────────
def inst_daily(window: str = "htd") -> None:
    """机构买、机构卖两个模型每个交易日重训一次, 只用当日之前的上榜票-日, 应用到当日的全部票-日。

    window="htd" → 训练 = 数据起点 (2020-01, §4.33) 至前一交易日的全部上榜票-日 (全历史到今天);
    window="y1"  → 训练 = 前 365 自然日 (不含当日) 的上榜票-日。
    模型、特征、上限观测同 §4.27; 每日用前一日的系数作起点 (结果与冷启动只差优化精度)。
    产出: research 结果域 inst_daily_<window>/strength_inst_{buy,sell}.parquet (交易日 × 米筐代码, 强度 = exp(预测值)) + fits.csv。
    """
    from quant_core.matrix import MatrixAdapter
    ad = MatrixAdapter()
    t0 = time.time()
    doms = ["inst_buy", "inst_sell"]
    keys = doms + ["last_buy", "last_sell"]
    mats = {k: S._wide(ad, f"ricequant_cn_eq_stock_abnormal_seat_1d_{k}_amount", SEAT_LO, SEAT_HI) for k in keys}
    mats["turnover"] = S._wide(ad, S.STATE["turnover_amt"], SEAT_LO, SEAT_HI)
    M, evs = {}, []
    for mk in ("SZ", "SH"):
        meta = json.loads((OUT / f"raw4_{mk}.json").read_text(encoding="utf-8"))
        days, codes = pd.to_datetime(meta["days"]), meta["codes"]
        rq = [c_[:6] + S.MARKETS[mk][0] for c_ in codes]
        w = {k: m.reindex(index=days, columns=rq).to_numpy(dtype=float).T for k, m in mats.items()}
        ok = np.asarray(np.load(OUT / f"xall_nb_{mk}.npy", mmap_mode="r")) >= 4
        listed = ok & (w["last_buy"] > 0) & (w["last_sell"] > 0) & (w["turnover"] > 0)
        X = np.load(OUT / f"xall_{mk}.npy", mmap_mode="r")
        M[mk] = {"days": days, "rq": rq, "ok": ok, "X": X}
        ii, dd = np.nonzero(listed)
        evs.append({"date": days[dd].to_numpy(), "X": np.stack([np.asarray(X[i, d]) for i, d in zip(ii, dd)]).astype(np.float64),
                    **{k: w[k][ii, dd] for k in keys + ["turnover"]}})
    E = {k: np.concatenate([e[k] for e in evs]) for k in evs[0]}
    o = np.argsort(E["date"], kind="stable")
    E = {k: v[o] for k, v in E.items()}
    print(f"上榜票-日 {len(E['date'])} 个, 载入 {time.time() - t0:.0f}s", flush=True)
    out_days = M["SZ"]["days"][M["SZ"]["days"] >= OUT_LO]
    miss = out_days.difference(M["SH"]["days"])                     # 沪市个别交易日源头缺失 → 当日沪市为空
    print(f"沪市缺失的交易日: {[str(x.date()) for x in miss]}", flush=True)
    pred = {d: {mk: np.full((len(out_days), len(M[mk]["rq"])), np.nan, np.float32) for mk in M} for d in doms}
    prev: dict = {}
    rows = []
    for k_, t in enumerate(out_days):
        lo = np.datetime64("2019-12-31") if window == "htd" else (t - pd.Timedelta(days=365)).to_datetime64()
        sel = (E["date"] > lo) & (E["date"] < t.to_datetime64())
        Xtr = E["X"][sel]
        live = np.flatnonzero((Xtr.std(axis=0) > 1e-9) & ((Xtr != 0).mean(axis=0) >= MIN_NZ))
        mu, sd = Xtr[:, live].mean(axis=0), Xtr[:, live].std(axis=0)
        Z = (Xtr[:, live] - mu) / sd
        to = E["turnover"][sel]
        B = {}
        for d in doms:
            side = d.split("_")[1]
            amt = np.nan_to_num(E[d][sel])
            pres = amt > 0
            y = np.where(pres, np.log(np.clip(amt, 1, None) / to), 0.0)
            c = np.log(E[f"last_{side}"][sel] / to)
            if d in prev:                                   # 前一日系数作起点 (特征集变化时按特征序号对齐, 新特征记 0)
                pl, pb, ps = prev[d]
                b0 = np.zeros(len(live) + 1); b0[0] = pb[0]
                pos = {f: j for j, f in enumerate(pl)}
                for j, f in enumerate(live):
                    if f in pos:
                        b0[j + 1] = pb[pos[f] + 1]
                s0 = ps
            else:
                zc, yc = Z[pres] - Z[pres].mean(axis=0), y[pres] - y[pres].mean()
                w0 = np.linalg.solve(zc.T @ zc + 1e-3 * pres.sum() * np.eye(len(live)), zc.T @ yc)
                b0 = np.concatenate([[y[pres].mean() - Z[pres].mean(axis=0) @ w0], w0])
                s0 = float(np.std(y[pres] - b0[0] - Z[pres] @ w0))
            B[d], sg = tobit(Z, y, c, pres, 1e-3, b0, max(s0, 1e-3))
            prev[d] = (live, B[d], sg)
            rows.append({"date": str(t.date()), "域": d, "训练上榜票-日": int(sel.sum()), "其中机构在榜": int(pres.sum()), "可用特征": len(live), "sigma": sg})
        for mk, m in M.items():
            if t not in m["days"]:
                continue
            di = int(m["days"].get_loc(t))
            x = np.asarray(m["X"][:, di, :]).astype(np.float64)[:, live]
            z = (x - mu) / sd
            for d in doms:
                pred[d][mk][k_] = np.where(m["ok"][:, di], z @ B[d][1:] + B[d][0], np.nan).astype(np.float32)
        if k_ % 20 == 0:
            print(f"[{t.date()}] 训练 {int(sel.sum())} 个上榜票-日, {k_ + 1}/{len(out_days)}, {time.time() - t0:.0f}s", flush=True)
    root = ROOT_RES / f"inst_daily_{window}"
    root.mkdir(parents=True, exist_ok=True)
    for d in doms:
        df = pd.concat([pd.DataFrame(np.exp(pred[d][mk].astype(np.float64)).astype(np.float32), index=out_days, columns=M[mk]["rq"]) for mk in M], axis=1)
        df.index.name = "date"
        df.to_parquet(root / f"strength_{d}.parquet")
    pd.DataFrame(rows).to_csv(root / "fits.csv", index=False)
    rule = "数据起点 (2020-01) 至前一交易日的全部上榜票-日" if window == "htd" else "前 365 自然日 (不含当日) 的上榜票-日"
    (root / "README.md").write_text(f"# 机构买 / 卖强度 · 逐日重训 ({window}) (lhb_l2_fingerprint SPEC §4.31)\n\n> 上游: [[factor/result/research/panyue/lhb_l2_fingerprint/meta|按年滚动的 8 张强度表]]\n\n"
                                    f"- 每个交易日 t 重训机构买、机构卖两个模型, 训练 = {rule}; 应用到 t 当日的全部票-日\n"
                                    "- 模型 / 特征 / 上限观测同 §4.27; `strength_inst_<buy|sell>.parquet`: 交易日 × 米筐代码, 强度 = 估计的机构该侧金额占当日成交比例; `fits.csv`: 每日训练样本数\n", encoding="utf-8")
    print(f"完成 {time.time() - t0:.0f}s", flush=True)


# ───────────────────────── 九 (SPEC §4.28, E27): 分营业部的买卖强度, 按年滚动 ─────────────────────────
BR_MIN = 100                                   # 训练窗内某一侧在榜 ≥ 100 次才单独建模 (用户 2026-11-18 裁定)
BR_OUT = "branch"
ROOT_RES = Path(".data/factor/result/research/panyue/lhb_l2_fingerprint")


def branch_roll() -> None:
    from quant_core.data.adapter.cache_writer import CacheWriter
    from quant_core.matrix import MatrixAdapter
    ad = MatrixAdapter()
    t0 = time.time()
    keys = ["last_buy", "last_sell"]
    mats = {k: S._wide(ad, f"ricequant_cn_eq_stock_abnormal_seat_1d_{k}_amount", SEAT_LO, SEAT_HI) for k in keys}
    mats["turnover"] = S._wide(ad, S.STATE["turnover_amt"], SEAT_LO, SEAT_HI)
    bt = ad.get_matrix("ricequant_cn_eq_stock_abnormal_seat_branch_event")
    bt["date"] = pd.to_datetime(bt["date"])
    bt = bt[(bt["date"] >= SEAT_LO) & (bt["date"] <= SEAT_HI)].reset_index(drop=True)
    bt["key"] = bt["date"].dt.strftime("%Y%m%d") + bt["secu_code"]
    M = {}
    for mk in ("SZ", "SH"):
        meta = json.loads((OUT / f"raw4_{mk}.json").read_text(encoding="utf-8"))
        days, codes = pd.to_datetime(meta["days"]), meta["codes"]
        rq = [c_[:6] + S.MARKETS[mk][0] for c_ in codes]
        w = {k: m.reindex(index=days, columns=rq).to_numpy(dtype=float).T for k, m in mats.items()}
        ok = np.asarray(np.load(OUT / f"xall_nb_{mk}.npy", mmap_mode="r")) >= 4
        listed = ok & (w["last_buy"] > 0) & (w["last_sell"] > 0) & (w["turnover"] > 0)
        M[mk] = {"days": days, "rq": np.array(rq), "w": w, "ok": ok, "listed": listed, "X": np.load(OUT / f"xall_{mk}.npy", mmap_mode="r")}
    print(f"数据载入 {time.time() - t0:.0f}s; 营业部级记录 {len(bt)}", flush=True)

    def events(lo: str, hi: str) -> dict:
        xs, cols, ks = [], {k: [] for k in keys + ["turnover"]}, []
        for mk in ("SZ", "SH"):
            m = M[mk]
            dsel = (m["days"] >= lo) & (m["days"] <= hi)
            ii, dd = np.nonzero(m["listed"] & dsel[None, :])
            xs.append(np.stack([np.asarray(m["X"][i, d]) for i, d in zip(ii, dd)]).astype(np.float64) if len(ii) else np.zeros((0, NX)))
            for k in cols:
                cols[k].append(m["w"][k][ii, dd])
            ks.append(pd.Series(m["days"][dd].strftime("%Y%m%d")).to_numpy() + m["rq"][ii])
        out = {k: np.concatenate(v) for k, v in cols.items()}
        out["X"], out["key"] = np.concatenate(xs), np.concatenate(ks)
        return out

    def labels(ev: dict) -> dict:
        """(营业部, 侧) → (事件行号, 金额)。"""
        pos = pd.Index(ev["key"]).get_indexer(bt["key"])
        sub = bt[pos >= 0].assign(pos=pos[pos >= 0])
        return {k: (g["pos"].to_numpy(), g["amount"].to_numpy(dtype=float)) for k, g in sub.groupby(["branch", "side"])}

    plan, models, evals = {}, {}, []
    for year, (lo, hi) in ROLL.items():
        tr, te = events(lo, hi), events(f"{year}-01-01", f"{year}-12-31")
        ltr, lte = labels(tr), labels(te)
        sel = sorted(k for k, (pp, _) in ltr.items() if len(pp) >= BR_MIN)
        live = np.flatnonzero((tr["X"].std(axis=0) > 1e-9) & ((tr["X"] != 0).mean(axis=0) >= MIN_NZ))
        mu, sd = tr["X"][:, live].mean(axis=0), tr["X"][:, live].std(axis=0)
        Z, Zt = (tr["X"][:, live] - mu) / sd, (te["X"][:, live] - mu) / sd
        B = np.zeros((len(sel), len(live) + 1))
        t1 = time.time()
        for j, (br, side) in enumerate(sel):
            pp, aa = ltr[(br, side)]
            pres = np.zeros(len(Z), bool); pres[pp] = True
            y = np.zeros(len(Z)); y[pp] = np.log(np.clip(aa, 1, None) / tr["turnover"][pp])
            c = np.log(tr[f"last_{side}"] / tr["turnover"])
            zc, yc = Z[pres] - Z[pres].mean(axis=0), y[pres] - y[pres].mean()
            w0 = np.linalg.solve(zc.T @ zc + 1e-3 * pres.sum() * np.eye(len(live)), zc.T @ yc)
            b0 = np.concatenate([[y[pres].mean() - Z[pres].mean(axis=0) @ w0], w0])
            s0 = float(np.std(y[pres] - b0[0] - Z[pres] @ w0))
            B[j], sg = tobit(Z, y, c, pres, 1e-3, b0, max(s0, 1e-3))
            pt = B[j][0] + Zt @ B[j][1:]
            pt_pos, at = lte.get((br, side), (np.array([], int), np.array([])))
            pres_t = np.zeros(len(Zt), bool); pres_t[pt_pos] = True
            yt = np.log(np.clip(at, 1, None) / te["turnover"][pt_pos]) if len(pt_pos) else np.array([])
            evals.append({"应用年": year, "营业部": br, "侧": side, "训练在榜": len(pp), "训练上榜票-日": len(Z), "检验在榜": int(pres_t.sum()), "检验上榜票-日": len(Zt),
                          "在不在猜对率": auc(pt, pres_t) if pres_t.sum() >= 10 else np.nan,
                          "在榜内排序相关": rank_corr(pt[pt_pos], yt) if len(pt_pos) >= 30 else np.nan, "σ": sg})
            if (j + 1) % 25 == 0:
                print(f"  [{year}] {j + 1}/{len(sel)} 个营业部-侧, {time.time() - t1:.0f}s", flush=True)
        plan[year], models[year] = sel, (live, mu, sd, B)
        np.savez(OUT / f"e27_model_{year}.npz", live=live, mu=mu, sd=sd, coef=B, branch=np.array([b for b, _ in sel]), side=np.array([s_ for _, s_ in sel]), train=np.array([lo, hi]))
        print(f"[{year}] 训练 {len(Z)} 个上榜票-日, {len(sel)} 个营业部-侧 (买 {sum(1 for _, s_ in sel if s_ == 'buy')} / 卖 {sum(1 for _, s_ in sel if s_ == 'sell')}), {time.time() - t0:.0f}s", flush=True)
    pd.DataFrame(evals).to_csv(OUT / "e27_eval.csv", index=False)

    # 营业部编号: 已有编号不变 (§4.33), 新出现的营业部按 2020-01 起上榜记录数续编
    union = sorted({k for v in plan.values() for k in v})
    cnt = bt.groupby("branch").size()
    brs = sorted({b for b, _ in union}, key=lambda b: (-cnt.get(b, 0), b))
    old_meta = ROOT_RES / BR_OUT / "branches.parquet"
    bid = dict(zip(*pd.read_parquet(old_meta)[["营业部", "编号"]].T.to_numpy())) if old_meta.exists() else {}
    nxt = max([int(v[2:]) for v in bid.values()], default=0)
    for b in brs:
        if b not in bid:
            nxt += 1
            bid[b] = f"BR{nxt:04d}"
    brs = sorted(brs, key=lambda b: bid[b])
    raw_names = bt.groupby("branch")["raw_names"].apply(lambda x: ";".join(sorted(set(";".join(x).split(";")))))
    meta_rows = []
    for b in brs:
        r = {"编号": bid[b], "营业部": b, "原名": raw_names.get(b, b), "上榜记录数_2020-01起": int(cnt.get(b, 0))}
        for year in ROLL:
            for sd_ in ("buy", "sell"):
                r[f"{year}_{sd_}"] = (b, sd_) in plan[year]
        meta_rows.append(r)
    # 应用: 每个营业部-侧一张 [交易日 × 股票] 表, 先写进磁盘上的临时阵列再逐个落盘
    tmp = OUT / "e27_tmp"
    tmp.mkdir(exist_ok=True)
    cw = CacheWriter("panyue", "factor", "lhb_l2_fingerprint")
    root = cw.root / BR_OUT
    root.mkdir(exist_ok=True)
    lo_out = pd.Timestamp(OUT_LO)
    for mk in ("SZ", "SH"):
        m = M[mk]
        kd = np.flatnonzero(m["days"] >= lo_out)
        arr = np.lib.format.open_memmap(tmp / f"pred_{mk}.npy", mode="w+", dtype=np.float32, shape=(len(union), len(m["rq"]), len(kd)))
        arr[:] = np.nan
        uidx = {k: i for i, k in enumerate(union)}
        for year in ROLL:
            live, mu, sd, B = models[year]
            sel = plan[year]
            dsel = np.flatnonzero((m["days"] >= f"{year}-01-01") & (m["days"] <= f"{year}-12-31"))
            if not len(dsel):
                continue
            d0, d1 = dsel[0], dsel[-1] + 1
            o0 = int(np.searchsorted(kd, d0))
            rows = np.array([uidx[k] for k in sel])
            for a in range(0, len(m["rq"]), 200):
                x = np.asarray(m["X"][a:a + 200, d0:d1]).astype(np.float64)[:, :, live]
                p_ = ((x - mu) / sd) @ B[:, 1:].T + B[:, 0]                         # [股票, 天, 营业部-侧]
                p_ = np.where(m["ok"][a:a + 200, d0:d1, None], p_, np.nan)
                arr[rows, a:a + 200, o0:o0 + (d1 - d0)] = np.exp(np.transpose(p_, (2, 0, 1))).astype(np.float32)
            arr.flush()
            print(f"  [{mk} {year}] 应用完成, {time.time() - t0:.0f}s", flush=True)
        M[mk]["pred"], M[mk]["kd"] = arr, kd
    for i, (b, side) in enumerate(union):
        frames = []
        for mk in ("SZ", "SH"):
            m = M[mk]
            frames.append(pd.DataFrame(np.asarray(m["pred"][i]).T, index=m["days"][m["kd"]], columns=m["rq"]))
        df = pd.concat(frames, axis=1).sort_index()
        df.index.name = "date"
        df.to_parquet(root / f"strength_{bid[b]}_{side}.parquet")
        if (i + 1) % 50 == 0:
            print(f"  落盘 {i + 1}/{len(union)}, {time.time() - t0:.0f}s", flush=True)
    pd.DataFrame(meta_rows).to_parquet(root / "branches.parquet", index=False)
    (root / "README.md").write_text(
        "# 分营业部的买卖强度 (lhb_l2_fingerprint SPEC §4.28, E27)\n\n"
        "> 上游: [[factor/result/research/panyue/lhb_l2_fingerprint/meta|群体强度]] · 规约 factor/panyue/lhb_l2_fingerprint/SPEC.md §4.28\n\n"
        "- `branches.parquet`: 编号 / 规范化营业部名 / 映射进来的原名 / 上榜记录数 / 各应用年是否有买、卖模型\n"
        "- `strength_<编号>_<buy|sell>.parquet`: 行 = 交易日 (2022-01-04 ~ 2026-10-22), 列 = 米筐代码; 值 = 该营业部在该侧的金额占当日成交额比例的估计\n"
        "- 某营业部在某训练窗内该侧在榜不足 100 次 → 该应用年为空; 只在上榜票-日上检验过, 未上榜票-日是外推, 只宜用相对高低\n",
        encoding="utf-8")
    for mk in ("SZ", "SH"):
        del M[mk]["pred"]
    for f in tmp.glob("*.npy"):
        f.unlink()
    tmp.rmdir()
    print(f"完成: {len(union)} 个营业部-侧, {len(brs)} 个营业部, {time.time() - t0:.0f}s", flush=True)


# ───────────────────────── 十 (SPEC §4.29, E29): 分营业部模型按月滚动 ─────────────────────────
def branch_monthly(min_n: int = BR_MIN, window: str = "365") -> None:
    """每个月末 t: 回看 365 自然日的上榜票-日训练 (每侧在榜 ≥ min_n 次的营业部), 应用到 t 之后到下一个月末的交易日 (只算进过沪深300 的股票)。

    变种 (E30): min_n=50 → 产出目录 branch_monthly_n50;
    window="all" → 训练窗改为数据起点 (2020-01, §4.33) 至 t 的全历史, 营业部-侧只要在任一月末的 365 天窗内
    在榜 ≥ min_n 次即永久入选 (假设参与者不退出), 产出目录 branch_monthly_all。
    """
    from quant_core.matrix import MatrixAdapter
    ad = MatrixAdapter()
    t0 = time.time()
    keys = ["last_buy", "last_sell"]
    mats = {k: S._wide(ad, f"ricequant_cn_eq_stock_abnormal_seat_1d_{k}_amount", SEAT_LO, SEAT_HI) for k in keys}
    mats["turnover"] = S._wide(ad, S.STATE["turnover_amt"], SEAT_LO, SEAT_HI)
    mem = S._wide(ad, "ricequant_cn_eq_stock_universe_1d_index_000300_xshg_member", OUT_LO, SEAT_HI)
    hs = set(mem.columns[(mem.fillna(0) > 0).any(axis=0)])
    bt = ad.get_matrix("ricequant_cn_eq_stock_abnormal_seat_branch_event")
    bt["date"] = pd.to_datetime(bt["date"])
    bt = bt[(bt["date"] >= SEAT_LO) & (bt["date"] <= SEAT_HI)].reset_index(drop=True)
    bt["key"] = bt["date"].dt.strftime("%Y%m%d") + bt["secu_code"]
    M = {}
    for mk in ("SZ", "SH"):
        meta = json.loads((OUT / f"raw4_{mk}.json").read_text(encoding="utf-8"))
        days, codes = pd.to_datetime(meta["days"]), meta["codes"]
        rq = np.array([c_[:6] + S.MARKETS[mk][0] for c_ in codes])
        w = {k: m.reindex(index=days, columns=rq).to_numpy(dtype=float).T for k, m in mats.items()}
        ok = np.asarray(np.load(OUT / f"xall_nb_{mk}.npy", mmap_mode="r")) >= 4
        listed = ok & (w["last_buy"] > 0) & (w["last_sell"] > 0) & (w["turnover"] > 0)
        M[mk] = {"days": days, "rq": rq, "w": w, "ok": ok, "listed": listed, "X": np.load(OUT / f"xall_{mk}.npy", mmap_mode="r"), "hs": np.flatnonzero(np.isin(rq, list(hs)))}
    days = M["SZ"]["days"]
    assert days.equals(M["SH"]["days"]) or len(days) >= len(M["SH"]["days"])
    print(f"数据载入 {time.time() - t0:.0f}s", flush=True)

    def events(lo: pd.Timestamp, hi: pd.Timestamp) -> dict:
        xs, cols, ks = [], {k: [] for k in keys + ["turnover"]}, []
        for mk in ("SZ", "SH"):
            m = M[mk]
            dsel = (m["days"] > lo) & (m["days"] <= hi)
            ii, dd = np.nonzero(m["listed"] & dsel[None, :])
            xs.append(np.stack([np.asarray(m["X"][i, d]) for i, d in zip(ii, dd)]).astype(np.float64) if len(ii) else np.zeros((0, NX)))
            for k in cols:
                cols[k].append(m["w"][k][ii, dd])
            ks.append(pd.Series(m["days"][dd].strftime("%Y%m%d")).to_numpy() + m["rq"][ii])
        out = {k: np.concatenate(v) for k, v in cols.items()}
        out["X"], out["key"] = np.concatenate(xs), np.concatenate(ks)
        return out

    def labels(ev: dict) -> dict:
        pos = pd.Index(ev["key"]).get_indexer(bt["key"])
        sub = bt[pos >= 0].assign(pos=pos[pos >= 0])
        return {k: (g["pos"].to_numpy(), g["amount"].to_numpy(dtype=float)) for k, g in sub.groupby(["branch", "side"])}

    me = pd.Series(np.arange(len(days)), index=days).groupby(days.to_period("M")).last()
    me_all = me[(me.index >= pd.Period("2020-12", "M")) & (me.index <= pd.Period("2026-09", "M"))]   # 365 天窗完整覆盖的月末
    me = me[(me.index >= pd.Period("2021-12", "M")) & (me.index <= pd.Period("2026-09", "M"))]
    out_days = days[days >= OUT_LO]
    ever: set = set()
    if window == "all":
        lk = np.concatenate([pd.Series(M[mk]["days"][dd].strftime("%Y%m%d")).to_numpy() + M[mk]["rq"][ii]
                             for mk in ("SZ", "SH") for ii, dd in [np.nonzero(M[mk]["listed"])]])
        bl = bt[bt["key"].isin(set(lk))]
        qual = {}                                                   # 月末 → 截至该月末曾达标的营业部-侧
        for per, ti in me_all.items():
            t_ = days[ti]
            c_ = bl[(bl["date"] > t_ - pd.Timedelta(days=365)) & (bl["date"] <= t_)].groupby(["branch", "side"]).size()
            ever |= set(c_[c_ >= min_n].index)
            qual[per] = set(ever)
    hs_cols = np.concatenate([M[mk]["rq"][M[mk]["hs"]] for mk in ("SZ", "SH")])
    pred = {"buy": {}, "sell": {}}
    mrows, erows = [], []
    for per, ti in me.items():
        t = days[ti]
        nxt = me.index.get_loc(per) + 1
        t_next = days[me.iloc[nxt]] if nxt < len(me) else days[-1]
        tr = events(t - pd.Timedelta(days=365) if window == "365" else pd.Timestamp("2019-12-31"), t)
        te = events(t, t_next)
        ltr, lte = labels(tr), labels(te)
        if window == "365":
            sel = sorted(k for k, (pp, _) in ltr.items() if len(pp) >= min_n)
        else:
            sel = sorted(k for k in ltr if k in qual[per])
        live = np.flatnonzero((tr["X"].std(axis=0) > 1e-9) & ((tr["X"] != 0).mean(axis=0) >= MIN_NZ))
        mu, sd = tr["X"][:, live].mean(axis=0), tr["X"][:, live].std(axis=0)
        Z, Zt = (tr["X"][:, live] - mu) / sd, (te["X"][:, live] - mu) / sd
        B = np.zeros((len(sel), len(live) + 1))
        for j, (br, side) in enumerate(sel):
            pp, aa = ltr[(br, side)]
            pres = np.zeros(len(Z), bool); pres[pp] = True
            y = np.zeros(len(Z)); y[pp] = np.log(np.clip(aa, 1, None) / tr["turnover"][pp])
            c = np.log(tr[f"last_{side}"] / tr["turnover"])
            zc, yc = Z[pres] - Z[pres].mean(axis=0), y[pres] - y[pres].mean()
            w0 = np.linalg.solve(zc.T @ zc + 1e-3 * pres.sum() * np.eye(len(live)), zc.T @ yc)
            b0 = np.concatenate([[y[pres].mean() - Z[pres].mean(axis=0) @ w0], w0])
            s0 = float(np.std(y[pres] - b0[0] - Z[pres] @ w0))
            B[j], _ = tobit(Z, y, c, pres, 1e-3, b0, max(s0, 1e-3))
            pt = B[j][0] + Zt @ B[j][1:]
            tp, _ = lte.get((br, side), (np.array([], int), None))
            pres_t = np.zeros(len(Zt), bool); pres_t[tp] = True
            mrows.append({"月末": str(t.date()), "营业部": br, "侧": side, "训练在榜": len(pp), "训练上榜票-日": len(Z), "下月在榜": int(pres_t.sum())})
            erows.append((t.year if t.month < 12 else t.year + 1, br, side, pt, pres_t))
        # 应用: (t, t_next] 的交易日 × 进过沪深300 的股票
        for mk in ("SZ", "SH"):
            m = M[mk]
            dsel = np.flatnonzero((m["days"] > t) & (m["days"] <= t_next))
            if not len(dsel) or not len(sel):
                continue
            x = np.asarray(m["X"][m["hs"]][:, dsel]).astype(np.float64)[:, :, live]
            p_ = ((x - mu) / sd) @ B[:, 1:].T + B[:, 0]                               # [股票, 天, 营业部-侧]
            p_ = np.where(m["ok"][m["hs"]][:, dsel, None], np.exp(p_), np.nan).astype(np.float32)
            for j, (br, side) in enumerate(sel):
                arr = pred[side].setdefault(br, np.full((len(out_days), len(hs_cols)), np.nan, np.float32))
                d_out = out_days.get_indexer(m["days"][dsel])
                c_out = pd.Index(hs_cols).get_indexer(m["rq"][m["hs"]])
                arr[np.ix_(d_out, c_out)] = p_[:, :, j].T
        print(f"[{t.date()}] 训练 {len(Z)} 个上榜票-日 → {len(sel)} 个营业部-侧 (买 {sum(1 for _, s_ in sel if s_ == 'buy')} / 卖 {sum(1 for _, s_ in sel if s_ == 'sell')}), 应用到 {t_next.date()}, {time.time() - t0:.0f}s", flush=True)
    tag = ("" if min_n == BR_MIN else f"_n{min_n}") + ("" if window == "365" else "_all")
    root = ROOT_RES / f"branch_monthly{tag}"
    root.mkdir(parents=True, exist_ok=True)
    for side in ("buy", "sell"):
        brs = sorted(pred[side])
        np.savez_compressed(root / f"strength_{side}.npz", strength=np.stack([pred[side][b] for b in brs]), branches=np.array(brs), days=out_days.strftime("%Y-%m-%d").to_numpy(), cols=hs_cols)
    pd.DataFrame(mrows).to_parquet(root / "models.parquet", index=False)
    ev = []
    for (yr, br, side), g in pd.DataFrame(erows, columns=["年", "营业部", "侧", "pred", "pres"]).groupby(["年", "营业部", "侧"]):
        p_ = np.concatenate(g["pred"].tolist()); r_ = np.concatenate(g["pres"].tolist())
        ev.append({"年": yr, "营业部": br, "侧": side, "下月在榜合计": int(r_.sum()), "在不在猜对率": auc(p_, r_) if r_.sum() >= 10 else np.nan})
    pd.DataFrame(ev).to_parquet(root / "eval.parquet", index=False)
    rule = (f"每月末回看 365 天训练, 每侧在榜 ≥{min_n} 次才建模" if window == "365"
            else f"每月末用 2020-01 至当月末的全历史训练, 营业部-侧只要曾在任一 365 天窗内在榜 ≥{min_n} 次即永久建模")
    (root / "README.md").write_text(f"# 分营业部强度 · 按月滚动{tag} (lhb_l2_fingerprint SPEC §4.29–4.30, E29/E30)\n\n> 上游: [[factor/result/research/panyue/lhb_l2_fingerprint/branch/README|按年滚动版]]\n\n"
                                    f"- {rule}, 只应用到下一个月; 只算 2022–2026 年进过沪深300 的股票\n"
                                    "- `strength_<buy|sell>.npz`: strength [营业部, 交易日, 股票] / branches / days / cols; `models.parquet`: 每月末每个营业部-侧的训练在榜次数; `eval.parquet`: 按年汇总的在不在猜对率\n", encoding="utf-8")
    print(f"完成: 买 {len(pred['buy'])} / 卖 {len(pred['sell'])} 个营业部出现过模型, {time.time() - t0:.0f}s", flush=True)



# ───────────────────────── 十一 (SPEC §4.35, E34): 外资投行群体, 合并标签按年滚动 ─────────────────────────
FX_MEMBERS = ("高盛（中国）证券有限责任公司上海浦东新区世纪大道证券营业部", "高盛高华证券有限责任公司上海浦东新区世纪大道证券营业部",
              "瑞银证券有限责任公司上海花园石桥路证券营业部", "瑞银证券有限责任公司上海浦东新区花园石桥路第二证券营业部",
              "摩根大通证券（中国）有限公司上海银城中路证券营业部")


def foreign_roll() -> None:
    """外资投行 (FX_MEMBERS) 同一张榜上的金额求和 = 群体金额 → 与 §4.27 同法按年滚动训练买 / 卖两个模型 → 全 A 两张强度表。"""
    from quant_core.matrix import MatrixAdapter
    ad = MatrixAdapter()
    t0 = time.time()
    keys = ["last_buy", "last_sell"]
    mats = {k: S._wide(ad, f"ricequant_cn_eq_stock_abnormal_seat_1d_{k}_amount", SEAT_LO, SEAT_HI) for k in keys}
    mats["turnover"] = S._wide(ad, S.STATE["turnover_amt"], SEAT_LO, SEAT_HI)
    bt = ad.get_matrix("ricequant_cn_eq_stock_abnormal_seat_branch_event")
    bt["date"] = pd.to_datetime(bt["date"])
    bt = bt[(bt["date"] >= SEAT_LO) & (bt["date"] <= SEAT_HI) & bt["branch"].isin(FX_MEMBERS)]
    missing = set(FX_MEMBERS) - set(bt["branch"])
    assert not missing, f"成员名在事件表里找不到: {missing}"
    bt = bt.assign(key=bt["date"].dt.strftime("%Y%m%d") + bt["secu_code"]).groupby(["key", "side"], as_index=False)["amount"].sum()
    M = {}
    for mk in ("SZ", "SH"):
        meta = json.loads((OUT / f"raw4_{mk}.json").read_text(encoding="utf-8"))
        days, codes = pd.to_datetime(meta["days"]), meta["codes"]
        rq = np.array([c_[:6] + S.MARKETS[mk][0] for c_ in codes])
        w = {k: m.reindex(index=days, columns=rq).to_numpy(dtype=float).T for k, m in mats.items()}
        ok = np.asarray(np.load(OUT / f"xall_nb_{mk}.npy", mmap_mode="r")) >= 4
        listed = ok & (w["last_buy"] > 0) & (w["last_sell"] > 0) & (w["turnover"] > 0)
        M[mk] = {"days": days, "rq": rq, "w": w, "ok": ok, "listed": listed, "X": np.load(OUT / f"xall_{mk}.npy", mmap_mode="r")}
    print(f"数据载入 {time.time() - t0:.0f}s; 外资投行群体 (票-日, 侧) 记录 {len(bt)}", flush=True)

    def events(lo: str, hi: str) -> dict:
        xs, cols, ks = [], {k: [] for k in keys + ["turnover"]}, []
        for mk in ("SZ", "SH"):
            m = M[mk]
            dsel = (m["days"] >= lo) & (m["days"] <= hi)
            ii, dd = np.nonzero(m["listed"] & dsel[None, :])
            xs.append(np.stack([np.asarray(m["X"][i, d]) for i, d in zip(ii, dd)]).astype(np.float64) if len(ii) else np.zeros((0, NX)))
            for k in cols:
                cols[k].append(m["w"][k][ii, dd])
            ks.append(pd.Series(m["days"][dd].strftime("%Y%m%d")).to_numpy() + m["rq"][ii])
        out = {k: np.concatenate(v) for k, v in cols.items()}
        out["X"], out["key"] = np.concatenate(xs), np.concatenate(ks)
        return out

    def amount(ev: dict, side: str) -> np.ndarray:
        """群体在该侧的金额 (不在榜 = 0)。"""
        g = bt[bt["side"] == side]
        pos = pd.Index(ev["key"]).get_indexer(g["key"])
        a = np.zeros(len(ev["key"]))
        a[pos[pos >= 0]] = g["amount"].to_numpy(dtype=float)[pos >= 0]
        return a

    SIDES = ("buy", "sell")
    pred = {mk: {s_: np.full(M[mk]["ok"].shape, np.nan, np.float32) for s_ in SIDES} for mk in M}
    rows = []
    for year, (lo, hi) in ROLL.items():
        tr, te = events(lo, hi), events(f"{year}-01-01", f"{year}-12-31")
        live = np.flatnonzero((tr["X"].std(axis=0) > 1e-9) & ((tr["X"] != 0).mean(axis=0) >= MIN_NZ))
        mu, sd = tr["X"][:, live].mean(axis=0), tr["X"][:, live].std(axis=0)
        Z, Zt = (tr["X"][:, live] - mu) / sd, (te["X"][:, live] - mu) / sd
        B = np.zeros((len(SIDES), len(live) + 1))
        for j, side in enumerate(SIDES):
            a_tr, a_te = amount(tr, side), amount(te, side)
            pres = a_tr > 0
            y = np.where(pres, np.log(np.clip(a_tr, 1, None) / tr["turnover"]), 0.0)
            c = np.log(tr[f"last_{side}"] / tr["turnover"])
            zc, yc = Z[pres] - Z[pres].mean(axis=0), y[pres] - y[pres].mean()
            w0 = np.linalg.solve(zc.T @ zc + 1e-3 * pres.sum() * np.eye(len(live)), zc.T @ yc)
            b0 = np.concatenate([[y[pres].mean() - Z[pres].mean(axis=0) @ w0], w0])
            s0 = float(np.std(y[pres] - b0[0] - Z[pres] @ w0))
            B[j], sg = tobit(Z, y, c, pres, 1e-3, b0, max(s0, 1e-3))
            pt = B[j][0] + Zt @ B[j][1:]
            pres_t = a_te > 0
            yt = np.log(np.clip(a_te, 1, None) / te["turnover"])
            rows.append({"应用年": year, "侧": side, "训练上榜票-日": len(Z), "训练在榜": int(pres.sum()), "检验上榜票-日": len(Zt), "检验在榜": int(pres_t.sum()),
                         "在不在猜对率": auc(pt, pres_t) if pres_t.sum() >= 10 else np.nan,
                         "在榜内排序相关": rank_corr(pt[pres_t], yt[pres_t]) if pres_t.sum() >= 30 else np.nan, "σ": sg})
        np.savez(OUT / f"e34_model_{year}.npz", live=live, mu=mu, sd=sd, coef=B, sides=np.array(SIDES), train=np.array([lo, hi]))
        for mk in ("SZ", "SH"):
            m = M[mk]
            dsel = np.flatnonzero((m["days"] >= f"{year}-01-01") & (m["days"] <= f"{year}-12-31"))
            if not len(dsel):
                continue
            d0, d1 = dsel[0], dsel[-1] + 1
            for a in range(0, len(m["rq"]), 400):
                x = np.asarray(m["X"][a:a + 400, d0:d1]).astype(np.float64)[:, :, live]
                p_ = ((x - mu) / sd) @ B[:, 1:].T + B[:, 0]
                okc = m["ok"][a:a + 400, d0:d1]
                for j, side in enumerate(SIDES):
                    pred[mk][side][a:a + 400, d0:d1] = np.where(okc, p_[:, :, j], np.nan)
        print(f"[{year}] 训练 {len(Z)} 个上榜票-日 (外资投行在榜 买 {rows[-2]['训练在榜']} / 卖 {rows[-1]['训练在榜']}) → 应用完成, {time.time() - t0:.0f}s", flush=True)
    root = ROOT_RES / "foreign"
    root.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows).to_parquet(root / "eval.parquet", index=False)
    lo_out = pd.Timestamp(OUT_LO)
    for side in SIDES:
        frames = []
        for mk in ("SZ", "SH"):
            m = M[mk]
            k = m["days"] >= lo_out
            frames.append(pd.DataFrame(np.exp(pred[mk][side][:, k].T.astype(np.float64)).astype(np.float32), index=m["days"][k], columns=m["rq"]))
        df = pd.concat(frames, axis=1).sort_index()
        df.index.name = "date"
        df.to_parquet(root / f"strength_fx_{side}.parquet")
        print(f"  {side}: {df.shape}, 有值 {int(df.notna().sum().sum())}", flush=True)
    (root / "README.md").write_text(
        "# 外资投行群体的买卖强度 (lhb_l2_fingerprint SPEC §4.35, E34)\n\n"
        "> 上游: [[factor/result/research/panyue/lhb_l2_fingerprint/branch/README|分营业部强度]] · 规约 factor/panyue/lhb_l2_fingerprint/SPEC.md §4.35\n\n"
        "- 成员: 高盛 (含旧名高盛高华) 上海世纪大道 / 瑞银上海花园石桥路 (含第二营业部) / 摩根大通上海银城中路; 同一张榜上成员金额求和 = 群体金额\n"
        "- `strength_fx_<buy|sell>.parquet`: 行 = 交易日 (2022-01-04 ~ 2026-10-22), 列 = 米筐代码, 全 A; 值 = 群体在该侧的金额占当日成交额比例的估计 (按年滚动, 过去 2 年 → 下一年)\n"
        "- `eval.parquet`: 每个应用年每侧的训练 / 检验在榜次数与猜对率; 未上榜票-日是外推, 只宜用相对高低\n", encoding="utf-8")
    print(pd.DataFrame(rows).round(3).to_string(), flush=True)
    print(f"完成 {time.time() - t0:.0f}s", flush=True)



if __name__ == "__main__":
    cmd, mk = (sys.argv + ["", ""])[1:3]
    if cmd == "raw":
        build_raw(mk)
    elif cmd == "events":
        build_events(mk)
    elif cmd == "fit":
        fit(mk)
    elif cmd == "report":
        report(mk)
    elif cmd == "events2":
        build_events2(mk)
    elif cmd == "fit2":
        fit2()
    elif cmd == "fit3":
        fit3()
    elif cmd == "refresh":
        refresh_amounts()
    elif cmd == "fit4":
        fit4()
    elif cmd == "readout":
        readout()
    elif cmd == "rawall":
        build_raw_all(mk)
    elif cmd == "xall":
        build_xall(mk)
    elif cmd == "roll":
        roll()
    elif cmd == "branch":
        branch_roll()
    elif cmd == "foreign":
        foreign_roll()
    elif cmd == "inst_daily":
        inst_daily(mk or "htd")
    elif cmd == "branch_monthly":
        a_ = sys.argv[2:] + ["", ""]
        branch_monthly(int(a_[0]) if a_[0] else BR_MIN, a_[1] or "365")
    elif cmd == "report6":
        report6()
    elif cmd == "report5":
        report5()
    elif cmd == "report4":
        report4()
    elif cmd == "report3":
        report3()
    elif cmd == "report2":
        report2()
    else:
        print(__doc__)
