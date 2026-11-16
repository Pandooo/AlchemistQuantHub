"""沪深300 择时 · 滚动 VWAP 参数网格扫描 (SPEC E20, 用户 2026-10-13: 哪些参数有单调性, 没有的合并, 有的找区间, 并强化信号)。

panel   从撤单对直接聚合沪深300 当日成分股 (2021-08 起), 逐日落 logs/runs/timing_scan_parts/<日期>.parquet (可分片 --shard i/n, 已有跳过)
combine 合并为 cache panyue_timing_hs300_scan_daily: agg_o / agg_c (日 × 7560 键, 下单 / 撤单时刻距离) + big_stock (大单逐股明细)
scan    参数剖面 + 区间扫描 + 强化检验 → logs/runs/timing_scan.json (结果页数据)

键 = 体量 6 × 时段 10 × 存活 7 × 距离 9 × 方向 2:
  体量 (委托价 × 原始委托量): <4万 / 4–20万 / 20–100万 / 100–200万 / 200–500万 / ≥500万
  时段 (下单时刻): 集合竞价 9:15–9:30 / 9:30–10:00 / 10:00–10:30 / 10:30–11:00 / 11:00–11:30 / 13:00–13:30 / 13:30–14:00 / 14:00–14:30 / 14:30–14:57 / 收盘竞价 14:57–15:00
  存活: <100ms / 0.1–1 秒 / 1–3 秒 / 3–10 秒 (含 10.000) / 10 秒–1 分 / 1–10 分 / >10 分
  距离 = |委托价 − 滚动 15 分钟 VWAP| ÷ 该 VWAP (vwdir 同口径, 取测量时刻已收盘 bar): ≤0.2 / 0.5 / 1 / 1.5 / 2 / 3 / 5 / >5% / 无参照
  方向: 买 / 卖
剔除占位价委托 (深市市价 1 / 本方最优 U, 委托价 ≤0); 负存活不计。
用法 (项目根): .venv/bin/python3 factor/panyue/l2_cancel_rhythm/exploration/timing/timing_scan.py panel --shard 0/2 | combine | scan
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(Path(__file__).parent))
import timing as T                                                                        # noqa: E402
from data.pipeline.sources.ugreen.l2_cancel_pair import vwdir as V                        # noqa: E402
from quant_core.data.adapter import CacheWriter                                           # noqa: E402

PARTS = ROOT / "logs/runs/timing_scan_parts"
CACHE = ROOT / ".data/cache/panyue_timing_hs300_scan_daily"
H = lambda h, m=0, s=0: (h * 3600 + m * 60 + s) * 1000                                    # noqa: E731
VOL_EDGES = [4e4, 2e5, 1e6, 2e6, 5e6]
VOL_N = ["<4万", "4–20万", "20–100万", "100–200万", "200–500万", "≥500万"]
SLOTS = [(H(9, 15), H(9, 30)), (H(9, 30), H(10)), (H(10), H(10, 30)), (H(10, 30), H(11)), (H(11), H(11, 30) + 1),
         (H(13), H(13, 30)), (H(13, 30), H(14)), (H(14), H(14, 30)), (H(14, 30), H(14, 57)), (H(14, 57), H(15) + 1)]
SLOT_N = ["集合竞价", "9:30–10:00", "10:00–10:30", "10:30–11:00", "11:00–11:30", "13:00–13:30", "13:30–14:00", "14:00–14:30", "14:30–14:57", "收盘竞价"]
SURV_EDGES = [100, 1000, 3000, 10_001, 60_001, 600_001]
SURV_N = ["<100ms", "0.1–1秒", "1–3秒", "3–10秒", "10秒–1分", "1–10分", ">10分"]
DIST_EDGES = np.array([0.002, 0.005, 0.01, 0.015, 0.02, 0.03, 0.05])
DIST_N = ["≤0.2%", "0.2–0.5%", "0.5–1%", "1–1.5%", "1.5–2%", "2–3%", "3–5%", ">5%", "无参照"]
DIR_N = ["买", "卖"]
SHAPE = (6, 10, 7, 9, 2)
NK = int(np.prod(SHAPE))                                                                  # 7560
PAIR_COLS = ["symbol", "exchange", "order_type", "direction", "order_time_ms", "cancel_time_ms", "order_price", "order_quantity"]


def day_part(d: str, members: list[str]) -> pa.Table | None:
    t = pq.read_table(T.PAIR / f"{d}.parquet", columns=PAIR_COLS, filters=[("symbol", "in", members)])
    vt = pq.read_table(T.VWAP_1M / f"{d}.parquet", columns=["symbol", "end_ms", "amt_cum", "vol_cum"], filters=[("symbol", "in", members)])
    if t.num_rows == 0 or vt.num_rows == 0:
        return None
    ot = t.column("order_time_ms").to_numpy().astype("int64"); ct = t.column("cancel_time_ms").to_numpy().astype("int64")
    px = t.column("order_price").to_numpy().astype("float64") / 1e4
    amt = px * t.column("order_quantity").to_numpy().astype("float64")
    dirn = t.column("direction").to_numpy().astype("int64")
    ex = np.asarray(t.column("exchange").to_pylist()); oty = np.asarray(t.column("order_type").to_pylist())
    sd = pc.dictionary_encode(t.column("symbol").combine_chunks())
    inv = np.asarray(sd.indices).astype("int64"); uniq = sd.dictionary.to_pylist()
    slot = np.full(len(ot), -1)
    for i, (lo, hi) in enumerate(SLOTS):
        slot[(ot >= lo) & (ot < hi)] = i
    ok = (ct >= ot) & (np.abs(dirn) == 1) & (slot >= 0) & (px > 0) & ~((ex == "SZ") & np.isin(oty, ["1", "U"]))
    vol = np.digitize(amt, VOL_EDGES); surv = np.digitize(ct - ot, SURV_EDGES); di = (dirn < 0).astype("int64")
    out = {}
    for tp, tm in (("o", ot), ("c", ct)):
        vw = V._roll_vwap_lookup(uniq, inv, tm, vt)
        with np.errstate(invalid="ignore", divide="ignore"):
            dd = np.abs((px - vw) / vw)
        dist = np.where(np.isfinite(dd), np.digitize(np.where(np.isfinite(dd), dd, 0), DIST_EDGES, right=True), 8)
        key = np.ravel_multi_index((vol, np.maximum(slot, 0), surv, dist, di), SHAPE)
        out[tp] = np.bincount(key[ok], minlength=NK)
        if tp == "o":                                                                    # 大单 (≥100 万) 逐股明细
            big = ok & (vol >= 3)
            k2 = np.ravel_multi_index((slot[big], surv[big], dist[big], di[big]), SHAPE[1:])
            cnt = pd.Series(1, index=pd.MultiIndex.from_arrays([inv[big], k2])).groupby(level=[0, 1]).sum()
            stock = pd.DataFrame({"symbol": [uniq[i] for i in cnt.index.get_level_values(0)], "key": cnt.index.get_level_values(1).astype("int32"),
                                  "n": cnt.values.astype("int32")})
    nz = np.nonzero(out["o"] + out["c"])[0]
    agg = pd.DataFrame({"key": nz.astype("int32"), "n_o": out["o"][nz].astype("int32"), "n_c": out["c"][nz].astype("int32")})
    agg["kind"] = "agg"; stock["kind"] = "big"
    return pa.Table.from_pandas(pd.concat([agg, stock], ignore_index=True), preserve_index=False)


def panel(shard: str) -> None:
    PARTS.mkdir(parents=True, exist_ok=True)
    mem = T.hs300_members()
    days = sorted(p.stem for p in T.PAIR.glob("*.parquet") if p.stem >= "20210801" and (T.VWAP_1M / p.name).exists())
    i, n = (int(x) for x in shard.split("/"))
    todo = [d for d in days[i::n] if not (PARTS / f"{d}.parquet").exists()]
    t0 = time.time()
    for k, d in enumerate(todo, 1):
        ts = pd.Timestamp(d)
        if ts not in mem.index or not mem.loc[ts].any():
            continue
        tb = day_part(d, list(mem.columns[mem.loc[ts].values]))
        if tb is not None:
            tmp = PARTS / f"{d}.parquet.tmp"; pq.write_table(tb, tmp); tmp.replace(PARTS / f"{d}.parquet")
        if k % 50 == 0 or k == len(todo):
            print(f"[panel {shard}] {k}/{len(todo)} {d} {time.time() - t0:.0f}s", flush=True)


def combine() -> None:
    files = sorted(PARTS.glob("*.parquet"))
    ao, ac, big = {}, {}, []
    for f in files:
        t = pq.read_table(f).to_pandas(); d = pd.Timestamp(f.stem)
        a = t[t.kind == "agg"]
        vo = np.zeros(NK, "float32"); vc = np.zeros(NK, "float32")
        vo[a.key.values] = a.n_o.values; vc[a.key.values] = a.n_c.values
        ao[d], ac[d] = vo, vc
        b = t[t.kind == "big"][["symbol", "key", "n"]].copy(); b.insert(0, "date", d); big.append(b)
    cols = [str(k) for k in range(NK)]
    w = CacheWriter("panyue", "timing", "hs300_scan_daily", root=CACHE)
    w.write_indicator("agg_o", pd.DataFrame.from_dict(ao, orient="index", columns=cols).rename_axis("date").sort_index())
    w.write_indicator("agg_c", pd.DataFrame.from_dict(ac, orient="index", columns=cols).rename_axis("date").sort_index())
    w.write_indicator("big_stock", pd.concat(big, ignore_index=True))
    w.write_meta(version="v1", extra={"说明": "沪深300 成分股撤单日聚合 (SPEC E20): 列 = np.ravel_multi_index((体量6, 时段10, 存活7, 距离9, 方向2)); agg_o 下单时刻距离 / agg_c 撤单时刻距离; big_stock 大单逐股 (键 = 时段×存活×下单时刻距离×方向)",
                                      "上游": "cn_eq_stock_l2_unknow_cancel_pair + cn_eq_stock_vwap_1m (本地副本)", "天数": len(files)})
    print(f"合并 {len(files)} 天 → {CACHE}")


# ═══════════════════════════════ scan ═══════════════════════════════
YEARS = ("2022", "2023", "2024", "2025")
DIMS = {"vol": (VOL_N, 0), "slot": (SLOT_N, 1), "surv": (SURV_N, 2), "dist": (DIST_N[:8], 3)}     # 维度名 → (取值标签, 轴); 距离不含「无参照」
BASE = dict(vol=(3, 4), slot=(1,), surv=(0, 1, 2, 3), dist=(3, 4), dir=(0, 1), tp="o")             # 上一轮最优家族: 100–500万 · 9:30–10:00 · ≤10秒 · 1–2% · 下单时刻
ALT = dict(vol=(3, 4, 5), slot=(1, 5), surv=(0, 1, 2, 3, 4), dist=(3, 4, 5, 6, 7), tp="c")           # 每个维度的另一种常见取法, 构成稳健性情境
MIN_DAILY = 30                                                                                     # 区间搜索的最小日均笔数


class Data:
    def __init__(self):
        self.o = self._load("agg_o"); self.c = self._load("agg_c")
        old = T.inputs_legacy_from_cache()
        self.idx = self.dates
        self.den = old.den.reindex(self.idx)
        self.old_num = old.num.reindex(self.idx)
        raw_close, memo = T.hs300_close, {}

        def cached(idx):
            key = (idx[0], idx[-1], len(idx))
            if key not in memo:
                memo[key] = raw_close(idx)
            return memo[key]
        T.hs300_close = cached

    def _load(self, name):
        df = pd.read_parquet(CACHE / f"{name}.parquet"); df.index = pd.to_datetime(df.index)
        self.dates = df.index
        return df.to_numpy("float64").reshape((len(df),) + SHAPE)

    def num(self, cfg) -> pd.Series:
        A = self.o if cfg["tp"] == "o" else self.c
        x = A[:, list(cfg["vol"])][:, :, list(cfg["slot"])][:, :, :, list(cfg["surv"])][:, :, :, :, list(cfg["dist"])][:, :, :, :, :, list(cfg["dir"])]
        return pd.Series(x.sum(axis=(1, 2, 3, 4, 5)), index=self.idx)


def metrics(num: pd.Series, den: pd.Series) -> dict:
    try:
        r = T.run(pd.DataFrame({"num": num, "den": den}).dropna(subset=["den"]))
    except (ZeroDivisionError, ValueError, KeyError):                                     # 信号几乎恒为 0 (如集合竞价段的快撤大单): 分不出档, 记无效
        return dict(rho=None, npos=0, yr=[None] * 4, early=None, late=None, spread=None, t=None, slope_t=None, half=None, half_pos="0/0",
                    daily=round(float(num.loc[T.START:].mean()), 1), run=None)
    yr = [r["years"].get(y, {}).get("rho") for y in YEARS]
    v = [x for x in yr if x is not None]
    return dict(rho=round(float(np.mean(v)), 3) if v else None, npos=sum(x > 0 for x in v), yr=yr,
                early=round(float(np.mean([x for x in yr[:2] if x is not None])), 3) if any(x is not None for x in yr[:2]) else None,
                late=round(float(np.mean([x for x in yr[2:] if x is not None])), 3) if any(x is not None for x in yr[2:]) else None,
                spread=r["summary"]["spread_pct"], t=r["summary"]["spread_t"], slope_t=r["summary"]["slope_t"],
                half=r["summary"]["half_rho_mean"], half_pos=r["summary"]["half_pos"], daily=round(float(num.loc[T.START:].mean()), 1), run=r)


def contexts(skip: str, base: dict) -> list[dict]:
    """其他维度各取 {基线, 另一种} 的全部组合 (方向固定买卖合计)。"""
    keys = [k for k in ("vol", "slot", "surv", "dist", "tp") if k != skip]
    out = []
    for mask in range(2 ** len(keys)):
        c = dict(base)
        for j, k in enumerate(keys):
            if mask >> j & 1:
                c[k] = ALT[k] if base[k] != ALT[k] else BASE[k]
        out.append(c)
    return out


def avg_eval(D: Data, cfgs: list[dict]) -> dict:
    ms = [metrics(D.num(c), D.den) for c in cfgs]
    g = lambda k: [m[k] for m in ms if m[k] is not None]                                          # noqa: E731
    return dict(rho=round(float(np.mean(g("rho"))), 3) if g("rho") else None, ok=round(float(np.mean([x >= 0.5 for x in g("rho")])), 2) if g("rho") else None,
                early=round(float(np.mean(g("early"))), 3) if g("early") else None, late=round(float(np.mean(g("late"))), 3) if g("late") else None,
                daily=round(float(np.median([m["daily"] for m in ms])), 1), t=round(float(np.mean(g("t"))), 2) if g("t") else None)


def profile(D: Data, dim: str, base: dict) -> dict:
    labels = DIMS[dim][0] if dim in DIMS else (["买", "卖"] if dim == "dir" else ["下单时刻", "撤单时刻"])
    levels = list(range(len(labels))) if dim != "slot" else list(range(9))                      # 收盘竞价段无撤单
    ctx = contexts(dim if dim != "dir" else "_", base)
    rows = []
    for lv in levels:
        cfgs = [dict(c, **{dim: (("o", "c")[lv] if dim == "tp" else (lv,))}) for c in ctx]
        rows.append(dict(level=labels[lv], **avg_eval(D, cfgs)))
    rh = [r["rho"] for r in rows if r["rho"] is not None]
    trend = float(pd.Series(rh).corr(pd.Series(range(len(rh))), method="spearman")) if len(rh) >= 3 else None
    rng = max(rh) - min(rh) if rh else 0
    peak = int(np.argmax(rh)) if rh else 0
    verdict = ("单调" if trend is not None and abs(trend) >= 0.8 and rng >= 0.3 else
               "单峰" if rng >= 0.3 and 0 < peak < len(rh) - 1 and rh[peak] - max(rh[0], rh[-1]) >= 0.2 else
               "平 · 合并" if rng < 0.3 else "无序 · 合并")
    return dict(dim=dim, rows=rows, trend=None if trend is None else round(trend, 2), range=round(rng, 3), verdict=verdict)


def intervals(dim: str) -> list[tuple]:
    if dim == "slot":
        segs = [(1,), (1, 2), (1, 2, 3), (1, 2, 3, 4), (2, 3, 4), (5,), (5, 6), (5, 6, 7), (5, 6, 7, 8), (8,), (1, 5), (1, 2, 5, 6),
                tuple(range(1, 9))]                     # 集合竞价段下的单没有已收盘分钟线, 滚动 VWAP 无参照, 进不了任何距离档, 不列入
        return segs
    n = len(DIMS[dim][0])
    return [tuple(range(i, j + 1)) for i in range(n) for j in range(i, n)]


def range_search(D: Data, dim: str, base: dict) -> list[dict]:
    ctx = contexts(dim, base)
    rows = []
    for iv in intervals(dim):
        e = avg_eval(D, [dict(c, **{dim: iv}) for c in ctx])
        rows.append(dict(levels=list(iv), label=" + ".join(DIMS[dim][0][i] for i in iv) if dim == "slot" else f"{DIMS[dim][0][iv[0]]} … {DIMS[dim][0][iv[-1]]}", **e))
    rows.sort(key=lambda r: (-(r["rho"] or -9) if r["daily"] >= MIN_DAILY else 9, -(min(r["early"] or -9, r["late"] or -9))))
    return rows


def pick(rows: list[dict]) -> dict:
    """在日均 ≥ MIN_DAILY 的区间里, 取均值最高者; 与它差距 ≤0.03 的区间里取前后两段较弱一段最好的 (稳健优先)。"""
    ok = [r for r in rows if r["daily"] >= MIN_DAILY and r["rho"] is not None]
    top = ok[0]["rho"]
    near = [r for r in ok if r["rho"] >= top - 0.03]
    return max(near, key=lambda r: (min(r["early"] or -9, r["late"] or -9), len(r["levels"])))


def eval_sig(sig: pd.Series) -> dict:
    """已成形的信号 (无需再平滑) 直接按标准规则分档评价: 用 timing.run, 分子 = 信号、分母 = 1 且关闭平滑。"""
    keep = T.SMOOTH
    try:
        T.SMOOTH = 2                                                                              # 2 日均对已成形信号影响极小; run 内 min_periods 要求 ≥2
        r = T.run(pd.DataFrame({"num": sig, "den": 1.0}))
    finally:
        T.SMOOTH = keep
    yr = [r["years"].get(y, {}).get("rho") for y in YEARS]
    v = [x for x in yr if x is not None]
    return dict(rho=round(float(np.mean(v)), 3), npos=sum(x > 0 for x in v), yr=yr, spread=r["summary"]["spread_pct"], t=r["summary"]["spread_t"], run=r)


def strengthen(D: Data, cfg: dict) -> list[dict]:
    pctl = lambda s: s.rolling(T.WIN, min_periods=60).apply(lambda x: (x[:-1] < x[-1]).mean(), raw=True)   # noqa: E731
    ma = lambda s: s.rolling(T.SMOOTH, min_periods=max(2, T.SMOOTH // 2)).mean()                # noqa: E731
    base = ma(D.num(cfg)) / ma(D.den)
    out = [dict(name="最终配置 (基准)", **{k: v for k, v in metrics(D.num(cfg), D.den).items() if k != "run"})]
    for nm, dr in (("只看买单撤单", (0,)), ("只看卖单撤单", (1,))):
        out.append(dict(name=nm, **{k: v for k, v in metrics(D.num(dict(cfg, dir=dr)), D.den).items() if k != "run"}))
    b, s_ = D.num(dict(cfg, dir=(0,))), D.num(dict(cfg, dir=(1,)))
    imb = (ma(b) - ma(s_)) / (ma(b) + ma(s_)).replace(0, np.nan)
    out.append(dict(name="买卖失衡 (买−卖)/(买+卖)", **{k: v for k, v in eval_sig(imb).items() if k != "run"}))
    allc = D.num(dict(cfg, dist=tuple(range(9))))
    out.append(dict(name="分母换成同条件全部撤单 (即距离档占比)", **{k: v for k, v in metrics(D.num(cfg), allc).items() if k != "run"}))
    old = ma(D.old_num) / ma(D.den)
    comp = (pctl(base) + pctl(old)) / 2
    out.append(dict(name="与旧信号合成 (两者 120 日分位取平均)", **{k: v for k, v in eval_sig(comp).items() if k != "run"}))
    out.append(dict(name="旧信号 (累计 VWAP ≥4%, 早午开盘)", **{k: v for k, v in metrics(D.old_num, D.den).items() if k != "run"}))
    # 广度: 成分股里 5 日内出现过这类大单撤单的比例 (逐股明细只有 ≥100 万一档)
    bs = pd.read_parquet(CACHE / "big_stock.parquet"); bs["date"] = pd.to_datetime(bs["date"])
    sl, sv, ds, dr = np.unravel_index(bs.key.values, SHAPE[1:])
    m = np.isin(sl, cfg["slot"]) & np.isin(sv, cfg["surv"]) & np.isin(ds, cfg["dist"]) & np.isin(dr, cfg["dir"])
    per = bs[m].groupby(["date", "symbol"]).n.sum().unstack().reindex(D.idx).fillna(0)
    hit = (per.rolling(T.SMOOTH, min_periods=2).sum() > 0).sum(axis=1)
    nmem = T.hs300_members().reindex(D.idx).sum(axis=1).replace(0, np.nan)
    out.append(dict(name="广度: 5 日内出现过这类撤单的成分股占比 (体量 ≥100 万)", **{k: v for k, v in eval_sig(hit / nmem).items() if k != "run"}))
    return out


def scan() -> None:
    D = Data()
    t0 = time.time()
    res = dict(base=BASE, alt=ALT, rounds=[])
    cfg = dict(BASE)
    for rnd in (1, 2):
        R = dict(round=rnd, start=dict(cfg), profiles={}, ranges={})
        for dim in ("dist", "surv", "vol", "slot", "tp", "dir"):
            R["profiles"][dim] = profile(D, dim, cfg)
            print(f"[第{rnd}轮] 剖面 {dim} {R['profiles'][dim]['verdict']} 趋势 {R['profiles'][dim]['trend']} {time.time() - t0:.0f}s", flush=True)
        for dim in ("dist", "surv", "vol", "slot"):
            rows = range_search(D, dim, cfg)
            ch = pick(rows)
            R["ranges"][dim] = dict(top=rows[:12], all=rows, chosen=ch)
            cfg[dim] = tuple(ch["levels"])
            print(f"[第{rnd}轮] 区间 {dim} → {ch['label']} ρ {ch['rho']} 前/后 {ch['early']}/{ch['late']} 日均 {ch['daily']} {time.time() - t0:.0f}s", flush=True)
        tpb = max(("o", "c"), key=lambda tp: avg_eval(D, [dict(c, tp=tp) for c in contexts("tp", cfg)])["rho"])
        cfg["tp"] = tpb
        R["end"] = dict(cfg)
        res["rounds"].append(R)
    final = metrics(D.num(cfg), D.den)
    res["final"] = dict(cfg={k: list(v) if isinstance(v, tuple) else v for k, v in cfg.items()},
                        label=dict(vol=[VOL_N[i] for i in cfg["vol"]], slot=[SLOT_N[i] for i in cfg["slot"]], surv=[SURV_N[i] for i in cfg["surv"]],
                                   dist=[DIST_N[i] for i in cfg["dist"]], tp="下单时刻" if cfg["tp"] == "o" else "撤单时刻"),
                        **{k: v for k, v in final.items() if k != "run"},
                        bins=final["run"]["bins"], years=final["run"]["years"], nav=final["run"]["nav"])
    base_m = metrics(D.num(BASE), D.den)
    res["baseline"] = dict(**{k: v for k, v in base_m.items() if k != "run"}, years=base_m["run"]["years"], nav=base_m["run"]["nav"])
    res["strengthen"] = strengthen(D, cfg)
    for k in ("rounds",):
        for R in res[k]:
            for key in ("start", "end"):
                R[key] = {a: list(b) if isinstance(b, tuple) else b for a, b in R[key].items()}
    res["base"] = {a: list(b) if isinstance(b, tuple) else b for a, b in BASE.items()}
    res["alt"] = {a: list(b) if isinstance(b, tuple) else b for a, b in ALT.items()}
    res["labels"] = dict(vol=VOL_N, slot=SLOT_N, surv=SURV_N, dist=DIST_N)
    clean = lambda o: ({k: clean(v) for k, v in o.items()} if isinstance(o, dict) else [clean(v) for v in o] if isinstance(o, (list, tuple))   # noqa: E731
                       else None if isinstance(o, float) and not np.isfinite(o) else int(o) if isinstance(o, np.integer) else float(o) if isinstance(o, np.floating) else o)
    (ROOT / "logs/runs/timing_scan.json").write_text(json.dumps(clean(res), ensure_ascii=False, allow_nan=False))
    print(f"完成 {time.time() - t0:.0f}s → logs/runs/timing_scan.json")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("cmd"); ap.add_argument("--shard", default="0/1"); a = ap.parse_args()
    {"panel": lambda: panel(a.shard), "combine": combine, "scan": scan}[a.cmd]()
