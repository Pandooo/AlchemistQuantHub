"""各指数在「大单 + 开盘」固定条件下的参数空间 + 更长异动窗口 (SPEC E31)。

固定条件: 委托金额 100–500 万 (≥500 万另记作诊断) · 9:30–10:00 下单 · 剔除占位价; 规则同正式择时 (timing.py: 不除分母 · 5 日均 · 120 日分位 · 4 档 · 刷新持有 5 日)。
参数空间: 存活上限 × 离下单所在分钟均价的距离 (贴市 / 离市) × 涨跌窗口 (1–30 分钟) × 涨跌下限。

子命令 (项目根目录运行):
  events [--shard i/n]  逐日事件表: 全市场在市 A 股 · 9:30–10:00 下单 · 委托金额 ≥100 万 · 剔除占位价的全部撤单, 每笔一行
                        (方向 / 金额 / 下单时刻 / 存活毫秒 / 离下单所在分钟均价的带符号距离 / 各窗口带符号涨跌) → logs/runs/timing_events_parts/<日>.parquet (已有跳过)
  check                 事件表按正式口径计数, 与 E27 逐股日文件 (timing.raw_day_sym) 全市场逐股逐日比对
  hist                  事件表 → 各指数逐日计数格表 (金额档 2 × 存活档 7 × 距离档 9 × 涨跌窗口 8 × 涨跌档 9 = 9,072 格)
                        → logs/runs/timing_hist.npz; 同时记各指数逐日成交额 (亿元, 读 E27 逐股日文件) 与正式口径对账
  scan [--workers 2]    单维剖面 + 二维热图 (窗口 × 涨跌门槛 / 距离 × 涨跌门槛 / 存活 × 距离) + 头部集中度诊断 + 沪深300 信号择时各指数
                        → logs/runs/timing_param_space.json
  best [--workers 2]    各指数坐标轮换选参数 (窗口 × 涨跌门槛 → 距离 → 存活, 每步取邻域平均斜率 t 最高的平台, 至多 3 轮)
                        → 选定配置的稳健性 (120 / 250 日 × 4 / 5 档) 与净值, 并入 timing_param_space.json 的 best
  review                结果页 (模板 timing_param_space.html) → logs/runs/timing_param_space.html
"""
from __future__ import annotations

import argparse
import os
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

PARTS = ROOT / "logs/runs/timing_events_parts"
DOMAIN_PARTS = ROOT / "logs/runs/timing_domains_parts"                                     # E27–E29 逐股日文件 (对账用)
BUILD_FROM = "20210801"
AMT_MIN = 1e6                                                                              # 事件表下限 (含超大单, 分档在汇总时做)
WINDOWS = (1, 2, 3, 5, 10, 15, 20, 30)                                                     # 涨跌窗口 (分钟)
# 指数: 名称 · 交易标的 (收盘价 matrix, 列) · 成分 matrix (用户 2026-10-15 定: 聚源; 全 A 用米筐全市场在市表; hs300_rq = 米筐成分对照)
DOMAINS = {
    "all": ("全 A", ("wind_cn_eq_index_1d_s_dq_close", "881001.WI"), "ricequant_cn_eq_stock_universe_1d_all_market_member"),
    "hs300": ("沪深300", ("ricequant_cn_eq_index_quote_1d_close", "000300.XSHG"), "gild_cn_eq_stock_universe_1d_hs300_member"),
    "sse50": ("上证50", ("ricequant_cn_eq_index_quote_1d_close", "000016.XSHG"), "gild_cn_eq_stock_universe_1d_sse50_member"),
    "csi500": ("中证500", ("ricequant_cn_eq_index_quote_1d_close", "000905.XSHG"), "gild_cn_eq_stock_universe_1d_csi500_member"),
    "chinext": ("创业板指", ("ricequant_cn_eq_index_quote_1d_close", "399006.XSHE"), "gild_cn_eq_stock_universe_1d_index_399006_member"),
    "star50": ("科创50", ("ricequant_cn_eq_index_quote_1d_close", "000688.XSHG"), "gild_cn_eq_stock_universe_1d_index_000688_member"),
    "hs300_rq": ("沪深300 (米筐成分)", ("ricequant_cn_eq_index_quote_1d_close", "000300.XSHG"), "ricequant_cn_eq_stock_universe_1d_index_000300_xshg_member"),
}
# 分档 (右闭: x <= e[0] → 0, …, > e[-1] → len(e); 与正式口径的「≤ 存活 / ≤ 距离 / > 涨跌」比较完全一致)
AMT_E = (5e6,)                                                                             # 0 = 100–500 万 (大单, 不含 500 万整), 1 = ≥500 万 (超大单); 金额左闭, 同正式口径 amt < 500 万
SURV_E = (100, 1000, 3000, 10000, 30000, 300000)                                           # 7 档 (毫秒)
GAP_E = (0.0005, 0.001, 0.0015, 0.002, 0.003, 0.005, 0.01)                                 # 8 档 + 第 9 档 = 无参照 (9:31 前下单)
MV_E = (0.002, 0.005, 0.0075, 0.01, 0.015, 0.02, 0.03)                                     # 8 档 + 第 9 档 = 无参照
SHAPE = (len(AMT_E) + 1, len(SURV_E) + 1, len(GAP_E) + 2, len(WINDOWS), len(MV_E) + 2)
HIST = ROOT / "logs/runs/timing_hist.npz"


