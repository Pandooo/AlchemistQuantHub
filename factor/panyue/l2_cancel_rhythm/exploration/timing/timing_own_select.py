"""逆向正式信号的选参逻辑, 套到各指数 (SPEC E33)。

选参逻辑 = E20 `timing_scan.py scan` 的程序 (用户指令「看哪些参数有单调性、哪些没有, 没有的合并不再细分, 有的找到合适的区间」)
+ E23 起同时看斜率 t: 单参数剖面 (每档单独做信号, 其他维度「基线 / 另一种」16 种情境平均) → 判形状 (单调 / 单峰 / 平 / 无序)
→ 单调或单峰的参数找连续区间, 平或无序的合并 (不加条件) → 坐标轮换到不再变化 → 最后做强化检验 (方向 / 聚合方式)。

固定条件: 9:30–10:00 下单 · 委托金额 ≥100 万 · 剔除占位价 · 9:31 前下单剔除 (E31 事件表)。规则同正式择时:
不除分母 · 5 日均 · 120 日分位 · 4 档 · 刷新持有 5 日 · T+1 收盘 · 千 1.5。

子命令 (项目根目录运行):
  hist [--shard i/n]   逐日计数格表 (金额 2 × 存活 7 × 距离 8 × 窗口 8 × 涨跌幅 8 × 涨跌 2 × 买卖 2 = 28,672 格; 6 指数 × 等权 / 市值加权)
                       → logs/runs/timing_own_fine_parts/<日>.npy (已有跳过)
  check                计数格表对账: 等权 = E31 计数格表 (timing_hist.npz) 逐格; 市值加权 = E32 计数 (timing_own_parts) 正式条件逐日
  verify [--n 200]     批量评价 beval() 与 timing_index_own.eval_one() 逐个评价对账
  select [--mode cum|ctx]  单起点跑选参程序 (cum = 用户口径: 单边门槛 · 当前参数上的剖面; ctx = E20 程序原样) → logs/runs/timing_own_select_runs.json
  multistart           108 个起点各自轮换到不动点 (用户口径) → logs/runs/timing_own_select_ms/<指数>.json
  summarize            各指数最优不动点 + 聚合强化 → 全期 / 样本外 / 稳健性 / 净值 → logs/runs/timing_own_select.json
  review               结果页 (模板 timing_own_select.html) → logs/runs/timing_own_select.html
  common [--doms]      E34: 每个指数全部单边门槛组合 × 窗口 × 方向 × 聚合 的全期指标 → logs/runs/timing_own_common/<指数>.parquet
  common_select        E34: 统计量 = 6 个指数里最差的斜率 t, 用户口径轮换 + 108 起点 → logs/runs/timing_own_common_select.json
  common_review        E34: 通用参数在各指数的评价 + 与自选 (E33) 对比 → logs/runs/timing_own_common{.json,.html} (模板 timing_own_common.html)
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from itertools import product
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import rankdata

ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(Path(__file__).parent))
import timing as T                                                                        # noqa: E402
import timing_param_space as PS                                                           # noqa: E402
import timing_index_own as OWN                                                            # noqa: E402

FPARTS = ROOT / "logs/runs/timing_own_fine_parts"
OUT = ROOT / "logs/runs"
DOMS = OWN.DOMS                                                                            # all / hs300 / sse50 / csi500 / chinext / star50
AGGS = ("等权笔数", "市值加权笔数")
SURV_E, GAP_E, MV_E, WINDOWS = PS.SURV_E, PS.GAP_E, PS.MV_E, PS.WINDOWS                     # 分档边界右闭 (≤), 与 E31 一致
FSHAPE = (2, len(SURV_E) + 1, len(GAP_E) + 1, len(WINDOWS), len(MV_E) + 1, 4)              # 金额 · 存活 · 距离 · 窗口 · 涨跌幅 · (涨跌 × 买卖)
NC = int(np.prod(FSHAPE))                                                                  # 28,672
# 末维 = 涨跌 × 2 + 买卖: 0 涨·买 1 涨·卖 2 跌·买 3 跌·卖
DS = {"买卖合计": (0, 1, 2, 3), "只看买单": (0, 2), "只看卖单": (1, 3), "追涨": (0, 3), "逆向": (1, 2)}

LAB = dict(
    vol=["100–500 万", "≥500 万"],
    surv=["<100 毫秒", "0.1–1 秒", "1–3 秒", "3–10 秒", "10–30 秒", "30 秒–5 分", ">5 分"],
    dist=["≤0.05%", "0.05–0.1%", "0.1–0.15%", "0.15–0.2%", "0.2–0.3%", "0.3–0.5%", "0.5–1%", ">1%"],
    win=[f"{w} 分钟" for w in WINDOWS],
    mv=["≤0.2%", "0.2–0.5%", "0.5–0.75%", "0.75–1%", "1–1.5%", "1.5–2%", "2–3%", ">3%"],
)


# ───────────────────────── 计数格表 ─────────────────────────
def _cap_weights(ts, syms, mv) -> np.ndarray:
    return mv.loc[ts].reindex(syms).to_numpy() if ts in mv.index else np.full(len(syms), np.nan)


def hist(shard: str) -> None:
    from quant_core.data.matrix import MatrixAdapter
    i, n = map(int, shard.split("/"))
    FPARTS.mkdir(parents=True, exist_ok=True)
    mem = PS.domain_members()
    mv = MatrixAdapter().load_panel("gild_cn_eq_stock_valuation_1d_negotiablemv", start="2021-07-01", end="2026-04-30")
    mv.index = pd.to_datetime(mv.index)
    mv.columns = [c.replace(".XSHE", ".SZ").replace(".XSHG", ".SH") for c in mv.columns]
    mv = mv.ffill(limit=5)                                                                 # 同 E32
    files = sorted(PS.PARTS.glob("*.parquet"))[i::n]
    todo = [f for f in files if not (FPARTS / f"{f.stem}.npy").exists()]
    print(f"[hist {shard}] {len(files)} 天, 待算 {len(todo)}", flush=True)
    t0 = time.time()
    for k, f in enumerate(todo, 1):
        ts = pd.Timestamp(f.stem)
        ev0 = pd.read_parquet(f)
        syms = sorted(set(mem["all"].columns[mem["all"].loc[ts].values]) | set(ev0.symbol.astype(str)))   # 市值权重的归一化范围同 E32
        w_all = np.nan_to_num(_cap_weights(ts, syms, mv), nan=0.0)
        spos = {c: j for j, c in enumerate(syms)}
        ev = ev0[np.isfinite(ev0.gap.to_numpy())]                                          # 9:31 前下单: 无已收盘分钟线, 剔除
        sym = ev.symbol.astype(str).to_numpy()
        si = np.fromiter((spos[c] for c in sym), dtype=np.int64, count=len(sym))
        a = np.digitize(ev.amount.to_numpy(), (5e6,), right=False)                         # 金额左闭: 500 万整属 ≥500 万
        s = np.digitize(ev.survival_ms.to_numpy(), SURV_E, right=True)
        g = np.digitize(np.abs(ev.gap.to_numpy()), GAP_E, right=True)
        d = np.where(ev.direction.to_numpy() > 0, 0, 1)
        out = np.zeros((len(DOMS), 2, NC), np.float32)
        for j, dom in enumerate(DOMS):
            m = mem[dom]
            if ts not in m.index:
                continue
            members = set(m.columns[m.loc[ts].values])
            md = np.array([c in members for c in syms])
            w = np.where(md, w_all, 0.0)
            w = w / w.sum() if w.sum() > 0 else w
            sel = md[si]
            we = w[si]
            for wi, nwin in enumerate(WINDOWS):
                x = ev[f"mv{nwin}"].to_numpy()
                ok = sel & np.isfinite(x)
                mb = np.digitize(np.abs(x), MV_E, right=True)
                ds = np.where(x > 0, 0, 2) + d
                idx = ((((a * FSHAPE[1] + s) * FSHAPE[2] + g) * FSHAPE[3] + wi) * FSHAPE[4] + mb) * FSHAPE[5] + ds
                out[j, 0] += np.bincount(idx[ok], minlength=NC).astype(np.float32)
                out[j, 1] += np.bincount(idx[ok], weights=we[ok], minlength=NC).astype(np.float32)
        tmp = FPARTS / f"{f.stem}.tmp.npy"
        np.save(tmp, out); os.replace(tmp, FPARTS / f"{f.stem}.npy")
        if k % 100 == 0 or k == len(todo):
            print(f"[hist {shard}] {k}/{len(todo)} {f.stem} 用时 {time.time() - t0:.0f}s ({(time.time() - t0) / k:.2f}s/天)", flush=True)


def load_fine(dom: str, agg: int):
    files = sorted(FPARTS.glob("*.npy"))
    j = DOMS.index(dom)
    H = np.stack([np.load(f, mmap_mode="r")[j, agg] for f in files]).reshape((len(files),) + FSHAPE)
    return pd.to_datetime([f.stem for f in files]), H


def num_of(H: np.ndarray, cfg: dict) -> np.ndarray:
    """cfg: vol / surv / dist / mv = 档位元组, win = 窗口下标, ds = DS 键。"""
    x = H[:, list(cfg["vol"])][:, :, list(cfg["surv"])][:, :, :, list(cfg["dist"])][:, :, :, :, cfg["win"]]
    x = x[:, :, :, :, list(cfg["mv"])][..., list(DS[cfg["ds"]])]
    return x.sum(axis=(1, 2, 3, 4, 5), dtype=np.float64)


def check() -> None:
    """① 等权 (买卖 / 涨跌合并) 与 E31 计数格表逐格一致 ② 市值加权 正式条件与 E32 计数逐日一致。"""
    z = np.load(PS.HIST)
    H31, d31, k31 = z["H"], list(z["dates"]), list(z["domains"])
    files = sorted(FPARTS.glob("*.npy"))
    days = [f.stem for f in files]
    bad = 0
    for dom in ("all", "hs300", "sse50", "csi500", "chinext", "star50"):
        jd, j31 = DOMS.index(dom), k31.index(dom)
        for f in files:
            x = np.load(f)[jd, 0].reshape(FSHAPE).sum(axis=5)                              # (金额, 存活, 距离, 窗口, 涨跌幅)
            y = H31[d31.index(f.stem), j31].reshape(tuple(z["shape"]))[:, :, :len(GAP_E) + 1, :, :len(MV_E) + 1]
            if not np.array_equal(x, y.astype(np.float32)):
                bad += 1
                if bad <= 5:
                    print(f"  E31 不一致 {dom} {f.stem}: 差 {np.abs(x - y).sum():.0f}")
    print(f"① 等权 vs E31 计数格表: {len(files)} 天 × 6 指数, 不一致 {bad}")
    conds = OWN.conditions()
    ci = next(i for i, c in enumerate(conds) if (c["size"], c["surv"], c["place"], c["move"], c["dir"]) == ("100–500 万", "≤10 秒", "贴市 ≤0.1%", "近 5 分钟 >1%", "买卖合计"))
    cfg = dict(vol=(0,), surv=(0, 1, 2, 3), dist=(0, 1), win=WINDOWS.index(5), mv=(4, 5, 6, 7), ds="买卖合计")
    worst = 0.0
    for dom in DOMS:
        _, H = load_fine(dom, 1)
        mine = num_of(H, cfg)
        e32 = np.array([np.load(OWN.PARTS / f"{d}.npz")["F"][DOMS.index(dom), 3, ci] for d in days], dtype=np.float64)
        rel = np.abs(mine - e32).max() / max(np.abs(e32).max(), 1e-12)
        worst = max(worst, rel)
        print(f"② 市值加权 正式条件 {dom}: 最大相对差 {rel:.2e}")
    print("对账通过" if bad == 0 and worst < 1e-4 else "对账失败")


# ───────────────────────── 批量评价 (与 timing_index_own.eval_one 的「全期」同口径) ─────────────────────────
def beval(N: np.ndarray, dates: pd.DatetimeIndex, close: pd.Series, k: int = T.K, win: int = T.WIN) -> list[dict]:
    """N: 日 × 候选 的分子 (分母恒 1)。返回每个候选的全期指标。"""
    df = pd.DataFrame(N, index=dates)
    ma = df.rolling(T.SMOOTH, min_periods=max(2, T.SMOOTH // 2)).mean()
    idx = df.loc[T.START:].index
    S = ma.reindex(idx).to_numpy()
    L, n = S.shape
    fin = np.isfinite(S)
    cnt = np.zeros((L, n)); nn = fin.astype(int).copy()
    for lag in range(1, win):
        cnt[lag:] += S[:-lag] < S[lag:]
        nn[lag:] += fin[:-lag]
    q = cnt / np.maximum(np.minimum(np.arange(L), win - 1), 1)[:, None]
    q[nn < 60] = np.nan
    q[0] = np.nan if win > 1 else q[0]
    B = np.where(np.isfinite(q), np.minimum(np.floor(q * k), k - 1), -1).astype(int).T   # 候选 × 日
    px = close.reindex(close.index.union(idx)).ffill()
    pos0 = {d: i for i, d in enumerate(px.index)}
    px = px.iloc[: min(len(px), pos0[idx[-1]] + 2 + T.N_HOLD)]
    pmap = {d: i for i, d in enumerate(px.index)}
    pos = np.array([pmap[d] for d in idx])
    P = len(px)
    r = px.pct_change().to_numpy(); rz = np.nan_to_num(r)
    pdt = px.index
    held = np.zeros((n, k, P), bool)
    for j in range(k):
        mj = B == j
        for h in range(2, 2 + T.N_HOLD):
            tg = pos + h; ok_ = tg < P
            held[:, j, tg[ok_]] |= mj[:, ok_]
    has = (B >= 0)
    fv = np.where(has.any(1), has.argmax(1), -1)
    ok = np.arange(P)[None, :] > np.where(fv >= 0, pos[np.maximum(fv, 0)], P)[:, None]
    H = held & ok[:, None, :]
    yrs = pdt.year.to_numpy()
    halfk = np.char.add(yrs.astype(str), np.where(pdt.month <= 6, "H1", "H2"))
    ref = np.arange(k, dtype=float)

    def sums(mask):                                                                         # mask: 日 bool → 每候选每档 (天数, Σr, Σr²)
        Hm = H[:, :, mask].astype(np.float64)
        return Hm.sum(2), Hm @ rz[mask], Hm @ (rz[mask] ** 2)

    def rho_rows(nc, s1, min_days):
        mean = np.where(nc > 0, s1 / np.where(nc > 0, nc, 1), np.nan)
        good = (nc >= min_days).all(1) & (nc > 0).all(1)
        rk = rankdata(mean, axis=1)
        rc = rk - rk.mean(1, keepdims=True); xc = ref - ref.mean()
        den = np.sqrt((rc ** 2).sum(1) * (xc ** 2).sum())
        rho = np.where(den > 0, (rc * xc).sum(1) / np.where(den > 0, den, 1), np.nan)
        return np.where(good, rho, np.nan)

    nc, s1, s2 = sums(np.ones(P, bool))
    N_ = nc.sum(1); Sx = (nc * ref).sum(1); Sxx0 = (nc * ref ** 2).sum(1)
    Sy = s1.sum(1); Syy0 = s2.sum(1); Sxy0 = (s1 * ref).sum(1)
    with np.errstate(invalid="ignore", divide="ignore"):
        Sxx = Sxx0 - Sx ** 2 / N_; Sxy = Sxy0 - Sx * Sy / N_; Syy = Syy0 - Sy ** 2 / N_
        slope = Sxy / Sxx
        ssr = Syy - slope * Sxy
        tval = slope / np.sqrt(ssr / (N_ - 2) / Sxx)
    tval = np.where((N_ >= 3) & ((nc > 0).sum(1) >= 2), tval, np.nan)
    years = {}
    for y in np.unique(yrs):
        m = yrs == y
        if not m.any():
            continue
        a_, b_, _ = sums(m)
        years[str(y)] = np.round(rho_rows(a_, b_, T.MIN_DAYS_YEAR), 2)
    halves = []
    for hk in np.unique(halfk):
        a_, b_, _ = sums(halfk == hk)
        halves.append(rho_rows(a_, b_, T.MIN_DAYS_HALF))
    HV = np.array(halves)                                                                  # 半年段 × 候选
    ht = H[:, k - 1, :]
    rt = np.where(ht, rz[None, :], 0.0)
    prev = np.concatenate([np.zeros((n, 1), bool), ht[:, :-1]], axis=1)
    cost = ((ht & ~prev) | (~ht & prev & ok)).astype(float) * 0.0015
    nd = ok.sum(1)
    navlog = np.where(ok, np.log((1 + rt) * (1 - cost)), 0.0).sum(1)
    benlog = np.where(ok, np.log(1 + rz[None, :]), 0.0).sum(1)
    daily = N[np.searchsorted(dates, pd.Timestamp(T.START)):].mean(0)
    out = []
    for c in range(n):
        if fv[c] < 0:
            out.append({}); continue
        yr = {y: (None if not np.isfinite(v[c]) else float(v[c])) for y, v in years.items()}
        hv = HV[:, c]; hv = hv[np.isfinite(hv)]
        f4 = [yr.get(y) for y in ("2022", "2023", "2024", "2025")]
        v4 = [x for x in f4 if x is not None]
        e2 = [x for x in f4[:2] if x is not None]; l2 = [x for x in f4[2:] if x is not None]
        out.append(dict(rho=round(float(np.mean(v4)), 3) if v4 else None, years=yr,
                        early=round(float(np.mean(e2)), 3) if e2 else None, late=round(float(np.mean(l2)), 3) if l2 else None,
                        slope_t=None if not np.isfinite(tval[c]) else float(tval[c]),
                        half=round(float(np.mean(hv)), 3) if len(hv) else None, half_pos=f"{int((hv > 0).sum())}/{len(hv)}",
                        top_net=round(float(np.exp(navlog[c] * 244 / nd[c]) - 1) * 100, 2) if nd[c] else None,
                        bench=round(float(np.exp(benlog[c] * 244 / nd[c]) - 1) * 100, 2) if nd[c] else None,
                        expo=round(float(ht[c, ok[c]].sum() / max(nd[c], 1)), 3), daily=round(float(daily[c]), 1),
                        mean_bp=[None if nc[c, j] == 0 else round(float(s1[c, j] / nc[c, j]) * 1e4, 2) for j in range(k)]))
    return out


def verify(nsamp: int) -> None:
    """随机抽 E32 计数 (6 指数 × 5 聚合 × 1,080 条件) 的候选, beval 与 eval_one['full'] 逐项比对。"""
    dates, F, tot, nm = OWN.load_parts()
    closes = PS.load_closes()
    rng = np.random.default_rng(7)
    bad, tot_n = 0, 0
    for d, dom in enumerate(DOMS):
        pick = rng.choice(F.shape[3], size=nsamp // len(DOMS), replace=False)
        fi = rng.integers(0, F.shape[2], size=len(pick))
        N = np.stack([F[:, d, a, c] for a, c in zip(fi, pick)], axis=1).astype(np.float64)
        keep = N[np.searchsorted(dates, pd.Timestamp(T.START)):].sum(0) > 0
        N = N[:, keep]
        got = beval(N, dates, closes[dom])
        for c in range(N.shape[1]):
            ref = OWN.eval_one(pd.Series(N[:, c], index=dates), 1.0, closes[dom])
            if not ref:
                continue
            rf, g = ref["full"], got[c]
            tot_n += 1
            diffs = []
            if (rf["rho"] is None) != (g["rho"] is None) or (rf["rho"] is not None and abs(rf["rho"] - g["rho"]) > 1e-9):
                diffs.append(("rho", rf["rho"], g["rho"]))
            for key in ("slope_t",):
                a_, b_ = rf[key], g[key]
                if (a_ is None or not np.isfinite(a_)) != (b_ is None):
                    diffs.append((key, a_, b_))
                elif b_ is not None and abs(a_ - b_) > 1e-6 * max(1, abs(a_)):
                    diffs.append((key, a_, b_))
            for key in ("half", "top_net", "bench", "expo", "half_pos"):
                if rf[key] != g[key] and not (isinstance(rf[key], float) and g[key] is not None and abs(rf[key] - g[key]) <= 0.011):
                    diffs.append((key, rf[key], g[key]))
            for y, v in rf["years"].items():
                if v != g["years"].get(y):
                    diffs.append((f"year{y}", v, g["years"].get(y)))
            if rf["mean_bp"] != g["mean_bp"]:
                if any((a_ is None) != (b_ is None) or (a_ is not None and abs(a_ - b_) > 0.011) for a_, b_ in zip(rf["mean_bp"], g["mean_bp"])):
                    diffs.append(("mean_bp", rf["mean_bp"], g["mean_bp"]))
            if diffs:
                bad += 1
                if bad <= 8:
                    print(f"  不一致 {dom} 候选 {c}: {diffs[:4]}")
    print(f"批量评价对账: {tot_n} 个候选, 不一致 {bad}")


# ───────────────────────── 选参程序 (E20 scan 原样, 维度换成本实验的) ─────────────────────────
CTX = ("vol", "surv", "dist", "win", "mv")                                                # 情境维度: 各取 {当前, 另一种}
NLEV = dict(vol=2, surv=len(SURV_E) + 1, dist=len(GAP_E) + 1, win=len(WINDOWS), mv=len(MV_E) + 1)
FULL = {k: tuple(range(v)) for k, v in NLEV.items() if k != "win"}
ORDER = ("dist", "surv", "vol", "mv", "win")                                               # 区间搜索顺序 (E20: 距离 → 存活 → 体量 → 时段)
W = WINDOWS.index
STARTS = {                                                                                 # 起点: 基线 + 另一种常见取法 (E20 BASE / ALT)
    "正式参数": (dict(vol=(0,), surv=(0, 1, 2, 3), dist=(0, 1), win=W(5), mv=(4, 5, 6, 7), ds="买卖合计"),
             dict(vol=(0, 1), surv=(0, 1, 2, 3, 4), dist=(0, 1, 2, 3), win=W(3), mv=(2, 3, 4, 5, 6, 7))),
    "全部不限": (dict(vol=(0, 1), surv=FULL["surv"], dist=FULL["dist"], win=W(2), mv=FULL["mv"], ds="买卖合计"),
             dict(vol=(0,), surv=(0, 1, 2, 3, 4), dist=(0, 1, 2, 3), win=W(10), mv=(2, 3, 4, 5, 6, 7))),
}
METRICS = {"逐年单调性": dict(key="rho", tol=0.03, rng=0.3, peak=0.2),                        # E20 原门槛
           "斜率 t": dict(key="slope_t", tol=0.3, rng=0.3, peak=0.3)}                           # E23 起: 平手容差 0.3 (3 分钟 3.58 vs 5 分钟 3.32 视为差别不大); 平 = 全部在容差内, 单峰 = 峰比两端都高出容差
MIN_DAILY_HS300 = 30                                                                       # E20 区间搜索的最小日均笔数 (沪深300); 其他指数按开盘大单撤单活跃度等比缩放


class Dom:
    def __init__(self, dom: str, agg: int, close: pd.Series):
        self.dom, self.agg, self.close = dom, agg, close
        self.dates, self.Heq = load_fine(dom, 0)
        self.H = self.Heq if agg == 0 else load_fine(dom, 1)[1]
        self.s0 = int(np.searchsorted(self.dates, pd.Timestamp(T.START)))
        self._cache = {}

    def _num(self, which: int, c: dict) -> np.ndarray:
        key = (which, c["win"], c["ds"])
        if key not in self._cache:                                                          # (日, 金额, 存活, 距离, 涨跌幅): 先取窗口、合并方向
            H = self.H if which else self.Heq
            self._cache[key] = H[:, :, :, :, c["win"]][..., list(DS[c["ds"]])].sum(-1, dtype=np.float64)
        y = self._cache[key]
        return y[np.ix_(np.arange(len(y)), c["vol"], c["surv"], c["dist"], c["mv"])].sum(axis=(1, 2, 3, 4))

    def eval(self, cfgs: list[dict]) -> list[dict]:
        N = np.stack([self._num(1, c) for c in cfgs], axis=1)
        E = np.stack([self._num(0, c) for c in cfgs], axis=1)[self.s0:]
        res = beval(N, self.dates, self.close)
        for r, e in zip(res, E.T):                                                          # 样本量一律按等权笔数 (市值加权时同条件的笔数)
            if r:
                r["daily"] = round(float(e.mean()), 1); r["zero"] = round(float((e == 0).mean()), 3)
        return res


def _contexts(skip: str, cfg: dict, base: dict, alt: dict) -> list[dict]:
    keys = [k for k in CTX if k != skip]
    out = []
    for mask in range(2 ** len(keys)):
        c = dict(cfg)
        for j, k in enumerate(keys):
            if mask >> j & 1:
                c[k] = alt[k] if cfg[k] != alt[k] else base[k]
        out.append(c)
    return out


def _avg(rs: list[dict], key: str) -> dict:
    g = lambda k: [r[k] for r in rs if r and r.get(k) is not None and np.isfinite(r[k])]   # noqa: E731
    m = g(key)
    return dict(m=round(float(np.mean(m)), 3) if m else None, rho=round(float(np.mean(g("rho"))), 3) if g("rho") else None,
                t=round(float(np.mean(g("slope_t"))), 2) if g("slope_t") else None,
                ok=round(float(np.mean([x >= 0.5 for x in g("rho")])), 2) if g("rho") else None,
                early=round(float(np.mean(g("early"))), 3) if g("early") else None, late=round(float(np.mean(g("late"))), 3) if g("late") else None,
                daily=round(float(np.median([r["daily"] for r in rs if r])), 1) if any(rs) else 0.0,
                zero=round(float(np.median([r["zero"] for r in rs if r])), 3) if any(rs) else 1.0)


def _verdict(ms: list, M: dict) -> tuple[str, float | None, float]:
    """E20 profile() 的判定: 单调 / 单峰 / 平 · 合并 / 无序 · 合并。"""
    rh = [x for x in ms if x is not None]
    if len(rh) < 2:
        return "无序 · 合并", None, 0.0
    trend = float(pd.Series(rh).corr(pd.Series(range(len(rh))), method="spearman")) if len(rh) >= 3 else (1.0 if rh[1] > rh[0] else -1.0)
    rng = max(rh) - min(rh); peak = int(np.argmax(rh))
    v = ("单调" if abs(trend) >= 0.8 and rng >= M["rng"] else
         "单峰" if rng >= M["rng"] and 0 < peak < len(rh) - 1 and rh[peak] - max(rh[0], rh[-1]) >= M["peak"] else
         "平 · 合并" if rng < M["rng"] else "无序 · 合并")
    return v, round(trend, 2), round(rng, 3)


def _pick(rows: list[dict], M: dict, min_daily: float) -> dict | None:
    """E20 pick(): 样本达标的区间里取统计量最高者; 与它差距 ≤tol 的区间里取前后两段较弱一段最好的, 再平手取更宽的。"""
    ok = [r for r in rows if r["m"] is not None and r["daily"] >= min_daily and r["zero"] <= 0.2]
    if not ok:
        return None
    top = max(r["m"] for r in ok)
    near = [r for r in ok if r["m"] >= top - M["tol"]]
    return max(near, key=lambda r: (min(r["early"] if r["early"] is not None else -9, r["late"] if r["late"] is not None else -9), len(r["levels"])))


def run_select(D: Dom, start: str, mname: str, min_daily: float, max_rounds: int = 5) -> dict:
    base, alt = STARTS[start]
    M = METRICS[mname]
    cfg = dict(base)
    rounds = []
    for rnd in range(1, max_rounds + 1):
        R = dict(round=rnd, start=dict(cfg), profiles={}, ranges={})
        for dim in ORDER:                                                                  # 剖面 (每档单独, 16 种情境平均)
            ctx = _contexts(dim, cfg, base, alt)
            levels = list(range(NLEV[dim]))
            cf = [dict(c, **{dim: (lv if dim == "win" else (lv,))}) for lv in levels for c in ctx]
            res = D.eval(cf)
            rows = [dict(level=LAB[dim][lv], **_avg(res[i * len(ctx):(i + 1) * len(ctx)], M["key"])) for i, lv in enumerate(levels)]
            v, tr, rg = _verdict([r["m"] for r in rows], M)
            R["profiles"][dim] = dict(rows=rows, verdict=v, trend=tr, range=rg)
        for dim in ORDER:                                                                  # 区间 (按顺序逐个更新基线)
            prof = R["profiles"][dim]
            ctx = _contexts(dim, cfg, base, alt)
            ivs = [(w,) for w in range(NLEV["win"])] if dim == "win" else \
                  [tuple(range(i, j + 1)) for i in range(NLEV[dim]) for j in range(i, NLEV[dim])]
            cf = [dict(c, **{dim: (iv[0] if dim == "win" else iv)}) for iv in ivs for c in ctx]
            res = D.eval(cf)
            rows = [dict(levels=list(iv), label=(LAB[dim][iv[0]] if len(iv) == 1 else f"{LAB[dim][iv[0]]} … {LAB[dim][iv[-1]]}"),
                         **_avg(res[i * len(ctx):(i + 1) * len(ctx)], M["key"])) for i, iv in enumerate(ivs)]
            ch = _pick(rows, M, min_daily)
            merged = dim != "win" and prof["verdict"] in ("平 · 合并", "无序 · 合并")
            new = FULL[dim] if merged else (tuple(ch["levels"]) if ch else cfg[dim])
            if dim == "win":
                new = new[0] if isinstance(new, tuple) else new
            rows.sort(key=lambda r: -(r["m"] if r["m"] is not None and r["daily"] >= min_daily else -9))
            R["ranges"][dim] = dict(top=rows[:10], chosen=ch, merged=merged, value=list(new) if isinstance(new, tuple) else new)
            cfg[dim] = new
        R["end"] = dict(cfg)
        rounds.append(R)
        if R["end"] == R["start"]:
            break
    # 强化检验: 方向 (五种) 在最终参数上单独比较, 差距在容差内取最简 (买卖合计)
    st = [dict(cfg, ds=k) for k in DS]
    sr = D.eval(st)
    srows = [dict(ds=k, m=r.get(M["key"]) if r else None, rho=r.get("rho") if r else None, t=r.get("slope_t") if r else None,
                  early=r.get("early") if r else None, late=r.get("late") if r else None, daily=r.get("daily", 0) if r else 0, zero=r.get("zero", 1) if r else 1,
                  levels=[0] * (5 if k == "买卖合计" else 1)) for k, r in zip(DS, sr)]
    best = _pick(srows, M, min_daily)
    cfg["ds"] = best["ds"] if best else "买卖合计"
    fin = D.eval([cfg])[0]
    return dict(start=start, metric=mname, rounds=rounds, converged=rounds[-1]["end"] == rounds[-1]["start"], strengthen=srows,
                final=dict(cfg={k: (list(v) if isinstance(v, tuple) else v) for k, v in cfg.items()}, label=cfg_label(cfg), **fin))


CUTS = dict(                                                                               # 单边门槛 (用户口径: 存活 ≤x · 贴市 ≤x · 涨跌 >x; 「下限重要, 上限不必封」)
    surv=[tuple(range(k + 1)) for k in range(NLEV["surv"])],
    dist=[tuple(range(k + 1)) for k in range(NLEV["dist"])],
    mv=[tuple(range(k, NLEV["mv"])) for k in range(NLEV["mv"])],
    vol=[(0,), (1,), (0, 1)],
    win=list(range(NLEV["win"])),
)
CUT_LAB = dict(surv=["≤100 毫秒", "≤1 秒", "≤3 秒", "≤10 秒", "≤30 秒", "≤5 分", "不限"],
               dist=["≤0.05%", "≤0.1%", "≤0.15%", "≤0.2%", "≤0.3%", "≤0.5%", "≤1%", "不限"],
               mv=["不限", ">0.2%", ">0.5%", ">0.75%", ">1%", ">1.5%", ">2%", ">3%"],
               vol=["100–500 万", "≥500 万", "≥100 万"], win=LAB["win"])
NOCOND = dict(surv=len(CUT_LAB["surv"]) - 1, dist=len(CUT_LAB["dist"]) - 1, mv=0, vol=2)    # 「不加这个条件」的取值
TOL = {"斜率 t": 0.3, "逐年单调性": 0.1}                                                      # 平手容差 (E23: 3 分钟 3.58 vs 5 分钟 3.32 视为差别不大)


def _shape(ms: list, tol: float) -> tuple[str, list[int] | None]:
    """用户口径的形状: 与最高值差 ≤tol 的取值 —— 连成一段: 在端部 = 单调 (取最好的一端), 在中间 = 单峰 (一个) / 平台 (多个), 在这段里选;
    全部取值都在容差内 = 平 (参数无关, 不加条件); 分成几段 = 零散尖峰 (无效参数, 不加条件)。样本不足的取值视为断开。"""
    idx = [i for i, v in enumerate(ms) if v is not None]
    if len(idx) < 2:
        return "样本不足", None
    top = max(ms[i] for i in idx)
    near = [i for i in idx if ms[i] >= top - tol]
    if len(near) == len(idx):
        return "平", None
    runs, cur = [], [near[0]]
    for i in near[1:]:
        if i == cur[-1] + 1:
            cur.append(i)
        else:
            runs.append(cur); cur = [i]
    runs.append(cur)
    if len(runs) > 1:
        return "零散尖峰", None
    run = runs[0]
    if len(run) == 1:                                                                      # 只有一个取值突出: 两侧相邻取值都低出两倍容差 → 尖峰 (E23「5 分钟的分布更干净」)
        p = run[0]
        nb = [ms[j] for j in (p - 1, p + 1) if 0 <= j < len(ms) and ms[j] is not None]
        if nb and all(v < top - 2 * tol for v in nb):
            return "尖峰", None
    if run[0] == idx[0] or run[-1] == idx[-1]:
        return "单调", run
    return ("单峰" if len(run) == 1 else "平台"), run


def run_select_cum(D: Dom, start: str, mname: str, min_daily: float, max_rounds: int = 6) -> dict:
    """用户口径: 当前参数上逐个画单边门槛剖面 → 单调取一端 / 单峰取峰 / 平台取平台 (平手看半年段, 再看样本) / 平或无序不加条件 → 坐标轮换。"""
    M = METRICS[mname]; tol = TOL[mname]
    cfg = dict(STARTS[start][0])
    rounds = []
    for rnd in range(1, max_rounds + 1):
        R = dict(round=rnd, start=dict(cfg), steps={})
        for dim in ORDER:
            opts = CUTS[dim]
            res = D.eval([dict(cfg, **{dim: o}) for o in opts])
            rows = [dict(label=CUT_LAB[dim][i], value=(list(o) if isinstance(o, tuple) else o), m=(r.get(M["key"]) if r else None),
                         rho=r.get("rho") if r else None, t=r.get("slope_t") if r else None, half=r.get("half") if r else None,
                         early=r.get("early") if r else None, late=r.get("late") if r else None,
                         daily=r.get("daily", 0) if r else 0, zero=r.get("zero", 1) if r else 1) for i, (o, r) in enumerate(zip(opts, res))]
            okr = [r if (r["m"] is not None and r["daily"] >= min_daily and r["zero"] <= 0.2) else dict(r, m=None) for r in rows]
            shape, run = _shape([r["m"] for r in okr], tol) if dim != "vol" else ("分档比较", None)
            cand = [r for r in okr if r["m"] is not None]
            if dim == "vol" and cand:                                                      # 金额按分档判断 (E15 第七轮 / E20: ≥500 万单独偏弱 → 剔除)
                a_, b_, u_ = rows[0], rows[1], okr[2]
                weak = b_["m"] is None or b_["daily"] < 3 or (a_["m"] is not None and b_["m"] < a_["m"] - tol)
                strong = b_["m"] is not None and okr[1]["m"] is not None and a_["m"] is not None and b_["m"] > a_["m"] + tol
                if strong:
                    choice, why = opts[1], "≥500 万单独明显更强 → 只看 ≥500 万"
                elif weak and not (u_["m"] is not None and okr[0]["m"] is not None and u_["m"] > okr[0]["m"] + tol):
                    choice, why = opts[0], "≥500 万单独偏弱或过稀 → 剔除, 取 100–500 万"
                else:
                    choice, why = opts[2], "两档无明显差别 → 合并, 取 ≥100 万"
                R["steps"][dim] = dict(rows=rows, shape=shape, why=why, value=list(choice))
                cfg[dim] = choice
                continue
            if not cand or shape == "样本不足":
                choice, why = cfg[dim], "样本不足, 保持"
            elif shape in ("平", "零散尖峰", "尖峰") and dim in NOCOND:
                choice, why = opts[NOCOND[dim]], f"{shape} → 不加条件"
            elif shape == "平":
                choice, why = cfg[dim], "平 → 无关, 保持"
            elif shape in ("零散尖峰", "尖峰"):                                                # 窗口没有「不加条件」: 去掉接近最高的尖峰值再看; 仍无规律 → 涨跌条件整体无效, 去掉
                top = max(r["m"] for r in cand)
                rest = [None if (r["m"] is None or r["m"] >= top - tol) else r["m"] for r in okr]
                sh2, run2 = _shape(rest, tol)
                if sh2 in ("单调", "单峰", "平台"):
                    near = [okr[i] for i in run2]
                    b = max(near, key=lambda r: (r["half"] if r["half"] is not None else -9,
                                                 min(r["early"] if r["early"] is not None else -9, r["late"] if r["late"] is not None else -9), r["daily"]))
                    choice, why = b["value"], f"{shape} (去掉后{sh2}) → {b['label']}"
                elif sh2 == "平":
                    b = max([r for r in okr if r["m"] is not None and r["m"] < top - tol], key=lambda r: (r["half"] if r["half"] is not None else -9, r["daily"]))
                    choice, why = b["value"], f"{shape} (去掉后平) → {b['label']}"
                else:
                    choice, why = cfg[dim], f"{shape} (去掉后仍无规律) → 涨跌条件无效, 去掉"
                    cfg["mv"] = FULL["mv"]
            else:
                near = [okr[i] for i in run]
                b = max(near, key=lambda r: (r["half"] if r["half"] is not None else -9,
                                             min(r["early"] if r["early"] is not None else -9, r["late"] if r["late"] is not None else -9), r["daily"]))
                choice = tuple(b["value"]) if isinstance(b["value"], list) else b["value"]
                why = f"{shape} → {b['label']}" + (f" ({'、'.join(r['label'] for r in near)} 在容差内, 取半年段最稳的)" if len(near) > 1 else "")
            R["steps"][dim] = dict(rows=rows, shape=shape, why=why, value=list(choice) if isinstance(choice, tuple) else choice)
            cfg[dim] = choice
        R["end"] = dict(cfg)
        rounds.append(R)
        if R["end"] == R["start"]:
            break
    st = [dict(cfg, ds=k) for k in DS]
    sr = D.eval(st)
    srows = [dict(ds=k, m=r.get(M["key"]) if r else None, rho=r.get("rho") if r else None, t=r.get("slope_t") if r else None, half=r.get("half") if r else None,
                  early=r.get("early") if r else None, late=r.get("late") if r else None, daily=r.get("daily", 0) if r else 0, zero=r.get("zero", 1) if r else 1)
             for k, r in zip(DS, sr)]
    base_m = srows[0]["m"]
    better = [r for r in srows[1:] if r["m"] is not None and base_m is not None and r["m"] > base_m + tol and r["daily"] >= min_daily and r["zero"] <= 0.2]
    cfg["ds"] = max(better, key=lambda r: r["m"])["ds"] if better else "买卖合计"           # 强化: 超过买卖合计一个容差才采用
    fin = D.eval([cfg])[0]
    return dict(mode="单边门槛", start=start, metric=mname, rounds=rounds, converged=rounds[-1]["end"] == rounds[-1]["start"], strengthen=srows,
                final=dict(cfg={k: (list(v) if isinstance(v, tuple) else v) for k, v in cfg.items()}, label=cfg_label(cfg), **fin))


MSD = OUT / "timing_own_select_ms"
MS_GRID = dict(surv=[(0, 1), (0, 1, 2, 3), FULL["surv"]], dist=[(0, 1), (0, 1, 2, 3, 4, 5), FULL["dist"]],
               mv=[FULL["mv"], (2, 3, 4, 5, 6, 7), (4, 5, 6, 7)], win=[W(2), W(5)], vol=[(0,), (0, 1)])


def _key(cfg: dict) -> str:
    return json.dumps({k: (list(v) if isinstance(v, tuple) else v) for k, v in sorted(cfg.items()) if k != "ds"}, ensure_ascii=False)


def multistart(doms: list[str], aggs: list[int], mname: str = "斜率 t") -> None:
    """108 个起点各自轮换到不动点 → 汇总各指数的不动点 (被几个起点走到 · 斜率 t), 取斜率 t 最高者; 对它补一轮剖面 (逐参数形状与选择) 与方向强化检验。"""
    closes = PS.load_closes()
    act = activity()
    MSD.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    starts = [dict(vol=v, surv=s, dist=d, win=w, mv=m, ds="买卖合计") for v, s, d, w, m in
              product(MS_GRID["vol"], MS_GRID["surv"], MS_GRID["dist"], MS_GRID["win"], MS_GRID["mv"])]
    for dom in doms:
        md = max(3.0, MIN_DAILY_HS300 * act[dom] / act["hs300"])
        path = MSD / f"{dom}.json"                                                          # 每个指数一个文件 (可多进程分指数并行)
        res = json.loads(path.read_text()) if path.exists() else {}
        res["activity"] = act[dom]
        for agg in aggs:
            D = Dom(dom, agg, closes[dom])
            fps, nonconv = {}, 0
            for st in starts:
                STARTS["_ms"] = (st, st)
                r = run_select_cum(D, "_ms", mname, md, max_rounds=8)
                if not r["converged"]:
                    nonconv += 1; continue
                end = dict(r["rounds"][-1]["end"])
                k = _key(end)
                f = fps.setdefault(k, dict(cfg={a: (list(b) if isinstance(b, tuple) else b) for a, b in end.items()}, n=0,
                                           **{x: D.eval([end])[0].get(x) for x in ("rho", "slope_t", "half", "half_pos", "daily", "top_net", "expo")}))
                f["n"] += 1
            fl = sorted(fps.values(), key=lambda x: (not ((x["rho"] or -9) >= 0.5 and (x["slope_t"] or -9) >= 2), -(x["slope_t"] if x["slope_t"] is not None else -9)))
            for f in fl:
                c = {a: (tuple(b) if isinstance(b, list) else b) for a, b in f["cfg"].items()}
                f["label"] = cfg_label(c)
            best = fl[0] if fl and (fl[0]["rho"] or -9) >= 0.5 and (fl[0]["slope_t"] or -9) >= 2 else None   # 合格: 逐年单调性 ≥0.5 且斜率 t ≥2
            out = dict(min_daily=round(md, 1), n_starts=len(starts), nonconv=nonconv, fixed_points=fl[:30], n_fixed=len(fl))
            if best:                                                                        # 在最优不动点上再跑一轮: 逐参数剖面即「为什么选它」
                bc = {a: (tuple(b) if isinstance(b, list) else b) for a, b in best["cfg"].items()}
                STARTS["_ms"] = (bc, bc)
                tr = run_select_cum(D, "_ms", mname, md, max_rounds=1)
                out["best"] = dict(best, trace=tr["rounds"][0]["steps"], strengthen=tr["strengthen"], final=tr["final"])
            res[AGGS[agg]] = out
            b = out.get("best")
            print(f"{PS.DOMAINS[dom][0]} · {AGGS[agg]}: 不动点 {len(fl)} 个 (未收敛 {nonconv}) · 最优 {b['label'] if b else '无'} "
                  f"t {None if not b else round(b['slope_t'], 2)} 逐年 {None if not b else b['rho']} 被 {None if not b else b['n']} 个起点走到 · {time.time() - t0:.0f}s", flush=True)
            path.write_text(json.dumps(res, ensure_ascii=False, default=float))
    STARTS.pop("_ms", None)
    print(f"写出 {MSD}")


# ───────────────────────── E34: 所有指数通用的一组参数 ─────────────────────────
CDIR = OUT / "timing_own_common"
DSL = list(DS)


def _cum_block(H: np.ndarray, w: int, ds: str) -> np.ndarray:
    """一个 (窗口, 方向) 下全部单边门槛组合的分子: 列 = ((金额 3 × 存活 7) × 距离 8) × 涨跌门槛 8, 与 CUTS 同序。"""
    y = H[:, :, :, :, w][..., list(DS[ds])].sum(-1, dtype=np.float64)                     # 日 × 金额 2 × 存活 × 距离 × 涨跌幅
    y = np.stack([y[:, 0], y[:, 1], y[:, 0] + y[:, 1]], axis=1)                          # 金额: 100–500 万 / ≥500 万 / ≥100 万
    y = np.cumsum(np.cumsum(y, axis=2), axis=3)                                          # 存活 ≤x · 距离 ≤x
    y = np.flip(np.cumsum(np.flip(y, 4), axis=4), 4)                                      # 涨跌 >x
    return y.reshape(len(y), -1)


def common(doms: list[str]) -> None:
    """每个指数: 全部单边门槛组合 × 窗口 × 方向 × 聚合 的全期指标 → logs/runs/timing_own_common/<指数>.parquet"""
    closes = PS.load_closes()
    CDIR.mkdir(parents=True, exist_ok=True)
    grid = np.array(list(product(range(3), range(NLEV["surv"]), range(NLEV["dist"]), range(NLEV["mv"]))))
    t0 = time.time()
    for dom in doms:
        parts = []
        for agg in (0, 1):
            D = Dom(dom, agg, closes[dom])
            for w in range(NLEV["win"]):
                for di, ds in enumerate(DSL):
                    N = _cum_block(D.H, w, ds); E = _cum_block(D.Heq, w, ds)[D.s0:]
                    res = beval(N, D.dates, D.close)
                    g = lambda k: [np.nan if not r or r.get(k) is None else r[k] for r in res]   # noqa: E731
                    parts.append(pd.DataFrame(dict(agg=agg, vi=grid[:, 0], si=grid[:, 1], di=grid[:, 2], mi=grid[:, 3], w=w, ds=di,
                                                   rho=g("rho"), t=g("slope_t"), half=g("half"), early=g("early"), late=g("late"),
                                                   daily=E.mean(0), zero=(E == 0).mean(0))))
            del D
            print(f"[common] {PS.DOMAINS[dom][0]} · {AGGS[agg]} 完成 · {time.time() - t0:.0f}s", flush=True)
        df = pd.concat(parts, ignore_index=True)
        for c in ("agg", "vi", "si", "di", "mi", "w", "ds"):
            df[c] = df[c].astype("int8")
        df.to_parquet(CDIR / f"{dom}.parquet", index=False)
        print(f"[common] 写出 {CDIR / f'{dom}.parquet'} ({len(df)} 行)", flush=True)


CK = ["agg", "vi", "si", "di", "mi", "w", "ds"]
CDIMS = ("di", "si", "vi", "mi", "w")                                                     # 同 E33 顺序: 距离 → 存活 → 金额 → 涨跌门槛 → 窗口
CNAME = dict(di="dist", si="surv", vi="vol", mi="mv", w="win")


def common_wide() -> pd.DataFrame:
    """6 个指数合并: 每个组合各指数的斜率 t / 逐年 / 半年段 (样本不达标记空) + 最差指数斜率 t。"""
    act = {d: json.loads((MSD / f"{d}.json").read_text())["activity"] for d in DOMS}
    frames = []
    for d in DOMS:
        x = pd.read_parquet(CDIR / f"{d}.parquet")
        x = x[~((x.mi == 0) & (x.ds <= 2) & (x.w > 0))]                                   # 不加涨跌条件时窗口无关, 去重 (查表时统一映射到窗口 0)
        md = max(3.0, MIN_DAILY_HS300 * act[d] / act["hs300"])
        ok = (x.daily >= md) & (x.zero <= 0.2) & x.t.notna()
        x = x.assign(t=x.t.where(ok), rho=x.rho.where(ok), half=x.half.where(ok))
        frames.append(x.set_index(CK)[["t", "rho", "half", "daily"]].add_suffix("_" + d))
    W = pd.concat(frames, axis=1)
    T_ = W[[f"t_{d}" for d in DOMS]]; R_ = W[[f"rho_{d}" for d in DOMS]]
    W["min_t"] = T_.min(axis=1, skipna=False); W["mean_t"] = T_.mean(axis=1)
    W["min_rho"] = R_.min(axis=1, skipna=False); W["mean_half"] = W[[f"half_{d}" for d in DOMS]].mean(axis=1)
    W["n_good"] = ((T_ >= 2).values & (R_ >= 0.5).values).sum(1)
    return W


def _ckey(k: dict) -> tuple:
    w = 0 if (k["mi"] == 0 and k["ds"] <= 2) else k["w"]                                 # 不加涨跌条件时窗口无关
    return (k["agg"], k["vi"], k["si"], k["di"], k["mi"], w, k["ds"])


def _coord(W: pd.DataFrame, start: dict, tol: float, max_rounds: int = 8) -> dict:
    """E33 用户口径的坐标轮换, 统计量 = 6 个指数里最差的斜率 t。"""
    cur = dict(start)
    rounds = []
    for rnd in range(1, max_rounds + 1):
        st = dict(cur); steps = {}
        for dim in CDIMS:
            n = 3 if dim == "vi" else NLEV[CNAME[dim]]
            rows = []
            for v in range(n):
                k = _ckey(dict(cur, **{dim: v}))
                r = W.loc[k] if k in W.index else None
                rows.append(dict(v=v, m=None if r is None or pd.isna(r.min_t) else float(r.min_t),
                                 half=None if r is None or pd.isna(r.mean_half) else float(r.mean_half),
                                 rho=None if r is None or pd.isna(r.min_rho) else float(r.min_rho)))
            ms = [r["m"] for r in rows]
            if dim == "vi":                                                                  # 金额: 三选一, 平手取 ≥100 万以外的更纯一档仅当另一档明显偏弱 (同 E33 分档规则的最差指数版)
                a_, b_, u_ = ms
                if b_ is not None and a_ is not None and b_ > a_ + tol:
                    ch = 1
                elif a_ is not None and (b_ is None or b_ < a_ - tol) and not (u_ is not None and u_ > a_ + tol):
                    ch = 0
                else:
                    ch = 2 if u_ is not None else cur[dim]
                why = "分档比较"
            else:
                shape, run = _shape(ms, tol)
                if shape in ("单调", "单峰", "平台"):
                    ch = max((rows[i] for i in run), key=lambda r: (r["half"] if r["half"] is not None else -9, r["rho"] if r["rho"] is not None else -9))["v"]
                elif shape == "平" or shape == "样本不足":
                    ch = cur[dim] if dim == "w" else ({"di": NLEV["dist"] - 1, "si": NLEV["surv"] - 1, "mi": 0}[dim] if shape == "平" else cur[dim])
                elif dim == "w":
                    top = max(m for m in ms if m is not None)
                    rest = [None if (m is None or m >= top - tol) else m for m in ms]
                    sh2, run2 = _shape(rest, tol)
                    if sh2 in ("单调", "单峰", "平台"):
                        ch = max((rows[i] for i in run2), key=lambda r: (r["half"] if r["half"] is not None else -9))["v"]
                    else:
                        ch = cur[dim]; cur["mi"] = 0
                else:
                    ch = {"di": NLEV["dist"] - 1, "si": NLEV["surv"] - 1, "mi": 0}[dim]
                why = shape
            steps[dim] = dict(rows=rows, why=why, value=ch)
            cur[dim] = ch
        rounds.append(dict(start=st, steps=steps, end=dict(cur)))
        if cur == st:
            return dict(rounds=rounds, converged=True, end=cur)
    return dict(rounds=rounds, converged=False, end=cur)


def common_select() -> None:
    """各 (聚合 × 方向) 结构下 108 起点轮换 → 合格 (6 个指数都 逐年 ≥0.5 且 t ≥2) 不动点里最差指数 t 最高者 → 强化检验 (须比 等权 · 买卖合计 高出 0.3)。"""
    tol = TOL["斜率 t"]
    W = common_wide()
    W.to_parquet(OUT / "timing_own_common_wide.parquet")
    idx = lambda d, cut: CUTS[d].index(cut)                                                  # noqa: E731
    starts = [dict(vi=idx("vol", v), si=idx("surv", s), di=idx("dist", d_), w=w, mi=idx("mv", m)) for v, s, d_, w, m in
              product(MS_GRID["vol"], MS_GRID["surv"], MS_GRID["dist"], MS_GRID["win"], MS_GRID["mv"])]
    structs = {}
    for agg, ds in product((0, 1), range(len(DSL))):
        fps, nonconv = {}, 0
        for st in starts:
            r = _coord(W, dict(st, agg=agg, ds=ds), tol)
            if not r["converged"]:
                nonconv += 1; continue
            k = _ckey(r["end"])
            if k not in W.index or pd.isna(W.loc[k].min_t):
                continue
            f = fps.setdefault(k, dict(key=list(map(int, k)), n=0, **{c: float(W.loc[k][c]) for c in ("min_t", "mean_t", "min_rho", "mean_half", "n_good")}))
            f["n"] += 1
        fl = sorted(fps.values(), key=lambda x: (x["n_good"] < 6, -x["min_t"]))
        structs[f"{agg}|{ds}"] = dict(agg=agg, ds=ds, fixed=fl[:12], nonconv=nonconv, best=fl[0] if fl else None)
        b = fl[0] if fl else None
        print(f"{AGGS[agg]} · {DSL[ds]}: 不动点 {len(fl)} (未收敛 {nonconv}) · 最优 {'无' if not b else _clabel(tuple(b['key']))} "
              f"最差指数 t {None if not b else round(b['min_t'], 2)} 合格指数 {None if not b else int(b['n_good'])}/6", flush=True)
    base = structs["0|0"]["best"]
    cands = [s["best"] for s in structs.values() if s["best"] and s["best"]["n_good"] == 6]
    pick = base if base and base["n_good"] == 6 else None
    for c in sorted(cands, key=lambda x: -x["min_t"]):
        if pick is None or c["min_t"] > pick["min_t"] + tol:
            pick = c if (pick is None or c["min_t"] > (base["min_t"] if base else -9) + tol) else pick
            break
    out = dict(tol=tol, structs=structs, pick=pick, base=base)
    if pick:
        k = tuple(pick["key"])
        tr = _coord(W, dict(zip(CK, k)), tol, max_rounds=1)
        out["trace"] = tr["rounds"][0]["steps"]
        out["per_dom"] = {d: {x: (None if pd.isna(W.loc[k][f"{x}_{d}"]) else float(W.loc[k][f"{x}_{d}"])) for x in ("t", "rho", "half", "daily")} for d in DOMS}
        print(f"\n选定通用参数: {_clabel(k)} | 最差指数 t {pick['min_t']:.2f} | " +
              " ".join(f"{PS.DOMAINS[d][0]} {out['per_dom'][d]['t']:.2f}/{out['per_dom'][d]['rho']:.2f}" for d in DOMS))
    clean = lambda o: ({str(k_): clean(v) for k_, v in o.items()} if isinstance(o, dict) else [clean(v) for v in o] if isinstance(o, (list, tuple))   # noqa: E731
                       else None if isinstance(o, float) and not np.isfinite(o) else int(o) if isinstance(o, np.integer) else float(o) if isinstance(o, np.floating) else o)
    (OUT / "timing_own_common_select.json").write_text(json.dumps(clean(out), ensure_ascii=False))


def common_review() -> None:
    """规则选出的通用参数 (强化检验: 最简结构 等权 · 买卖合计 → 须高出 0.3) 在各指数的全期 / 样本外 / 稳健性 / 净值, 与各指数自选 (E33) 对比 → 页面。"""
    tol = TOL["斜率 t"]
    J = json.loads((OUT / "timing_own_common_select.json").read_text())
    W = pd.read_parquet(OUT / "timing_own_common_wide.parquet")
    base = J["structs"]["0|0"]["best"]
    bests = sorted([s["best"] for s in J["structs"].values() if s["best"]], key=lambda x: -x["min_t"])
    pick = bests[0] if bests and (base is None or bests[0]["min_t"] > base["min_t"] + tol) else base
    k = tuple(pick["key"])
    agg, vi, si, di, mi, w, ds = k
    cfg = _ckey_cfg(vi, si, di, mi, w, ds)
    own = json.loads((OUT / "timing_own_select.json").read_text())["doms"]
    closes = PS.load_closes()
    doms = {}
    for d in DOMS:
        D = Dom(d, agg, closes[d])
        num = pd.Series(D._num(1, cfg), index=D.dates)
        c = closes[d]
        ev = OWN.eval_one(num, 1.0, c)
        rob = {f"{wn}|{kk}": OWN.eval_one(num, 1.0, c, k=kk, win=wn)["full"]["slope_t"] for wn in (120, 250) for kk in (4, 5)}
        rr = T.run(pd.DataFrame({"num": num, "den": 1.0}), close=lambda idx, cc=c: cc.reindex(cc.index.union(idx)).ffill())
        dts = [x for x, _ in rr["nav"]["无条件持有"]]
        keep = sorted(set(range(0, len(dts), 3)) | {len(dts) - 1})
        o = own.get(d, {})
        doms[d] = dict(eval={p: {x: ev[p].get(x) for x in ("rho", "slope_t", "half", "half_pos", "top_net", "bench", "expo", "years")} for p in ("is", "oos", "full")},
                       robust=rob, daily=float(W.loc[k][f"daily_{d}"]),
                       nav=dict(nd=[dts[i] for i in keep], nv={kk: [v[i][1] for i in keep] for kk, v in rr["nav"].items()} | {"top_net": [rr["top_net"][i][1] for i in keep]},
                                years={y: v["mean_pct"] for y, v in rr["years"].items()}),
                       own=None if not o.get("use") else dict(label=("市值加权 · " if o["use"] == "市值加权笔数" else "等权 · ") + o["label"], t=o["eval"]["full"]["slope_t"], rho=o["eval"]["full"]["rho"],
                                                              top_net=o["eval"]["full"]["top_net"]))
        f = ev["full"]
        print(f"{PS.DOMAINS[d][0]}: 通用 逐年 {f['rho']} t {f['slope_t']:.2f} 顶档 {f['top_net']}% (指数 {f['bench']}%) | 2025 {ev['oos']['rho']} / {None if ev['oos']['slope_t'] is None else round(ev['oos']['slope_t'], 2)} | 稳健 {min(rob.values()):.2f}–{max(rob.values()):.2f}"
              + (f" | 自选 t {doms[d]['own']['t']:.2f}" if doms[d]["own"] else " | 自选 无"), flush=True)
    G = W[W.n_good == 6].sort_values("min_t", ascending=False)
    allq = [dict(label=_clabel(kk), min_t=float(r.min_t), mean_t=float(r.mean_t), sell=int(kk[6]) == DSL.index("只看卖单"), cap=int(kk[0]) == 1) for kk, r in G.iterrows()]
    tr = _coord(W, dict(zip(CK, k)), tol, max_rounds=1)["rounds"][0]["steps"]
    lab = {"di": CUT_LAB["dist"], "si": CUT_LAB["surv"], "vi": CUT_LAB["vol"], "mi": CUT_LAB["mv"], "w": CUT_LAB["win"]}
    trace = {dm: dict(why=s["why"], value=lab[dm][s["value"]], rows=[dict(label=lab[dm][x["v"]], m=x["m"]) for x in s["rows"]]) for dm, s in tr.items()}
    structs = [dict(agg=AGGS[s["agg"]], ds=DSL[s["ds"]], label=None if not s["best"] else _clabel(tuple(s["best"]["key"])),
                    min_t=None if not s["best"] else s["best"]["min_t"], n_good=None if not s["best"] else s["best"]["n_good"]) for s in J["structs"].values()]
    out = dict(label=_clabel(k), min_t=pick["min_t"], n_good=pick["n_good"], base=None if not base else dict(label=_clabel(tuple(base["key"])), min_t=base["min_t"]),
               doms=doms, names={d: PS.DOMAINS[d][0] for d in DOMS}, allq=allq, n_valid=int(W.min_t.notna().sum()), trace=trace, structs=structs, tol=tol)
    clean = lambda o: ({str(a): clean(b) for a, b in o.items()} if isinstance(o, dict) else [clean(v) for v in o] if isinstance(o, (list, tuple))   # noqa: E731
                       else None if isinstance(o, float) and not np.isfinite(o) else int(o) if isinstance(o, np.integer) else float(o) if isinstance(o, np.floating) else o)
    data = json.dumps(clean(out), ensure_ascii=False, separators=(",", ":"))
    (OUT / "timing_own_common.json").write_text(data)
    tpl = (Path(__file__).parent / "timing_own_common.html").read_text()
    assert "</script>" not in data and "DATA_BLOB" in tpl
    (OUT / "timing_own_common.html").write_text(tpl.replace("DATA_BLOB", data))
    print(f"写出 {OUT / 'timing_own_common.html'}")


def _clabel(k: tuple) -> str:
    agg, vi, si, di, mi, w, ds = k
    return ("市值加权" if agg else "等权") + " · " + cfg_label(_ckey_cfg(vi, si, di, mi, w, ds))


def _ckey_cfg(vi, si, di, mi, w, ds) -> dict:
    return dict(vol=CUTS["vol"][vi], surv=CUTS["surv"][si], dist=CUTS["dist"][di], mv=CUTS["mv"][mi], win=int(w), ds=DSL[ds])


def _tup(cfg: dict) -> dict:
    return {a: (tuple(b) if isinstance(b, list) else b) for a, b in cfg.items()}


def summarize() -> None:
    """各指数: 两种聚合的最优不动点 → 聚合强化 (市值加权须高出等权一个容差) → 选定指标的全期 / 样本外 / 稳健性 / 净值时序。"""
    closes = PS.load_closes()
    tol = TOL["斜率 t"]
    out = dict(doms={}, tol=tol, labels=dict(dom={d: PS.DOMAINS[d][0] for d in DOMS}), cut_lab=CUT_LAB,
               official=_key(STARTS["正式参数"][0]))
    for dom in DOMS:
        ms = json.loads((MSD / f"{dom}.json").read_text())
        bests = {agg: ms[agg].get("best") for agg in AGGS if agg in ms}
        eq, cap = bests.get("等权笔数"), bests.get("市值加权笔数")
        fps = {agg: [dict(n=f["n"], t=f["slope_t"], rho=f["rho"], half=f["half"], half_pos=f["half_pos"], daily=f["daily"], label=f["label"],
                          official=_key(_tup(f["cfg"])) == out["official"]) for f in ms[agg]["fixed_points"][:10]] for agg in ms if agg in AGGS}
        if not eq and not cap:                                                              # 两种聚合都没有合格的不动点
            out["doms"][dom] = dict(use=None, label="无合格指标", fixed=fps, n_fixed={a: ms[a]["n_fixed"] for a in ms if a in AGGS}, min_daily=ms["等权笔数"]["min_daily"])
            print(f"{PS.DOMAINS[dom][0]}: 无合格指标 (不动点里没有 逐年单调性 ≥0.5 且斜率 t ≥2 的)", flush=True)
            continue
        use = "市值加权笔数" if (cap and (not eq or (cap["final"]["slope_t"] or -9) > (eq["final"]["slope_t"] or -9) + tol)) else "等权笔数"
        ch = bests[use]
        cfg = _tup(ch["final"]["cfg"])
        D = Dom(dom, AGGS.index(use), closes[dom])
        num = pd.Series(D._num(1, cfg), index=D.dates)
        c = closes[dom]
        ev = OWN.eval_one(num, 1.0, c)
        rob = {f"{w}|{k}": {x: ev2["full"][x] for x in ("rho", "slope_t")} for w in (120, 250) for k in (4, 5)
               for ev2 in [OWN.eval_one(num, 1.0, c, k=k, win=w)]}
        rr = T.run(pd.DataFrame({"num": num, "den": 1.0}), close=lambda idx, cc=c: cc.reindex(cc.index.union(idx)).ffill())
        dts = [x for x, _ in rr["nav"]["无条件持有"]]
        keep = sorted(set(range(0, len(dts), 3)) | {len(dts) - 1})
        nav = dict(nd=[dts[i] for i in keep], nv={kk: [v[i][1] for i in keep] for kk, v in rr["nav"].items()} | {"top_net": [rr["top_net"][i][1] for i in keep]},
                   bins=rr["bins"], years={y: v["mean_pct"] for y, v in rr["years"].items()})
        out["doms"][dom] = dict(use=use, label=ch["final"]["label"], cfg=ch["final"]["cfg"], n=ch["n"], n_fixed={a: ms[a]["n_fixed"] for a in ms if a in AGGS},
                                min_daily=ms[use]["min_daily"], alt={a: (dict(label=b["final"]["label"], t=b["final"]["slope_t"], rho=b["final"]["rho"]) if b else None)
                                                                     for a, b in bests.items()},
                                eval={p: {x: ev[p].get(x) for x in ("rho", "slope_t", "half", "half_pos", "top_net", "bench", "expo", "years", "mean_bp", "n")} for p in ("is", "oos", "full")},
                                robust=rob, nav=nav, trace=ch["trace"], strengthen=ch["strengthen"], fixed=fps)
        f = ev["full"]
        print(f"{PS.DOMAINS[dom][0]}: {use} · {ch['final']['label']} | 全期 逐年 {f['rho']} 斜率 t {round(f['slope_t'], 2)} 顶档 {f['top_net']}% (指数 {f['bench']}%) "
              f"| 样本外 2025 {ev['oos']['rho']} / {None if ev['oos']['slope_t'] is None else round(ev['oos']['slope_t'], 2)} | 稳健 {min(v['slope_t'] for v in rob.values()):.2f}–{max(v['slope_t'] for v in rob.values()):.2f}", flush=True)
    clean = lambda o: ({k: clean(v) for k, v in o.items()} if isinstance(o, dict) else [clean(v) for v in o] if isinstance(o, (list, tuple))   # noqa: E731
                     else None if isinstance(o, float) and not np.isfinite(o) else int(o) if isinstance(o, np.integer) else float(o) if isinstance(o, np.floating) else o)
    (OUT / "timing_own_select.json").write_text(json.dumps(clean(out), ensure_ascii=False, separators=(",", ":")))
    print(f"写出 {OUT / 'timing_own_select.json'}")


def review() -> None:
    data = (OUT / "timing_own_select.json").read_text()
    tpl = (Path(__file__).parent / "timing_own_select.html").read_text()
    assert "</script>" not in data and "DATA_BLOB" in tpl
    (OUT / "timing_own_select.html").write_text(tpl.replace("DATA_BLOB", data))
    print(f"写出 {OUT / 'timing_own_select.html'}")


def cfg_label(cfg: dict) -> str:
    def span(dim):
        lv = cfg[dim]
        if tuple(lv) == FULL[dim]:
            return {"vol": "≥100 万", "surv": "存活不限", "dist": "距离不限", "mv": "涨跌不限"}[dim]
        lo, hi = lv[0], lv[-1]
        if dim == "surv":
            return f"存活 ≤{['100 毫秒', '1 秒', '3 秒', '10 秒', '30 秒', '5 分', '不限'][hi]}" if lo == 0 else f"存活 {LAB['surv'][lo].split('–')[0]}–{LAB['surv'][hi].split('–')[-1]}"
        if dim == "dist":
            ed = ["0.05%", "0.1%", "0.15%", "0.2%", "0.3%", "0.5%", "1%"]
            return f"贴市 ≤{ed[hi]}" if lo == 0 else (f"离市 >{ed[lo - 1]}" if hi == NLEV['dist'] - 1 else f"距离 {ed[lo - 1]}–{ed[hi]}")
        if dim == "mv":
            ed = ["0.2%", "0.5%", "0.75%", "1%", "1.5%", "2%", "3%"]
            return f"涨跌 >{ed[lo - 1]}" if hi == NLEV['mv'] - 1 and lo > 0 else (f"涨跌 ≤{ed[hi]}" if lo == 0 else f"涨跌 {ed[lo - 1]}–{ed[hi]}")
        return LAB["vol"][lo] if lo == hi else "≥100 万"
    mvl = span("mv")
    return " · ".join([span("vol"), span("surv"), span("dist")] + ([] if mvl == "涨跌不限" and cfg["ds"] in ("买卖合计", "只看买单", "只看卖单")
                                                                    else [f"近 {WINDOWS[cfg['win']]} 分钟{mvl.replace('涨跌', '')}" if mvl != "涨跌不限" else f"近 {WINDOWS[cfg['win']]} 分钟方向"]) + [cfg["ds"]])


def activity() -> dict:
    """各指数开盘大单撤单的日均笔数 (全部条件不限) → 区间搜索的最小日均笔数按沪深300 的 30 笔等比缩放。"""
    out = {}
    for dom in DOMS:
        dates, H = load_fine(dom, 0)
        s0 = int(np.searchsorted(dates, pd.Timestamp(T.START)))
        out[dom] = float(H[s0:, :, :, :, 0].sum(axis=(1, 2, 3, 4, 5)).mean())               # 窗口维取一个 (各窗口事件相同)
    return out


def select(doms: list[str], aggs: list[int], starts: list[str], metrics: list[str], mode: str = "cum") -> None:
    closes = PS.load_closes()
    act = activity()
    path = OUT / "timing_own_select_runs.json"
    res = json.loads(path.read_text()) if path.exists() else {}
    res.setdefault("activity", act); res.setdefault("runs", {})
    t0 = time.time()
    for dom in doms:
        md = max(3.0, MIN_DAILY_HS300 * act[dom] / act["hs300"])
        for agg in aggs:
            D = Dom(dom, agg, closes[dom])
            for st, mn in product(starts, metrics):
                r = run_select_cum(D, st, mn, md) if mode == "cum" else run_select(D, st, mn, md)
                r["min_daily"] = round(md, 1)
                key = f"{mode}|{dom}|{AGGS[agg]}|{st}|{mn}"
                res["runs"][key] = r
                f = r["final"]
                print(f"{PS.DOMAINS[dom][0]} · {AGGS[agg]} · 起点 {st} · {mn}: {len(r['rounds'])} 轮{'' if r['converged'] else ' (未收敛)'} → {f['label']} "
                      f"| 逐年 {f.get('rho')} 斜率 t {None if f.get('slope_t') is None else round(f['slope_t'], 2)} 日均 {f.get('daily')} · {time.time() - t0:.0f}s", flush=True)
                path.write_text(json.dumps(res, ensure_ascii=False, default=float))
    print(f"写出 {path}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["hist", "check", "verify", "select", "multistart", "summarize", "review", "common", "common_select", "common_review"])
    ap.add_argument("--shard", default="0/1")
    ap.add_argument("--n", type=int, default=240)
    ap.add_argument("--doms", default=",".join(DOMS))
    ap.add_argument("--aggs", default="0,1")
    ap.add_argument("--starts", default=",".join(STARTS))
    ap.add_argument("--metrics", default=",".join(METRICS))
    ap.add_argument("--mode", default="cum", choices=["cum", "ctx"])                         # cum = 单边门槛 · 当前参数上的剖面 (用户口径); ctx = E20 程序原样
    a = ap.parse_args()
    {"hist": lambda: hist(a.shard), "check": check, "verify": lambda: verify(a.n),
     "select": lambda: select(a.doms.split(","), [int(x) for x in a.aggs.split(",")], a.starts.split(","), a.metrics.split(","), a.mode),
     "multistart": lambda: multistart(a.doms.split(","), [int(x) for x in a.aggs.split(",")]), "summarize": summarize, "review": review,
     "common": lambda: common(a.doms.split(",")), "common_select": common_select, "common_review": common_review}[a.cmd]()
