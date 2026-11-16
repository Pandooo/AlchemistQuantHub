"""各指数自己的择时指标 (SPEC E32): 每个指数只用自己成分股的开盘大单撤单, 研究条件 × 方向 × 聚合方式, 样本内选、样本外验。

固定条件: 委托金额 ≥100 万 · 9:30–10:00 下单 · 剔除占位价 (E31 事件表)。规则同正式择时 (timing.py): 5 日均 · 120 日分位 · 4 档 · 刷新持有 5 日。
样本内 2021-09 – 2024-12 (选指标), 样本外 2025-01 – 2026-03 (验证)。

子命令 (项目根目录运行):
  counts [--shard i/n]  逐日: 事件 → 互斥格 (金额 4 × 存活 3 × 位置 7 × 三窗口异动 28 × 买卖 2 = 4,704 格) → 个股 × 1,080 个条件的笔数 (稀疏乘)
                        → 各指数 × 5 种聚合 (笔数 / 有事件股数 / Σlog(1+笔数) / 流通市值加权笔数 / 流通市值加权有事件股比例)
                        → logs/runs/timing_own_parts/<日>.npz (已有跳过)
  eval [--workers 2]    全部候选 (聚合 × 条件 + 占比 + 买卖失衡 + 追涨失衡) 的样本内 / 样本外 / 全期指标, 平台选择, 样本内外秩相关
                        → logs/runs/timing_own.json
  review                结果页 (模板 timing_index_own.html) → logs/runs/timing_own.html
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
from scipy import sparse
from scipy.stats import spearmanr

ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(Path(__file__).parent))
import timing as T                                                                        # noqa: E402
import timing_param_space as PS                                                           # noqa: E402

PARTS = ROOT / "logs/runs/timing_own_parts"
OUT = ROOT / "logs/runs"
DOMS = ("all", "hs300", "sse50", "csi500", "chinext", "star50")
IS_END, OOS_START = pd.Timestamp("2024-12-31"), pd.Timestamp("2025-01-01")
REL_TH = 0.005                                                                             # 相对大单: 委托额 ≥ 个股当日成交额的 0.5%
MV_WIN, MV_TH = (2, 5, 15), (0.005, 0.01, 0.015)                                           # 异动: 近 2 分钟 >0.5% / 近 5 分钟 >1% / 近 15 分钟 >1.5% (E31 匹配)
FORMS = ("笔数", "有事件股数", "Σlog(1+笔数)", "市值加权笔数", "市值加权有事件股比例")

# ── 互斥格 ──
N_SIZE, N_SURV, N_PLACE, N_MOVE, N_DIR = 4, 3, 7, 28, 2                                   # 金额: A低 A高 B低 B高 (A=100–500 万, B=≥500 万; 高 = 相对大单)
NCELL = N_SIZE * N_SURV * N_PLACE * N_MOVE * N_DIR                                         # 位置: ≤0.1 / 0.1–0.2 / 0.2–0.5 越过 / 0.2–0.5 后面 / >0.5 越过 / >0.5 后面 / 无参照

SIZES = {"100–500 万": (0, 1), "≥500 万": (2, 3), "≥100 万": (0, 1, 2, 3), "相对大单": (1, 3)}
SURVS = {"≤1 秒": (0,), "≤10 秒": (0, 1), "存活不限": (0, 1, 2)}
PLACES = {"贴市 ≤0.1%": (0,), "贴市 ≤0.2%": (0, 1), "越过市价 >0.2%": (2, 4), "挂在后面 >0.2%": (3, 5), "位置不限": (0, 1, 2, 3, 4, 5)}
MOVES = {"异动不限": None, "近 2 分钟 >0.5%": 0, "近 5 分钟 >1%": 1, "近 15 分钟 >1.5%": 2}
DIRS_NONE = ("买卖合计", "只看买单", "只看卖单")
DIRS_MOVE = DIRS_NONE + ("追涨", "逆向")


def _move_classes(code: np.ndarray, w: int) -> np.ndarray:
    """move 码 (0–26 = c2*9 + c5*3 + c15, 27 = 无参照) → 第 w 个窗口的类 (0 平静 / 1 涨超门槛 / 2 跌超门槛 / -1 无参照)。"""
    c = np.array([(m // 9, (m // 3) % 3, m % 3)[w] if m < 27 else -1 for m in range(N_MOVE)])
    return c[code]


def conditions() -> list[dict]:
    out = []
    for (sz, si), (sv, vi), (pl, pi), (mv, wi) in product(SIZES.items(), SURVS.items(), PLACES.items(), MOVES.items()):
        for dr in (DIRS_NONE if wi is None else DIRS_MOVE):
            out.append(dict(size=sz, surv=sv, place=pl, move=mv, dir=dr, _s=si, _v=vi, _p=pi, _w=wi))
    return out


def cond_mask(conds: list[dict]) -> sparse.csr_matrix:
    """格 × 条件 的 0/1 矩阵。"""
    cells = np.arange(NCELL)
    dr = cells % N_DIR; rest = cells // N_DIR
    mv = rest % N_MOVE; rest //= N_MOVE
    pl = rest % N_PLACE; rest //= N_PLACE
    sv = rest % N_SURV; sz = rest // N_SURV
    mvc = [_move_classes(mv, w) for w in range(3)]
    cols = []
    for c in conds:
        m = np.isin(sz, c["_s"]) & np.isin(sv, c["_v"]) & np.isin(pl, c["_p"])
        w = c["_w"]
        if w is not None:
            k = mvc[w]
            m &= (k == 1) | (k == 2)
            if c["dir"] == "追涨":
                m &= ((dr == 0) & (k == 1)) | ((dr == 1) & (k == 2))
            elif c["dir"] == "逆向":
                m &= ((dr == 0) & (k == 2)) | ((dr == 1) & (k == 1))
        if c["dir"] == "只看买单":
            m &= dr == 0
        elif c["dir"] == "只看卖单":
            m &= dr == 1
        cols.append(m)
    return sparse.csr_matrix(np.column_stack(cols).astype(np.float32))


def event_cells(ev: pd.DataFrame, turnover_yuan: pd.Series) -> np.ndarray:
    """事件 → 格编号。"""
    d = np.where(ev.direction.to_numpy() > 0, 0, 1)
    amt = ev.amount.to_numpy()
    rel = amt / turnover_yuan.reindex(ev.symbol.astype(str)).to_numpy()
    hi = np.nan_to_num(rel, nan=0.0) >= REL_TH
    size = np.where(amt < 5e6, 0, 2) + hi.astype(int)                                        # 金额左闭 (500 万整属 ≥500 万)
    s = ev.survival_ms.to_numpy()
    surv = np.where(s <= 1000, 0, np.where(s <= 10000, 1, 2))
    g = ev.gap.to_numpy()
    sgn = np.where(d == 0, 1.0, -1.0)
    ag = np.abs(g); aggr = sgn * g > 0
    place = np.select([~np.isfinite(g), ag <= 0.001, ag <= 0.002, (ag <= 0.005) & aggr, ag <= 0.005, aggr], [6, 0, 1, 2, 3, 4], default=5)
    code = np.zeros(len(ev), dtype=int)
    for w, (n, th) in enumerate(zip(MV_WIN, MV_TH)):
        x = ev[f"mv{n}"].to_numpy()
        c = np.where(x > th, 1, np.where(x < -th, 2, 0))
        code = code + c * (9, 3, 1)[w]
    code = np.where(np.isfinite(g), code, 27)
    return (((size * N_SURV + surv) * N_PLACE + place) * N_MOVE + code) * N_DIR + d


def counts(shard: str) -> None:
    from quant_core.data.matrix import MatrixAdapter
    i, n = map(int, shard.split("/"))
    PARTS.mkdir(parents=True, exist_ok=True)
    conds = conditions()
    MASK = cond_mask(conds)
    mem = PS.domain_members()
    mv = MatrixAdapter().load_panel("gild_cn_eq_stock_valuation_1d_negotiablemv", start="2021-07-01", end="2026-04-30")
    mv.index = pd.to_datetime(mv.index)
    mv.columns = [c.replace(".XSHE", ".SZ").replace(".XSHG", ".SH") for c in mv.columns]
    mv = mv.ffill(limit=5)
    files = sorted(PS.PARTS.glob("*.parquet"))[i::n]
    todo = [f for f in files if not (PARTS / f"{f.stem}.npz").exists()]
    print(f"[counts {shard}] {len(files)} 天, 待算 {len(todo)}, 条件 {len(conds)}", flush=True)
    t0 = time.time()
    for k, f in enumerate(todo, 1):
        ts = pd.Timestamp(f.stem)
        ev = pd.read_parquet(f)
        dp = pd.read_parquet(PS.DOMAIN_PARTS / f.name, columns=["den"])
        syms = sorted(set(mem["all"].columns[mem["all"].loc[ts].values]) | set(ev.symbol.astype(str)))
        pos = {c: j for j, c in enumerate(syms)}
        cell = event_cells(ev, dp.den * 1e8)
        sidx = np.fromiter((pos[c] for c in ev.symbol.astype(str)), dtype=np.int64, count=len(ev))
        S = sparse.coo_matrix((np.ones(len(ev), np.float32), (sidx, cell)), shape=(len(syms), NCELL)).tocsr()
        M = (S @ MASK).toarray()                                                            # 个股 × 条件
        P = (M > 0).astype(np.float32); L = np.log1p(M)
        w_all = mv.loc[ts].reindex(syms).to_numpy() if ts in mv.index else np.full(len(syms), np.nan)
        F = np.zeros((len(DOMS), len(FORMS), len(conds)), np.float32)
        tot = np.zeros(len(DOMS), np.float32); nm = np.zeros(len(DOMS), np.int32)
        ev_sym = ev.symbol.astype(str).to_numpy()
        for j, dom in enumerate(DOMS):
            m = mem[dom]
            if ts not in m.index:
                continue
            members = set(m.columns[m.loc[ts].values])
            md = np.array([c in members for c in syms], dtype=np.float32)
            w = np.where(md > 0, np.nan_to_num(w_all, nan=0.0), 0.0)
            w = w / w.sum() if w.sum() > 0 else w
            F[j, 0] = md @ M; F[j, 1] = md @ P; F[j, 2] = md @ L; F[j, 3] = w @ M; F[j, 4] = w @ P
            tot[j] = float(np.isin(ev_sym, list(members)).sum()); nm[j] = int(md.sum())
        tmp = PARTS / f"{f.stem}.tmp.npz"
        np.savez_compressed(tmp, F=F, tot=tot, nm=nm); os.replace(tmp, PARTS / f"{f.stem}.npz")
        if k % 100 == 0 or k == len(todo):
            print(f"[counts {shard}] {k}/{len(todo)} {f.stem} 用时 {time.time() - t0:.0f}s ({(time.time() - t0) / k:.2f}s/天)", flush=True)


# ───────────────────────── 评价 ─────────────────────────
def load_parts():
    files = sorted(PARTS.glob("*.npz"))
    dates = pd.to_datetime([f.stem for f in files])
    F = np.stack([np.load(f)["F"] for f in files]); tot = np.stack([np.load(f)["tot"] for f in files]); nm = np.stack([np.load(f)["nm"] for f in files])
    return dates, F, tot, nm


def _rho(m: pd.Series) -> float:
    return float(pd.Series(m.index, dtype=float).corr(pd.Series(m.values), method="spearman"))


def _slope_t(x, y) -> float:
    if len(x) < 3 or np.unique(x).size < 2:
        return np.nan
    c = np.polyfit(x, y, 1); res = y - np.polyval(c, x)
    return float(c[0] / np.sqrt(res.var(ddof=2) / ((x - x.mean()) ** 2).sum()))


def _metrics(held, r, dates, sub, k) -> dict:
    """子区间 sub (bool, 按日) 上的各档统计 (同 timing._run_refresh 口径)。"""
    xs, ys, means, ns = [], [], [], []
    for j in range(k):
        h = held[j] & sub
        rr = r[h]; xs.append(np.full(len(rr), j, float)); ys.append(rr); means.append(rr.mean() if len(rr) else np.nan); ns.append(int(h.sum()))
    out = dict(mean_bp=[None if not np.isfinite(v) else round(float(v) * 1e4, 2) for v in means], n=ns,
               slope_t=_slope_t(np.concatenate(xs), np.concatenate(ys)))
    D = pd.DataFrame({"r": np.concatenate(ys), "bin": np.concatenate(xs).astype(int),
                      "date": np.concatenate([dates[held[j] & sub] for j in range(k)])})
    yrs = {}
    for y, g in D.groupby(D.date.dt.year):
        m, c = g.groupby("bin").r.mean(), g.groupby("bin").size()
        yrs[str(y)] = round(_rho(m), 2) if len(m) == k and (c >= T.MIN_DAYS_YEAR).all() else None
    halves = []
    for _, g in D.groupby(D.date.dt.year.astype(str) + np.where(D.date.dt.month <= 6, "H1", "H2")):
        m, c = g.groupby("bin").r.mean(), g.groupby("bin").size()
        if len(m) == k and (c >= T.MIN_DAYS_HALF).all():
            halves.append(_rho(m))
    out["years"] = yrs; out["half"] = round(float(np.mean(halves)), 3) if halves else None; out["half_pos"] = f"{sum(v > 0 for v in halves)}/{len(halves)}"
    ht = held[k - 1] & sub
    rt = np.where(ht, np.nan_to_num(r), 0.0)
    prev = np.concatenate([[False], ht[:-1]])
    cost = ((ht & ~prev) | (~ht & prev & sub)).astype(float) * 0.0015
    nd = int(sub.sum())
    nav = np.prod(((1 + rt) * (1 - cost))[sub]) if nd else np.nan
    bench = np.prod((1 + np.nan_to_num(r))[sub]) if nd else np.nan
    out["top_net"] = round(float(nav ** (244 / nd) - 1) * 100, 2) if nd else None
    out["bench"] = round(float(bench ** (244 / nd) - 1) * 100, 2) if nd else None
    out["expo"] = round(float(ht.sum() / max(nd, 1)), 3)
    return out


def eval_one(num: pd.Series, den, close: pd.Series, k: int = T.K, win: int = T.WIN) -> dict:
    inp = pd.DataFrame({"num": num, "den": den})
    idx, sig, q, b = T.signal_bins(inp, k, win)
    px = close.reindex(close.index.union(idx)).ffill()
    pos0 = {d: i for i, d in enumerate(px.index)}
    px = px.iloc[: min(len(px), pos0[idx[-1]] + 2 + T.N_HOLD)]
    pos = {d: i for i, d in enumerate(px.index)}
    r = px.pct_change().to_numpy(); dates = px.index
    held = np.zeros((k, len(px)), bool)
    for d, v in b.dropna().items():
        i = pos[d]; held[int(v), i + 2: i + 2 + T.N_HOLD] = True
    fv = q.first_valid_index()
    if fv is None:
        return {}
    ok = np.arange(len(px)) > pos[fv]
    res = {}
    for name, sub in (("is", ok & (dates <= IS_END)), ("oos", ok & (dates >= OOS_START)), ("full", ok)):
        res[name] = _metrics(held, r, dates, sub, k)
    yi = [v for y, v in res["is"]["years"].items() if y in ("2022", "2023", "2024") and v is not None]
    res["is"]["rho"] = round(float(np.mean(yi)), 3) if yi else None
    yf = [v for y, v in res["full"]["years"].items() if y in ("2022", "2023", "2024", "2025") and v is not None]
    res["full"]["rho"] = round(float(np.mean(yf)), 3) if yf else None
    res["oos"]["rho"] = res["oos"]["years"].get("2025")
    return res


def _job(args):
    key, num, den, close = args[:4]
    kw = args[4] if len(args) > 4 else {}
    try:
        return key, eval_one(num, den, close, **kw)
    except Exception as e:                                                                  # noqa: BLE001
        return key, {"error": str(e)}


def candidates(dates, F, tot, d: int, conds: list[dict]):
    """(key, 维度元组, num, den, 有效性)。维度 = (聚合, 金额, 存活, 位置, 异动, 方向)。"""
    S = slice(int(np.searchsorted(dates, pd.Timestamp(T.START))), None)
    def valid(cnt, per_day=3.0):
        c = cnt[S]
        return bool(c.mean() >= per_day and (c == 0).mean() <= 0.2)
    ix = {(c["size"], c["surv"], c["place"], c["move"], c["dir"]): i for i, c in enumerate(conds)}
    out = []
    for ci, c in enumerate(conds):
        cnt = F[:, d, 0, ci]; v = valid(cnt)
        dims = (c["size"], c["surv"], c["place"], c["move"], c["dir"])
        for fi, fn in enumerate(FORMS):
            out.append((f"f|{fi}|{ci}", (fn,) + dims, pd.Series(F[:, d, fi, ci], index=dates, dtype=float), 1.0, v))
        out.append((f"share|{ci}", ("占比",) + dims, pd.Series(cnt, index=dates, dtype=float), pd.Series(tot[:, d], index=dates, dtype=float), v))
    for (sz, sv, pl, mv) in product(SIZES, SURVS, PLACES, MOVES):
        b_, s_ = F[:, d, 0, ix[(sz, sv, pl, mv, "只看买单")]], F[:, d, 0, ix[(sz, sv, pl, mv, "只看卖单")]]
        out.append((f"imb_bs|{sz}|{sv}|{pl}|{mv}", ("买卖失衡", sz, sv, pl, mv, "—"), pd.Series(b_ - s_, index=dates, dtype=float),
                    pd.Series(b_ + s_, index=dates, dtype=float), valid(b_ + s_, 6.0)))
        if MOVES[mv] is not None:
            u_, c_ = F[:, d, 0, ix[(sz, sv, pl, mv, "追涨")]], F[:, d, 0, ix[(sz, sv, pl, mv, "逆向")]]
            out.append((f"imb_cc|{sz}|{sv}|{pl}|{mv}", ("追涨失衡", sz, sv, pl, mv, "—"), pd.Series(u_ - c_, index=dates, dtype=float),
                        pd.Series(u_ + c_, index=dates, dtype=float), valid(u_ + c_, 6.0)))
    return out


def _smooth_select(rows: list[dict]) -> list[dict]:
    """平台: 样本内斜率 t 与只改一个维度的有效相邻候选取平均 (相邻 ≥3 个); 资格 = 样本内逐年 ≥0.5 且斜率 t ≥2。"""
    by_dims = {r["dims"]: r for r in rows}
    for r in rows:
        nb = []
        for k in range(6):
            for o in rows_by_axis.get((k, r["dims"][:k] + r["dims"][k + 1:]), []):
                if o is not r:
                    nb.append(o["is"]["slope_t"])
        nb = [x for x in nb if x is not None and np.isfinite(x)]
        r["nb_n"] = len(nb)
        r["smooth"] = float(np.mean([r["is"]["slope_t"]] + nb)) if len(nb) >= 3 else None
    return rows


rows_by_axis: dict = {}


def evaluate(workers: int) -> None:
    from concurrent.futures import ProcessPoolExecutor
    global rows_by_axis
    dates, F, tot, nm = load_parts()
    closes = PS.load_closes()
    conds = conditions()
    out = {"forms": list(FORMS), "is_end": str(IS_END.date()), "oos_start": str(OOS_START.date()), "domains": {d: PS.DOMAINS[d][0] for d in DOMS}, "res": {}}
    t0 = time.time()
    all_rows = []                                                                           # 全部有效候选的样本内 / 外 / 全期指标 (参数剖面用)
    for d, dom in enumerate(DOMS):
        cands = candidates(dates, F, tot, d, conds)
        jobs = [(key, num, den, closes[dom]) for key, dims, num, den, v in cands if v]
        meta = {key: (dims, v) for key, dims, num, den, v in cands}
        res = {}
        with ProcessPoolExecutor(max_workers=workers) as ex:
            for key, r in ex.map(_job, jobs, chunksize=32):
                res[key] = r
        rows = [dict(key=k, dims=meta[k][0], **v) for k, v in res.items() if v and "error" not in v and v["is"]["slope_t"] is not None]
        rows_by_axis = {}
        for r in rows:
            for k in range(6):
                rows_by_axis.setdefault((k, r["dims"][:k] + r["dims"][k + 1:]), []).append(r)
        _smooth_select(rows)
        all_rows += [dict(dom=dom, key=r["key"], **dict(zip(("聚合", "金额", "存活", "位置", "异动", "方向"), r["dims"])), smooth=r["smooth"], nb_n=r["nb_n"],
                          **{f"{p}_{m}": r[p][m] for p in ("is", "oos", "full") for m in ("rho", "slope_t", "half", "top_net")}) for r in rows]
        ist = np.array([r["is"]["slope_t"] for r in rows]); oot = np.array([r["oos"]["slope_t"] if r["oos"]["slope_t"] is not None else np.nan for r in rows])
        okm = np.isfinite(ist) & np.isfinite(oot)
        top = ist >= np.nanpercentile(ist, 95)
        diag = dict(n_valid=len(rows), n_cand=len(cands), is_oos_rho=round(float(spearmanr(ist[okm], oot[okm]).correlation), 3),
                    oos_t_all=round(float(np.nanmean(oot)), 3), oos_t_top5=round(float(np.nanmean(oot[top])), 3),
                    oos_pos_top5=round(float(np.nanmean(oot[top] > 0)), 3), share_is_t2=round(float(np.mean(ist >= 2)), 3))
        qual = [r for r in rows if r["smooth"] is not None and (r["is"]["rho"] or -9) >= 0.5 and r["is"]["slope_t"] >= 2]
        qual.sort(key=lambda r: -r["smooth"])
        chosen = qual[0] if qual else None
        # 各聚合方式 / 各维度取值: 样本内与样本外斜率 t 的中位数
        dim_names = ("聚合", "金额", "存活", "位置", "异动", "方向")
        dims_sum = {}
        for k, nmk in enumerate(dim_names):
            vals = {}
            for r in rows:
                vals.setdefault(r["dims"][k], []).append((r["is"]["slope_t"], r["oos"]["slope_t"] if r["oos"]["slope_t"] is not None else np.nan))
            dims_sum[nmk] = {v: dict(n=len(x), is_med=round(float(np.nanmedian([a for a, _ in x])), 2), oos_med=round(float(np.nanmedian([b for _, b in x])), 2),
                                     is_max=round(float(np.nanmax([a for a, _ in x])), 2)) for v, x in vals.items()}
        best_form = {}
        for r in qual:
            best_form.setdefault(r["dims"][0], r)
        pick = lambda r: dict(key=r["key"], dims=list(r["dims"]), smooth=round(r["smooth"], 2) if r["smooth"] is not None else None, nb_n=r["nb_n"],   # noqa: E731
                              is_=r["is"], oos=r["oos"], full=r["full"])
        rng = np.random.default_rng(0)
        samp = rng.choice(len(rows), size=min(2500, len(rows)), replace=False) if rows else []
        out["res"][dom] = dict(diag=diag, chosen=pick(chosen) if chosen else None, top=[pick(r) for r in qual[:15]],
                               best_form={k: pick(v) for k, v in best_form.items()}, dims=dims_sum,
                               scatter=[[round(float(rows[i]["is"]["slope_t"]), 2), None if not np.isfinite(oot[i]) else round(float(oot[i]), 2)] for i in samp])
        if chosen:                                                                          # 选定指标的全期净值 (时序图)
            num, den = next((n_, d_) for k_, _, n_, d_, _ in cands if k_ == chosen["key"])
            cl = closes[dom]
            rr = T.run(pd.DataFrame({"num": num, "den": den}), close=lambda idx, c=cl: c.reindex(c.index.union(idx)).ffill())
            dts = [x for x, _ in rr["nav"]["无条件持有"]]
            keep = sorted(set(range(0, len(dts), 5)) | {len(dts) - 1})
            out["res"][dom]["nav"] = dict(nd=[dts[i] for i in keep], nv={kk: [v[i][1] for i in keep] for kk, v in rr["nav"].items()} | {"top_net": [rr["top_net"][i][1] for i in keep]},
                                          bins=rr["bins"], years={y: v["mean_pct"] for y, v in rr["years"].items()})
        c = chosen
        print(f"{PS.DOMAINS[dom][0]}: 候选 {len(cands)} 有效 {len(rows)} · 样本内外秩相关 {diag['is_oos_rho']} · 样本外 t 全部 {diag['oos_t_all']} / 样本内前5% {diag['oos_t_top5']} ({diag['oos_pos_top5']} 为正)"
              + (f" · 选定 {' · '.join(c['dims'])} 样本内 {c['is']['rho']}/{round(c['is']['slope_t'], 2)} 样本外 {c['oos']['rho']}/{None if c['oos']['slope_t'] is None else round(c['oos']['slope_t'], 2)} 顶档 {c['oos']['top_net']}% (指数 {c['oos']['bench']}%)" if c else " · 无合格候选")
              + f" · {time.time() - t0:.0f}s", flush=True)
    clean = lambda o: ({k: clean(v) for k, v in o.items()} if isinstance(o, dict) else [clean(v) for v in o] if isinstance(o, (list, tuple))   # noqa: E731
                     else None if isinstance(o, float) and not np.isfinite(o) else o)
    (OUT / "timing_own.json").write_text(json.dumps(clean(out), ensure_ascii=False, separators=(",", ":"), default=float))
    pd.DataFrame(all_rows).to_parquet(OUT / "timing_own_rows.parquet", index=False)
    print(f"写出 {OUT / 'timing_own.json'} · {OUT / 'timing_own_rows.parquet'} ({len(all_rows)} 行)")


# 统一配方: 同一构造放到每个指数自己的成分股上 (键 = candidates() 的 key 规则)
RECIPES = {
    "R1 市值加权 · 卖单": ("f", "市值加权笔数", ("≥100 万", "≤10 秒", "贴市 ≤0.1%", "近 5 分钟 >1%", "只看卖单")),
    "R2 市值加权 · 正式条件": ("f", "市值加权笔数", ("100–500 万", "≤10 秒", "贴市 ≤0.1%", "近 5 分钟 >1%", "买卖合计")),
    "R3 市值加权 · 近 2 分钟逆向": ("f", "市值加权笔数", ("100–500 万", "≤10 秒", "位置不限", "近 2 分钟 >0.5%", "逆向")),
    "R0 等权笔数 · 正式条件 (基准)": ("f", "笔数", ("100–500 万", "≤10 秒", "贴市 ≤0.1%", "近 5 分钟 >1%", "买卖合计")),
}


def recipes(workers: int) -> None:
    """各指数: 选中指标 + 统一配方, 在 120 / 250 日 × 4 / 5 档下的样本内 / 样本外 / 全期指标, 并入 timing_own.json。"""
    from concurrent.futures import ProcessPoolExecutor
    dates, F, tot, nm = load_parts()
    closes = PS.load_closes()
    conds = conditions()
    ci = {(c["size"], c["surv"], c["place"], c["move"], c["dir"]): i for i, c in enumerate(conds)}
    js = json.loads((OUT / "timing_own.json").read_text())
    jobs = []
    for d, dom in enumerate(DOMS):
        cands = {k_: (n_, d_) for k_, _, n_, d_, _ in candidates(dates, F, tot, d, conds)}
        keys = {}
        ch = js["res"][dom].get("chosen")
        if ch:
            keys["选中的指标"] = ch["key"]
        for nm_, (kind, form, dims) in RECIPES.items():
            keys[nm_] = f"f|{FORMS.index(form)}|{ci[dims]}"
        for lab, key in keys.items():
            num, den = cands[key]
            for win, k in ((120, 4), (120, 5), (250, 4), (250, 5)):
                jobs.append((f"{dom}|{lab}|{win}|{k}", num, den, closes[dom], dict(k=k, win=win)))
    res = {}
    with ProcessPoolExecutor(max_workers=workers) as ex:
        for key, r in ex.map(_job, jobs, chunksize=4):
            res[key] = r
    out = {}
    for key, r in res.items():
        dom, lab, win, k = key.split("|")
        slim = {s: {x: r[s].get(x) for x in ("rho", "slope_t", "half", "half_pos", "top_net", "bench", "years")} for s in ("is", "oos", "full")} if r and "error" not in r else None
        out.setdefault(dom, {}).setdefault(lab, {})[f"{win}|{k}"] = slim
    clean = lambda o: ({k: clean(v) for k, v in o.items()} if isinstance(o, dict) else [clean(v) for v in o] if isinstance(o, (list, tuple))   # noqa: E731
                     else None if isinstance(o, float) and not np.isfinite(o) else o)
    js["recipes"] = clean(out); js["recipe_defs"] = {k: " · ".join((v[1],) + v[2]) for k, v in RECIPES.items()}
    (OUT / "timing_own.json").write_text(json.dumps(js, ensure_ascii=False, separators=(",", ":"), default=float))
    for dom in DOMS:
        for lab, v in out[dom].items():
            s = v["120|4"]
            print(f"{PS.DOMAINS[dom][0]:6s} {lab:22s} 样本内 {s['is']['rho']}/{_r(s['is']['slope_t'])} 样本外 {s['oos']['rho']}/{_r(s['oos']['slope_t'])} 全期 {s['full']['rho']}/{_r(s['full']['slope_t'])}"
                  + " · 稳健 全期 t " + "/".join(str(_r(v[x]['full']['slope_t'])) for x in ("120|5", "250|4", "250|5")), flush=True)


def _r(x):
    return None if x is None else round(x, 2)


def review() -> None:
    data = (OUT / "timing_own.json").read_text()
    tpl = (Path(__file__).parent / "timing_index_own.html").read_text()
    assert "</script>" not in data and "DATA_BLOB" in tpl
    (OUT / "timing_own.html").write_text(tpl.replace("DATA_BLOB", data))
    print(f"写出 {OUT / 'timing_own.html'}")


AXES = ("聚合", "金额", "存活", "位置", "异动", "方向")
OFFICIAL = ("笔数", "100–500 万", "≤10 秒", "贴市 ≤0.1%", "近 5 分钟 >1%", "买卖合计")              # §6.4 正式信号 (沪深300 自有)


def profile() -> None:
    """参数剖面: 选定指标 (沪深300 另加正式信号) 沿每个参数轴单独变动、其余维度不动的样本内 / 外斜率 t。
    另报正式信号在本次平滑选点里的名次, 以及选定点在有序轴 (存活 / 位置宽度 / 异动窗口) 上是否为孤立尖峰。"""
    rows = pd.read_parquet(OUT / "timing_own_rows.parquet")
    j = json.loads((OUT / "timing_own.json").read_text())
    for dom in DOMS:
        R = rows[rows.dom == dom].set_index(list(AXES))
        bases = [("选定", tuple(j["res"][dom]["chosen"]["dims"]))] if j["res"][dom]["chosen"] else []
        if dom == "hs300":
            bases.append(("正式信号", OFFICIAL))
        qual = R[(R.is_rho >= 0.5) & (R.is_slope_t >= 2) & R.smooth.notna()].sort_values("smooth", ascending=False)
        print(f"\n===== {PS.DOMAINS[dom][0]} (有效 {len(R)} · 合格 {len(qual)})")
        for nm, b in bases:
            if b not in R.index:
                print(f"  [{nm}] {' · '.join(b)} 不在有效候选中"); continue
            me = R.loc[b]
            rank = (list(qual.index).index(b) + 1) if b in qual.index else None
            print(f"  [{nm}] {' · '.join(b)}  样本内 {me.is_rho:.2f}/{me.is_slope_t:.2f}  样本外 {me.oos_rho}/{me.oos_slope_t:.2f}  "
                  f"相邻平均 {me.smooth:.2f} (相邻 {me.nb_n}) · 平滑名次 {rank}/{len(qual)}")
            for k, ax in enumerate(AXES):
                prof = []
                for lv in R.index.get_level_values(k).unique():
                    key = b[:k] + (lv,) + b[k + 1:]
                    if key in R.index:
                        o = R.loc[key]
                        prof.append(f"{'*' if lv == b[k] else ''}{lv} {o.is_slope_t:.2f}/{o.oos_slope_t:.2f}")
                print(f"     {ax}: " + " | ".join(prof))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["counts", "eval", "recipes", "review", "profile"])
    ap.add_argument("--shard", default="0/1")
    ap.add_argument("--workers", type=int, default=2)
    a = ap.parse_args()
    {"counts": lambda: counts(a.shard), "eval": lambda: evaluate(a.workers), "recipes": lambda: recipes(a.workers), "review": review, "profile": profile}[a.cmd]()