def events_day(d: str, members: list[str]) -> pd.DataFrame:
    """一天的事件表。距离 / 涨跌只用已收盘分钟线 (同 timing.raw_day_sym): 9:31 之前下的单没有参照, 记 NaN。"""
    lo, hi = min(w[0] for w in T.OPEN_WINDOWS), max(w[1] for w in T.OPEN_WINDOWS)
    t = pq.read_table(T.PAIR / f"{d}.parquet", filters=[("symbol", "in", members), ("order_time_ms", ">=", lo), ("order_time_ms", "<", hi)],
                      columns=["symbol", "order_type", "exchange", "direction", "order_time_ms", "cancel_time_ms", "order_price", "order_quantity"])
    ot = t.column("order_time_ms").to_numpy().astype("int64")
    ct = t.column("cancel_time_ms").to_numpy().astype("int64")
    px = t.column("order_price").to_numpy().astype("float64") / 1e4
    amt = px * t.column("order_quantity").to_numpy().astype("float64")
    dirn = t.column("direction").to_numpy().astype("int64")
    placeholder = (pc.equal(t.column("exchange"), "SZ").to_numpy(zero_copy_only=False)
                   & pc.is_in(t.column("order_type"), value_set=pa.array(["1", "U"])).to_numpy(zero_copy_only=False))
    in_open = np.zeros(len(ot), bool)
    for w_lo, w_hi in T.OPEN_WINDOWS:
        in_open |= (ot >= w_lo) & (ot < w_hi)
    sel = np.flatnonzero((ct >= ot) & (np.abs(dirn) == 1) & (px > 0) & ~placeholder & (amt >= AMT_MIN) & in_open)
    syms = t.column("symbol").take(pa.array(sel)).to_pylist()
    uniq = sorted(set(syms))
    pos = {c: i for i, c in enumerate(uniq)}
    inv = np.fromiter((pos[c] for c in syms), dtype="int64", count=len(syms))
    ot, ct, px, amt, dirn = ot[sel], ct[sel], px[sel], amt[sel], dirn[sel]
    out = {"symbol": pd.Categorical(syms), "direction": dirn.astype("int8"), "amount": amt, "order_time_ms": ot.astype("int32"),
           "survival_ms": (ct - ot).astype("int64")}
    if len(uniq):
        vt = pq.read_table(T.VWAP_1M / f"{d}.parquet", columns=["symbol", "end_ms", "amt_cum", "vol_cum"], filters=[("symbol", "in", uniq)])
        grid, pmin = T._minute_prices(uniq, vt)
        bb = np.searchsorted(grid, ot, side="right") - 1
        ok = bb >= 0
        bbc = np.clip(bb, 0, None)
        with np.errstate(invalid="ignore", divide="ignore"):
            p_cur = pmin[inv, np.minimum(bbc + 1, pmin.shape[1] - 1)]
            out["gap"] = np.where(ok, (px - p_cur) / p_cur, np.nan)
            for n in WINDOWS:
                out[f"mv{n}"] = np.where(ok, pmin[inv, bbc] / pmin[inv, np.maximum(bbc - n, 0)] - 1, np.nan)
    else:
        out["gap"] = np.zeros(0)
        for n in WINDOWS:
            out[f"mv{n}"] = np.zeros(0)
    return pd.DataFrame(out)


def events(shard: str) -> None:
    i, n = map(int, shard.split("/"))
    PARTS.mkdir(parents=True, exist_ok=True)
    mem = T.index_members("all")
    days = sorted(p.stem for p in T.PAIR.glob("*.parquet") if (T.VWAP_1M / p.name).exists() and p.stem >= BUILD_FROM)[i::n]
    todo = [d for d in days if not (PARTS / f"{d}.parquet").exists()]
    print(f"[events {shard}] {len(days)} 天, 待算 {len(todo)}", flush=True)
    t0 = time.time()
    for k, d in enumerate(todo, 1):
        ts = pd.Timestamp(d)
        if ts not in mem.index:
            continue
        ev = events_day(d, list(mem.columns[mem.loc[ts].values]))
        tmp = PARTS / f"{d}.tmp"
        ev.to_parquet(tmp, compression="zstd"); os.replace(tmp, PARTS / f"{d}.parquet")
        if k % 50 == 0 or k == len(todo):
            print(f"[events {shard}] {k}/{len(todo)} {d} 事件 {len(ev)} 用时 {time.time() - t0:.0f}s ({(time.time() - t0) / k:.2f}s/天)", flush=True)


def domain_members() -> dict[str, pd.DataFrame]:
    """各指数当日成分 (bool, 列 = 撤单对写法 .SH / .SZ; 北交所不在事件表里, 去掉)。"""
    from quant_core.data.matrix import MatrixAdapter
    A, out = MatrixAdapter(), {}
    for k, (_, _, mname) in DOMAINS.items():
        m = A.get_matrix(mname, warn_stale=False)
        if m.index.nlevels > 1:
            m = m.groupby(level=-1).last()
        m = m.fillna(0) > 0
        m.index = pd.to_datetime(m.index)
        m.columns = [c.replace(".XSHE", ".SZ").replace(".XSHG", ".SH") for c in m.columns]
        out[k] = m.loc[:, [c for c in m.columns if c.endswith((".SH", ".SZ"))]]
    return out


def _bins(x: np.ndarray, edges, nan_bin: int | None = None) -> np.ndarray:
    b = np.digitize(x, edges, right=True)
    if nan_bin is not None:
        b = np.where(np.isfinite(x), b, nan_bin)
    return b


def hist() -> None:
    files = sorted(PARTS.glob("*.parquet"))
    mem = domain_members()
    keys = list(DOMAINS)
    H = np.zeros((len(files), len(keys), int(np.prod(SHAPE))), dtype=np.int32)
    TO = np.full((len(files), len(keys)), np.nan)
    NM = np.zeros((len(files), len(keys)), dtype=np.int32)
    OFF = np.zeros((len(files), len(keys), 2), dtype=np.int64)                              # 正式口径两个分子 (对账)
    t0 = time.time()
    for i, f in enumerate(files):
        ts = pd.Timestamp(f.stem)
        ev = pd.read_parquet(f)
        dp = pd.read_parquet(DOMAIN_PARTS / f.name, columns=["den"]) if (DOMAIN_PARTS / f.name).exists() else None
        a = np.digitize(ev.amount.to_numpy(), AMT_E, right=False)                       # 金额左闭: 恰好 500 万整属于超大单 (正式口径 amt < VOL_HI)
        s = _bins(ev.survival_ms.to_numpy(), SURV_E)
        g = _bins(np.abs(ev.gap.to_numpy()), GAP_E, nan_bin=len(GAP_E) + 1)
        base = ((a * SHAPE[1] + s) * SHAPE[2] + g) * SHAPE[3]
        mvb = [_bins(np.abs(ev[f"mv{n}"].to_numpy()), MV_E, nan_bin=len(MV_E) + 1) for n in WINDOWS]
        sym = ev.symbol.astype(str).to_numpy()
        offc = official_counts(ev)
        for j, k in enumerate(keys):
            m = mem[k]
            if ts not in m.index:
                continue
            members = set(m.columns[m.loc[ts].values])
            NM[i, j] = len(members)
            sel = np.fromiter((x in members for x in sym), dtype=bool, count=len(sym))
            idx = np.concatenate([(base[sel] + w) * SHAPE[4] + mvb[w][sel] for w in range(len(WINDOWS))])
            H[i, j] = np.bincount(idx, minlength=H.shape[2])
            OFF[i, j] = offc.reindex([x for x in members if x in offc.index]).sum().to_numpy() if len(offc) else 0
            if dp is not None:
                TO[i, j] = dp.den.reindex(list(members)).sum(min_count=1)
        if (i + 1) % 200 == 0:
            print(f"[hist] {i + 1}/{len(files)} {time.time() - t0:.0f}s", flush=True)
    np.savez_compressed(HIST, H=H, turnover=TO, n_members=NM, official=OFF, dates=np.array([f.stem for f in files]), domains=np.array(keys),
                        shape=np.array(SHAPE))
    print(f"写出 {HIST}: {H.shape} · {time.time() - t0:.0f}s")


# ───────────────────────── 信号定义与扫描 ─────────────────────────
SURV_LAB = ["≤100 毫秒", "≤1 秒", "≤3 秒", "≤10 秒", "≤30 秒", "≤5 分钟", "不限"]
GAP_OPTS = [("near", k) for k in range(len(GAP_E))] + [("far", k) for k in (1, 3, 5, 6)] + [("any", None)]
MV_OPTS = [None] + list(range(len(MV_E)))
BASE = dict(amt=(0,), surv=3, gap=("near", 1), win=WINDOWS.index(5), mv=3)                 # 沪深300 正式值: 100–500 万 · ≤10 秒 · 贴市 ≤0.1% · 近 5 分钟 · >1%


def gap_lab(g) -> str:
    kind, k = g
    return "不限距离" if kind == "any" else (f"贴市 ≤{GAP_E[k] * 100:g}%" if kind == "near" else f"离市 >{GAP_E[k] * 100:g}%")


def mv_lab(m) -> str:
    return "不限涨跌" if m is None else f"涨跌 >{MV_E[m] * 100:g}%"


def spec_lab(s: dict) -> str:
    amt = {(0,): "100–500 万", (1,): "≥500 万", (0, 1): "≥100 万"}[tuple(s["amt"])]
    return f"{amt} · {SURV_LAB[s['surv']]} · {gap_lab(s['gap'])} · 近 {WINDOWS[s['win']]} 分钟{mv_lab(s['mv'])}"


def cell_mask(s: dict) -> np.ndarray:
    """信号对应的格子 (始终剔除无参照档: 9:31 前下的单没有已收盘分钟线)。"""
    m = np.zeros(SHAPE, bool)
    gk, gi = s["gap"]
    g = list(range(gi + 1)) if gk == "near" else list(range(gi + 1, len(GAP_E) + 1)) if gk == "far" else list(range(len(GAP_E) + 1))
    v = list(range(len(MV_E) + 1)) if s["mv"] is None else list(range(s["mv"] + 1, len(MV_E) + 1))
    m[np.ix_(list(s["amt"]), list(range(s["surv"] + 1)), g, [s["win"]], v)] = True
    return m.ravel()


def load_hist():
    z = np.load(HIST, allow_pickle=False)
    return z["H"], pd.to_datetime(list(z["dates"])), list(z["domains"]), z["turnover"], z["n_members"], z["official"]


def load_closes() -> dict[str, pd.Series]:
    from quant_core.data.matrix import MatrixAdapter
    A, out = MatrixAdapter(), {}
    for k, (_, (mname, col), _) in DOMAINS.items():
        px = A.get_matrix(mname, columns=[col], warn_stale=False)
        if px.index.nlevels > 1:
            px = px.groupby(level=-1).last()
        s = px[col].astype(float); s.index = pd.to_datetime(s.index)
        out[k] = s.dropna()
    return out


def _summ(r: dict, num: pd.Series) -> dict:
    s = r["summary"]
    S = num.loc[T.START:]
    return dict(years={y: r["years"].get(y, {}).get("rho") for y in ("2022", "2023", "2024", "2025")}, rho=s["yearly_rho_mean_2022_2025"], pos=s["yearly_pos"],
                slope_t=s["slope_t"], half=s["half_rho_mean"], half_pos=s["half_pos"], spread_t=s["spread_t"], top_net=s["top_ann_net"], top_mdd=s["top_mdd_net"],
                expo=s["top_exposure"], bench_ann=s["bench_ann"], bench_mdd=s["bench_mdd"], per_day=round(float(S.mean()), 1), zero_share=round(float((S == 0).mean()), 3))


def _eval_job(job):
    """子进程: 一组 (信号 × 指数) 评价。"""
    key, dom, target, num, close, keep_nav, k, win = job
    inp = pd.DataFrame({"num": num, "den": 1.0})
    c = close
    r = T.run(inp, k=k, win=win, close=lambda idx: c.reindex(c.index.union(idx)).ffill())
    out = _summ(r, num)
    if keep_nav:
        dates = [d for d, _ in r["nav"]["无条件持有"]]
        keep = sorted(set(range(0, len(dates), 5)) | {len(dates) - 1})
        out["nd"] = [dates[i] for i in keep]
        out["nv"] = {kk: [v[i][1] for i in keep] for kk, v in r["nav"].items()} | {"top_net": [r["top_net"][i][1] for i in keep]}
        out["bins"] = r["bins"]
        out["yr_bins"] = {y: v["mean_pct"] for y, v in r["years"].items()}
    return key, out


def scan(workers: int) -> None:
    import json
    from concurrent.futures import ProcessPoolExecutor
    H, dates, keys, TO, NM, OFF = load_hist()
    closes = load_closes()
    J = {k: i for i, k in enumerate(keys)}
    numof = lambda dom, s: pd.Series(H[:, J[dom], :] @ cell_mask(s).astype(np.int64), index=dates, dtype=float)   # noqa: E731
    # 对账: 格表还原的正式口径 = 事件表逐股计数 (沪深300 米筐成分) = E27 cache
    chk = {}
    for w, n in ((WINDOWS.index(5), 0), (WINDOWS.index(3), 1)):
        s = dict(BASE, win=w)
        for dom in keys:
            chk[f"{dom}|mv{WINDOWS[w]}"] = bool((numof(dom, s).to_numpy() == OFF[:, J[dom], n]).all())
    P = pd.read_parquet(ROOT / ".data/cache/panyue_timing_index_domains_daily/panel.parquet"); P.index = pd.to_datetime(P.index)
    for w, col in ((WINDOWS.index(5), "near01_mv5"), (WINDOWS.index(3), "near01_mv3")):
        a = numof("hs300_rq", dict(BASE, win=w)); b = P[f"hs300_{col}"].reindex(a.index)
        chk[f"hs300_rq vs E27 cache {col}"] = bool(np.allclose(a, b))
        a = numof("all", dict(BASE, win=w)); b = P[f"all_{col}"].reindex(a.index)
        chk[f"all vs E29 cache {col}"] = bool(np.allclose(a, b))
    print("对账:", chk, flush=True)
    # 任务
    specs = {}
    for dom in keys:
        prof = []
        for k in range(len(SURV_LAB)):
            prof.append(("surv", SURV_LAB[k], dict(BASE, surv=k)))
        for g in GAP_OPTS:
            prof.append(("gap", gap_lab(g), dict(BASE, gap=g)))
        for w in range(len(WINDOWS)):
            prof.append(("win", f"{WINDOWS[w]} 分钟", dict(BASE, win=w)))
        for m in MV_OPTS:
            prof.append(("mv", mv_lab(m), dict(BASE, mv=m)))
        for a, lab in (((0,), "100–500 万"), ((1,), "≥500 万"), ((0, 1), "≥100 万")):
            prof.append(("amt", lab, dict(BASE, amt=a)))
        for dim, lab, s in prof:
            specs[f"{dom}|prof|{dim}|{lab}"] = (dom, s)
        for w in range(len(WINDOWS)):
            for m in MV_OPTS:
                specs[f"{dom}|hm_wm|{w}|{m}"] = (dom, dict(BASE, win=w, mv=m))
        for gi, g in enumerate(GAP_OPTS):
            for m in MV_OPTS:
                specs[f"{dom}|hm_gm|{gi}|{m}"] = (dom, dict(BASE, gap=g, mv=m))
            for k in range(len(SURV_LAB)):
                specs[f"{dom}|hm_sg|{k}|{gi}"] = (dom, dict(BASE, surv=k, gap=g))
    jobs = [(key, dom, dom, numof(dom, s), closes[dom], key.endswith("|prof|win|5 分钟"), T.K, T.WIN) for key, (dom, s) in specs.items()]
    # 沪深300 正式信号 (两种成分) 去择时各指数
    for src in ("hs300", "hs300_rq"):
        for w in (WINDOWS.index(5), WINDOWS.index(3)):
            num = numof(src, dict(BASE, win=w))
            for tgt in keys:
                if tgt == "hs300_rq":
                    continue
                jobs.append((f"cross|{src}|{WINDOWS[w]}|{tgt}", src, tgt, num, closes[tgt], True, T.K, T.WIN))
    print(f"评价 {len(jobs)} 组, {workers} 进程", flush=True)
    t0, res = time.time(), {}
    with ProcessPoolExecutor(max_workers=workers) as ex:
        for i, (key, out) in enumerate(ex.map(_eval_job, jobs, chunksize=8), 1):
            res[key] = out
            if i % 300 == 0:
                print(f"  {i}/{len(jobs)} {time.time() - t0:.0f}s", flush=True)
    # 头部集中度: 各指数事件占全 A 的比例 vs 成交额占比; 每只成分、每亿成交
    S = slice(int(np.searchsorted(dates, pd.Timestamp(T.START))), None)
    conc = {}
    w0 = 0
    for tier, lab in ((0, "100–500 万"), (1, "≥500 万")):
        allm = np.zeros(SHAPE, bool); allm[tier, :, :, w0, :] = True                       # 全部事件 (不加条件, 含无参照)
        sig = cell_mask(dict(BASE, amt=(tier,)))
        for dom in keys:
            e_all = H[S, J[dom], :] @ allm.ravel().astype(np.int64)
            e_sig = H[S, J[dom], :] @ sig.astype(np.int64)
            a_all = H[S, J["all"], :] @ allm.ravel().astype(np.int64)
            a_sig = H[S, J["all"], :] @ sig.astype(np.int64)
            conc[f"{dom}|{tier}"] = dict(tier=lab, events=round(float(e_all.mean()), 1), sig=round(float(e_sig.mean()), 1),
                                         share_events=round(float(e_all.sum() / a_all.sum()), 4), share_sig=round(float(e_sig.sum() / max(a_sig.sum(), 1)), 4),
                                         share_turnover=round(float(np.nansum(TO[S, J[dom]]) / np.nansum(TO[S, J["all"]])), 4),
                                         per_member=round(float((e_all / NM[S, J[dom]]).mean()), 3), per_yi=round(float((e_all / TO[S, J[dom]]).mean()), 4),
                                         sig_per_member=round(float((e_sig / NM[S, J[dom]]).mean()), 4))
    ev = {"domains": {k: [v[0], v[1][1]] for k, v in DOMAINS.items()}, "windows": list(WINDOWS), "surv": SURV_LAB,
          "gap": [gap_lab(g) for g in GAP_OPTS], "mv": [mv_lab(m) for m in MV_OPTS], "base": spec_lab(BASE), "check": chk, "conc": conc, "res": res}
    clean = lambda o: ({k: clean(v) for k, v in o.items()} if isinstance(o, dict) else [clean(v) for v in o] if isinstance(o, (list, tuple))   # noqa: E731
                     else None if isinstance(o, float) and not np.isfinite(o) else o)
    (ROOT / "logs/runs/timing_param_space.json").write_text(json.dumps(clean(ev), ensure_ascii=False, separators=(",", ":"), default=float))
    print(f"写出 logs/runs/timing_param_space.json · {len(res)} 组 · {time.time() - t0:.0f}s")


MIN_PER_DAY, MAX_ZERO = 3.0, 0.2                                                           # 选参数时的样本门槛: 日均 ≥3 笔, 无事件日 ≤20%
NEAR_ORDER = [i for i, g in enumerate(GAP_OPTS) if g[0] == "near"] + [GAP_OPTS.index(("any", None))]
FAR_ORDER = [i for i, g in enumerate(GAP_OPTS) if g[0] == "far"]


def _valid(o: dict) -> bool:
    return o["per_day"] >= MIN_PER_DAY and o["zero_share"] <= MAX_ZERO and o["slope_t"] is not None and o["rho"] is not None


def _smooth(grid: np.ndarray, valid: np.ndarray, two_d: bool) -> np.ndarray:
    """邻域平均 (只用有效格): 二维 3×3, 一维左右各 1; 有效邻居 (含自身) 不足 4 / 2 个记 NaN。"""
    out = np.full(grid.shape, np.nan)
    it = np.ndindex(grid.shape)
    for ix in it:
        if not valid[ix]:
            continue
        sl = tuple(slice(max(i - 1, 0), i + 2) for i in ix)
        v = grid[sl][valid[sl]]
        if len(v) >= (4 if two_d else 2):
            out[ix] = float(np.mean(v))
    return out


def best(workers: int) -> None:
    import json
    from concurrent.futures import ProcessPoolExecutor
    H, dates, keys, TO, NM, OFF = load_hist()
    closes = load_closes()
    J = {k: i for i, k in enumerate(keys)}
    numof = lambda dom, s: pd.Series(H[:, J[dom], :] @ cell_mask(s).astype(np.int64), index=dates, dtype=float)   # noqa: E731
    cache: dict[str, dict] = {}

    def ev(items, keep_nav=False, k=T.K, win=T.WIN):
        todo = [(f"{dom}|{json.dumps(s, sort_keys=True, default=list)}|{k}|{win}", dom, s) for dom, s in items]
        jobs = [(key, dom, dom, numof(dom, s), closes[dom], keep_nav, k, win) for key, dom, s in todo if keep_nav or key not in cache]
        with ProcessPoolExecutor(max_workers=workers) as ex:
            for key, out in ex.map(_eval_job, jobs, chunksize=8):
                cache[key] = out
        return [cache[key] for key, _, _ in todo]

    cur = {dom: dict(BASE) for dom in keys}
    trace = {dom: [] for dom in keys}
    for rnd in range(3):
        changed = False
        # ① 窗口 × 涨跌门槛
        items = [(dom, dict(cur[dom], win=w, mv=m)) for dom in keys for w in range(len(WINDOWS)) for m in MV_OPTS]
        outs = ev(items)
        for di, dom in enumerate(keys):
            o = outs[di * len(WINDOWS) * len(MV_OPTS):(di + 1) * len(WINDOWS) * len(MV_OPTS)]
            g = np.array([x["slope_t"] if _valid(x) else np.nan for x in o], float).reshape(len(WINDOWS), len(MV_OPTS))
            ok = np.array([_valid(x) and x["rho"] >= 0.5 and x["slope_t"] >= 1.5 for x in o]).reshape(g.shape)
            sm = _smooth(g, ~np.isnan(g), True)
            sm[~ok] = np.nan
            if np.isfinite(sm).any():
                w, mi = np.unravel_index(np.nanargmax(sm), sm.shape)
                new = dict(cur[dom], win=int(w), mv=MV_OPTS[mi])
                changed |= new != cur[dom]; cur[dom] = new
            trace[dom].append(("窗口 × 涨跌", spec_lab(cur[dom])))
        # ② 距离 (贴市一族 + 离市一族)
        items = [(dom, dict(cur[dom], gap=g)) for dom in keys for g in GAP_OPTS]
        outs = ev(items)
        for di, dom in enumerate(keys):
            o = outs[di * len(GAP_OPTS):(di + 1) * len(GAP_OPTS)]
            bestv, bestg = -np.inf, None
            for order in (NEAR_ORDER, FAR_ORDER):
                g = np.array([o[i]["slope_t"] if _valid(o[i]) else np.nan for i in order], float)
                ok = np.array([_valid(o[i]) and o[i]["rho"] >= 0.5 and o[i]["slope_t"] >= 1.5 for i in order])
                sm = _smooth(g, ~np.isnan(g), False); sm[~ok] = np.nan
                if np.isfinite(sm).any() and np.nanmax(sm) > bestv:
                    bestv, bestg = np.nanmax(sm), GAP_OPTS[order[int(np.nanargmax(sm))]]
            if bestg is not None:
                new = dict(cur[dom], gap=bestg); changed |= new != cur[dom]; cur[dom] = new
            trace[dom].append(("距离", spec_lab(cur[dom])))
        # ③ 存活
        items = [(dom, dict(cur[dom], surv=k)) for dom in keys for k in range(len(SURV_LAB))]
        outs = ev(items)
        for di, dom in enumerate(keys):
            o = outs[di * len(SURV_LAB):(di + 1) * len(SURV_LAB)]
            g = np.array([x["slope_t"] if _valid(x) else np.nan for x in o], float)
            ok = np.array([_valid(x) and x["rho"] >= 0.5 and x["slope_t"] >= 1.5 for x in o])
            sm = _smooth(g, ~np.isnan(g), False); sm[~ok] = np.nan
            if np.isfinite(sm).any():
                new = dict(cur[dom], surv=int(np.nanargmax(sm))); changed |= new != cur[dom]; cur[dom] = new
            trace[dom].append(("存活", spec_lab(cur[dom])))
        print(f"第 {rnd + 1} 轮: " + " | ".join(f"{dom}: {spec_lab(cur[dom])}" for dom in keys), flush=True)
        if not changed:
            break
    out = {}
    for dom in keys:
        s = cur[dom]
        final = ev([(dom, s)], keep_nav=True)[0]
        rob = {f"{w}|{k}": ev([(dom, s)], k=k, win=w)[0] for w in (120, 250) for k in (4, 5)}
        out[dom] = dict(spec=s, label=spec_lab(s), result=final, robust={kk: {x: v[x] for x in ("rho", "pos", "slope_t", "top_net")} for kk, v in rob.items()},
                        trace=trace[dom], n_evaluated=sum(1 for kk in cache if kk.startswith(dom + "|")),
                        family={"n": len([v for kk, v in cache.items() if kk.startswith(dom + "|") and _valid(v)]),
                                "share_t2": round(float(np.mean([v["slope_t"] >= 2 for kk, v in cache.items() if kk.startswith(dom + "|") and _valid(v)] or [np.nan])), 3),
                                "median_t": round(float(np.median([v["slope_t"] for kk, v in cache.items() if kk.startswith(dom + "|") and _valid(v)] or [np.nan])), 2)})
        r = final
        print(f"{DOMAINS[dom][0]}: {spec_lab(s)} · 逐年 {r['rho']} ({r['pos']}) · 斜率 t {r['slope_t']} · 半年 {r['half']} ({r['half_pos']}) · 顶档净 {r['top_net']}% 回撤 {r['top_mdd']}% · 日均 {r['per_day']} 笔"
              f" · 稳健性 t " + " / ".join(str(v["slope_t"]) for v in rob.values()), flush=True)
    path = ROOT / "logs/runs/timing_param_space.json"
    js = json.loads(path.read_text())
    clean = lambda o: ({k: clean(v) for k, v in o.items()} if isinstance(o, dict) else [clean(v) for v in o] if isinstance(o, (list, tuple))   # noqa: E731
                     else None if isinstance(o, float) and not np.isfinite(o) else o)
    js["best"] = clean(out)
    path.write_text(json.dumps(js, ensure_ascii=False, separators=(",", ":"), default=float))
    print(f"best 并入 {path}")


def review() -> None:
    data = (ROOT / "logs/runs/timing_param_space.json").read_text()
    tpl = (Path(__file__).parent / "timing_param_space.html").read_text()
    assert "</script>" not in data and "DATA_BLOB" in tpl
    (ROOT / "logs/runs/timing_param_space.html").write_text(tpl.replace("DATA_BLOB", data))
    print("写出 logs/runs/timing_param_space.html")


def official_counts(ev: pd.DataFrame) -> pd.DataFrame:
    """事件表按正式口径 (100–500 万 · ≤10 秒 · 贴市 ≤0.1% · 近 5 / 3 分钟 >1%) 逐股计数。"""
    base = (ev.amount >= T.VOL_LO) & (ev.amount < T.VOL_HI) & (ev.survival_ms <= T.MAX_SURV_MS) & (ev.gap.abs() <= T.NEAR_GAP)
    return pd.DataFrame({f"near01_mv{n}": (base & (ev[f"mv{n}"].abs() > T.NEAR_MOVE)).groupby(ev.symbol, observed=True).sum() for n in (5, 3)})


def check() -> None:
    files = sorted(PARTS.glob("*.parquet"))
    bad, n = [], 0
    for f in files:
        dp = DOMAIN_PARTS / f.name
        if not dp.exists():
            continue
        mine = official_counts(pd.read_parquet(f))
        ref = pd.read_parquet(dp, columns=["near01_mv5", "near01_mv3"])
        mine = mine.reindex(ref.index, fill_value=0)
        n += 1
        if not (mine.to_numpy() == ref.to_numpy()).all():
            diff = (mine != ref).any(axis=1)
            bad.append((f.stem, int(diff.sum())))
    print(f"事件表 vs 逐股日文件 (正式两个分子, 全市场逐股): {n} 天, 不一致 {len(bad)} 天 {bad[:10]}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["events", "check", "hist", "scan", "best", "review"])
    ap.add_argument("--shard", default="0/1")
    ap.add_argument("--workers", type=int, default=2)
    a = ap.parse_args()
    {"events": lambda: events(a.shard), "check": check, "hist": hist, "scan": lambda: scan(a.workers), "best": lambda: best(a.workers), "review": review}[a.cmd]()
