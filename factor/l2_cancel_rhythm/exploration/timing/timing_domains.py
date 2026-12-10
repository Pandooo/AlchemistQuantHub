"""沪深300 择时标准搬到中证800 / 中证1000 (SPEC E27): 不改任何参数, 只换信号域与交易指数; 分母换成前半小时 / 上午的成交 (SPEC E28)。

信号与规则同 timing.py (SPEC §6.4 / E24): 100–500 万 · 9:30–10:00 下单 · 存活 ≤10 秒 · 剔除占位价 的撤单笔数 (三个信号) ÷ 该域成分股成交额,
各自 5 日均 → 120 日分位 → 4 档 → 刷新式持有 5 日, T+1 收盘做多该域指数; 2021-09-01 起。
域: 沪深300 (程序校验) / 中证500 / 中证800 (= 沪深300 ∪ 中证500) / 中证1000, 米筐当日成分。另做交叉: 沪深300 的信号择时中证500 / 800 / 1000 指数。

子命令 (项目根目录运行):
  build [--shard i/n]  逐日从原始数据算三张成分表并集 (约 1800 只) 的逐股计数 → logs/runs/timing_domains_parts/<日>.parquet (已有的跳过, 可续跑)
  merge                逐股表 → 四个域的日面板 → cache panyue_timing_index_domains_daily (panel = 日 × 域指标, by_symbol = 逐股长表)
  check                沪深300 域与现有 cache (timing.inputs_from_cache) 全期逐日比对; 中证800 并集成分与聚源中证800 成分表逐日对账
  eval                 7 组 (信号域 → 交易指数) × 3 个信号 跑 timing.run → logs/runs/timing_domains.json
  robust               稳健性: 分位窗口 120 / 250 日 × 4 / 5 档 (其余不变), 结果并入 timing_domains.json 的 robust
  review               结果页 (模板 timing_domains.html) → logs/runs/timing_domains.html
  denom-extend         E28: 逐股日文件原地扩列 amt_open / amt_am / vol_open / vol_am / vol_day (米筐分钟线累计到 10:00 / 11:30 / 15:00, 含 9:25 集合竞价;
                       成交额亿元 / 成交量亿股; 已含即跳过), 之后重跑 merge 刷新 cache
  denom-eval           E28: 沪深300 信号 × 7 种分母 (全天 / 上午 / 前半小时 成交额与成交量 + 不除) × 交易沪深300 / 中证800 / 中证1000, 稳健性与分母诊断
                       → logs/runs/timing_denom.json
  denom-review         E28 结果页 (模板 timing_denom.html) → logs/runs/timing_denom.html
  extend-all [--shard i/n]  E29: 逐股日文件行追加全市场其余在市 A 股 (已有行不动, 新行同时算 E28 分时段成交列; 已全覆盖即跳过), 之后重跑 merge
  allmkt-eval          E29: 信号域 全市场 / 沪深300 / 全市场除沪深300 × 分母 全天成交额 / 不除 × 持有 N = 1 / 3 / 5 × 交易 中证全指 / 沪深300 / 中证800 / 中证1000
                       + 稳健性 → logs/runs/timing_allmkt.json
  allmkt-review        E29 结果页 (模板 timing_allmkt.html) → logs/runs/timing_allmkt.html
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import spearmanr

ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(Path(__file__).parent))
import timing as T                                                                        # noqa: E402

PARTS = ROOT / "logs/runs/timing_domains_parts"
CACHE_DIR = ROOT / ".data/cache/panyue_timing_index_domains_daily"
OUT = ROOT / "logs/runs"
BUILD_FROM = "20210801"                                                                  # START 2021-09-01 之前留出 5 日平滑
BASE = ("hs300", "csi500", "csi1000")                                                    # 逐股落盘的成分并集; 中证800 在汇总时由前两者合成
DOMAINS = ("hs300", "csi500", "csi800", "csi1000", "all", "ex300")                          # ex300 = 全市场除沪深300 (E29 诊断)
RUNS = [("hs300", "hs300"), ("csi800", "csi800"), ("csi1000", "csi1000"), ("csi500", "csi500"),
        ("hs300", "csi800"), ("hs300", "csi1000"), ("hs300", "csi500")]                    # (信号域, 交易指数)
EXTRA = {"amt_open": ("amt_cum", T.H(10)), "amt_am": ("amt_cum", T.H(11, 30)),               # E28 分母: 分钟线累计到该时刻 (首根含 9:25 集合竞价)
         "vol_open": ("vol_cum", T.H(10)), "vol_am": ("vol_cum", T.H(11, 30)), "vol_day": ("vol_cum", T.H(15))}
DENOMS = {"den": "全天成交额 (现行)", "amt_am": "上午成交额", "amt_open": "前半小时成交额",
          "vol_day": "全天成交量", "vol_am": "上午成交量", "vol_open": "前半小时成交量", "none": "不除 (只看笔数)"}
DENOM_TARGETS = ("hs300", "csi800", "csi1000")


def domain_members(dom: str) -> pd.DataFrame:
    if dom != "ex300":
        return T.index_members(dom)
    a, h = T.index_members("all"), T.index_members("hs300")
    return a & ~h.reindex(index=a.index, columns=a.columns, fill_value=False)


def _extra_cols(day: str, symbols: list[str]) -> pd.DataFrame:
    """E28 分时段成交: 米筐分钟线累计到 10:00 / 11:30 / 15:00 的成交额 (亿元) 与成交量 (亿股), 行 = symbols。"""
    v = pd.read_parquet(T.VWAP_1M / f"{day}.parquet", columns=["symbol", "end_ms", "amt_cum", "vol_cum"],
                        filters=[("symbol", "in", list(symbols)), ("end_ms", "in", sorted({x[1] for x in EXTRA.values()}))])
    return pd.DataFrame({c: v[v.end_ms == ms].set_index("symbol")[src].reindex(symbols) / 1e8 for c, (src, ms) in EXTRA.items()},
                        index=pd.Index(symbols, name="symbol"))


def build(shard: str) -> None:
    i, n = map(int, shard.split("/"))
    PARTS.mkdir(parents=True, exist_ok=True)
    mem = {k: T.index_members(k) for k in BASE}
    days = sorted(p.stem for p in T.PAIR.glob("*.parquet") if (T.VWAP_1M / p.name).exists() and p.stem >= BUILD_FROM)[i::n]
    todo = [d for d in days if not (PARTS / f"{d}.parquet").exists()]
    print(f"[build {shard}] {len(days)} 天, 待算 {len(todo)}", flush=True)
    t0 = time.time()
    for k, d in enumerate(todo, 1):
        ts = pd.Timestamp(d)
        ms = sorted(set().union(*(set(m.columns[m.loc[ts].values]) for m in mem.values() if ts in m.index)))
        if not ms:
            continue
        r = T.raw_day_sym(d, ms)
        tmp = PARTS / f"{d}.tmp"
        r.to_parquet(tmp); os.replace(tmp, PARTS / f"{d}.parquet")
        if k % 50 == 0 or k == len(todo):
            print(f"[build {shard}] {k}/{len(todo)} {d} 标的 {len(ms)} 用时 {time.time() - t0:.0f}s ({(time.time() - t0) / k:.2f}s/天)", flush=True)


def merge() -> None:
    from quant_core.data.adapter import CacheWriter
    files = sorted(PARTS.glob("*.parquet"))
    L = pd.concat({pd.Timestamp(f.stem): pd.read_parquet(f) for f in files}, names=["date", "symbol"])
    cols = {}
    for dom in DOMAINS:
        m = domain_members(dom)
        s = m.loc[m.index.isin(L.index.get_level_values(0))].stack()
        X = L.reindex(s[s].index)                                                        # 当日该域成分
        g = X.groupby(level=0)
        for sig in T.ALL_SIGNALS:
            cols[f"{dom}_{sig}"] = g[sig].sum()
        for c in ("den", *EXTRA):
            if c in X:
                cols[f"{dom}_{c}"] = g[c].sum(min_count=1)
        cols[f"{dom}_n"] = g.size().astype(float)
        cols[f"{dom}_nden"] = g["den"].count().astype(float)
    P = pd.DataFrame(cols).rename_axis("date").sort_index()
    w = CacheWriter("panyue", "timing", "index_domains_daily", root=CACHE_DIR)
    w.write_indicator("panel", P)
    w.write_indicator("by_symbol", L)
    w.write_meta(version="v2", extra={
        "说明": "SPEC E27: 沪深300 / 中证500 / 中证800 / 中证1000 当日成分 (米筐; 中证800 = 000300 ∪ 000905) 的三个正式择时信号分子与成交额分母日汇总; v2 (E28) 扩列分时段成交",
        "人群": "委托金额 100–500 万 · 9:30–10:00 下单 · 存活 ≤10 秒 · 剔除占位价 (同 timing.py)",
        "列": "{域}_{rollvwap|near01_mv5|near01_mv3} 撤单笔数 · {域}_den 全天成交额 (亿元) · {域}_{amt_open|amt_am} 累计到 10:00 / 11:30 成交额 (亿元) · "
              "{域}_{vol_open|vol_am|vol_day} 累计到 10:00 / 11:30 / 15:00 成交量 (亿股) · {域}_n 成分数 · {域}_nden 有成交记录的成分数",
        "上游": "撤单对 cn_eq_stock_l2_unknow_cancel_pair + 米筐分钟线 cn_eq_stock_vwap_1m + 逐日委托统计 cn_eq_stock_l2_unknow_order_daily (timing.raw_day_sym)"})
    print(f"cache panel {P.shape} · by_symbol {L.shape} → {CACHE_DIR}")


def panel() -> pd.DataFrame:
    P = pd.read_parquet(CACHE_DIR / "panel.parquet")
    P.index = pd.to_datetime(P.index)
    return P


def check() -> dict:
    P, out = panel(), {}
    for sig in T.ALL_SIGNALS:
        c = T.inputs_from_cache(sig, denom="turnover")                                    # 核对分子与成交额分母两者
        ix = P.index.intersection(c.index)
        a, b = P.loc[ix, f"hs300_{sig}"], c.num.reindex(ix)
        da, db = P.loc[ix, "hs300_den"], c.den.reindex(ix)
        ok_n, ok_d = np.isclose(a, b), np.isclose(da, db, rtol=1e-9, equal_nan=True)
        out[sig] = dict(days=len(ix), num_equal=int(ok_n.sum()), den_equal=int(ok_d.sum()),
                        mismatch=[[d.strftime("%Y-%m-%d"), float(x), float(y)] for d, x, y in zip(ix[~ok_n], a[~ok_n], b[~ok_n])][:20])
        print(f"沪深300 · {T.ALL_SIGNALS[sig]}: {len(ix)} 天, 分子一致 {int(ok_n.sum())}, 分母一致 {int(ok_d.sum())}", flush=True)
    from quant_core.data.matrix import MatrixAdapter
    g = MatrixAdapter().get_matrix("gild_cn_eq_stock_universe_1d_csi800_member", warn_stale=False)
    if g.index.nlevels > 1:
        g = g.groupby(level=-1).last()
    g = g.fillna(0) > 0; g.index = pd.to_datetime(g.index)
    g.columns = [c.replace(".XSHE", ".SZ").replace(".XSHG", ".SH") for c in g.columns]
    m = T.index_members("csi800")
    days = P.index.intersection(g.index).intersection(m.index)
    same, diff = 0, []
    for d in days:
        a, b = set(m.columns[m.loc[d].values]), set(g.columns[g.loc[d].values])
        if a == b:
            same += 1
        else:
            diff.append(len(a ^ b))
    out["csi800_members"] = dict(days=len(days), same=same, diff_days=len(diff), diff_median=float(np.median(diff)) if diff else 0.0,
                                 diff_max=int(max(diff)) if diff else 0)
    print(f"中证800 成分 (米筐并集 vs 聚源): {len(days)} 天, 完全相同 {same}, 不同 {len(diff)} 天 (差异中位 {out['csi800_members']['diff_median']} 只)")
    json.dump(out, open(OUT / "timing_domains_check.json", "w"), ensure_ascii=False, indent=1)
    return out


def evaluate() -> None:
    P = panel()
    memo = {}

    def close_of(code):
        def f(idx):
            if code not in memo:
                memo[code] = T.index_close(pd.DatetimeIndex([]), code)
            px = memo[code]
            return px.reindex(px.index.union(idx)).ffill()
        return f

    res, qs = {}, {}
    for sd, td in RUNS:
        for sig in T.ALL_SIGNALS:
            inp = pd.DataFrame({"num": P[f"{sd}_{sig}"], "den": P[f"{sd}_den"]}).dropna(subset=["den"])
            r = T.run(inp, close=close_of(T.INDEXES[td][1]))
            qs[(sd, sig)] = pd.Series(r["series"]["quantile"], index=pd.to_datetime(r["series"]["dates"]), dtype=float)
            ser = r.pop("series")
            r["signal_series"] = {"dates": ser["dates"], "quantile": ser["quantile"], "bin": ser["bin"]}
            res[f"{sd}>{td}|{sig}"] = r
            s = r["summary"]
            print(f"{T.INDEXES[sd][0]} 信号 → {T.INDEXES[td][0]} · {sig}: 逐年 " + " / ".join(str(r['years'].get(y, {}).get('rho')) for y in ('2022', '2023', '2024', '2025'))
                  + f" (均 {s['yearly_rho_mean_2022_2025']}) 斜率 t {s['slope_t']} 半年 {s['half_rho_mean']} ({s['half_pos']}) · 顶档 净 {s['top_ann_net']}% 回撤 {s['top_mdd']}% · 指数 {s['bench_ann']}% / {s['bench_mdd']}%", flush=True)
    # 各域信号与沪深300 信号的相似度 (每日 120 日分位的秩相关, 同档率)
    sim = {}
    for sig in T.ALL_SIGNALS:
        a = qs[("hs300", sig)]
        for dom in ("csi500", "csi800", "csi1000"):
            b = qs[(dom, sig)]
            ix = a.dropna().index.intersection(b.dropna().index)
            ba, bb = np.floor(a[ix] * T.K).clip(upper=T.K - 1), np.floor(b[ix] * T.K).clip(upper=T.K - 1)
            sim[f"{dom}|{sig}"] = dict(rho=round(float(spearmanr(a[ix], b[ix]).correlation), 3), same_bin=round(float((ba == bb).mean()), 3))
    # 事件量级: 每域每日分子 / 每只成分 / 分母
    lvl = {}
    S = P.loc[T.START:]
    for dom in DOMAINS:
        lvl[dom] = {sig: dict(per_day=round(float(S[f"{dom}_{sig}"].mean()), 1), per_member=round(float((S[f"{dom}_{sig}"] / S[f"{dom}_n"]).mean()), 3),
                              per_yi=round(float((S[f"{dom}_{sig}"] / S[f"{dom}_den"]).mean()), 4)) for sig in T.ALL_SIGNALS}
        lvl[dom]["den"] = round(float(S[f"{dom}_den"].mean()), 1)
    ev = {"runs": [[sd, td] for sd, td in RUNS], "indexes": {k: list(v[:2]) for k, v in T.INDEXES.items()}, "signals": T.ALL_SIGNALS,
          "res": res, "similarity": sim, "levels": lvl,
          "num_series": {"dates": [d.strftime("%Y-%m-%d") for d in S.index],
                         **{f"{dom}_{sig}": [round(float(v), 4) for v in (S[f"{dom}_{sig}"].rolling(T.SMOOTH, min_periods=2).mean()
                                                                           / S[f"{dom}_den"].rolling(T.SMOOTH, min_periods=2).mean())]
                            for dom in DOMAINS for sig in T.ALL_SIGNALS}}}
    clean = lambda o: ({k: clean(v) for k, v in o.items()} if isinstance(o, dict) else [clean(v) for v in o] if isinstance(o, (list, tuple))   # noqa: E731
                     else None if isinstance(o, float) and not np.isfinite(o) else o)
    json.dump(clean(ev), open(OUT / "timing_domains.json", "w"), ensure_ascii=False, allow_nan=False, default=float)
    print(f"写出 {OUT / 'timing_domains.json'}")


ROBUST_RUNS = [("hs300", "hs300"), ("csi800", "csi800"), ("csi1000", "csi1000"), ("hs300", "csi800"), ("hs300", "csi1000")]


def robust() -> None:
    P, out = panel(), []
    for sd, td in ROBUST_RUNS:
        code = T.INDEXES[td][1]
        px = T.index_close(pd.DatetimeIndex([]), code)
        close = lambda idx, px=px: px.reindex(px.index.union(idx)).ffill()               # noqa: E731
        for sig in T.ALL_SIGNALS:
            inp = pd.DataFrame({"num": P[f"{sd}_{sig}"], "den": P[f"{sd}_den"]}).dropna(subset=["den"])
            for win in (120, 250):
                for k in (4, 5):
                    s = T.run(inp, k=k, win=win, close=close)["summary"]
                    out.append(dict(sd=sd, td=td, sig=sig, win=win, k=k, rho=s["yearly_rho_mean_2022_2025"], pos=s["yearly_pos"], slope_t=s["slope_t"],
                                    half=s["half_rho_mean"], top_net=s["top_ann_net"], top_mdd=s["top_mdd_net"]))
                    print(sd, td, sig, win, k, s["yearly_rho_mean_2022_2025"], s["yearly_pos"], s["slope_t"], s["top_ann_net"], flush=True)
    ev = json.loads((OUT / "timing_domains.json").read_text())
    ev["robust"] = out
    json.dump(ev, open(OUT / "timing_domains.json", "w"), ensure_ascii=False, allow_nan=False, default=float)
    print(f"robust {len(out)} 条并入 {OUT / 'timing_domains.json'}")


def denom_extend() -> None:
    """E28: 逐股日文件原地扩列 (逐文件 .tmp + os.replace 原子替换, 已含新列即跳过, 旧列原样保留)。"""
    files = sorted(PARTS.glob("*.parquet"))
    t0, done = time.time(), 0
    for k, f in enumerate(files, 1):
        r = pd.read_parquet(f)
        if all(c in r for c in EXTRA):
            continue
        x = _extra_cols(f.stem, list(r.index))
        for c in EXTRA:
            r[c] = x[c]
        tmp = f.with_suffix(".tmp")
        r.to_parquet(tmp); os.replace(tmp, f); done += 1
        if k % 200 == 0 or k == len(files):
            print(f"[denom-extend] {k}/{len(files)} 本次扩列 {done} 用时 {time.time() - t0:.0f}s", flush=True)


def extend_all(shard: str) -> None:
    """E29 行追加: 每个逐股日文件补齐当日在市全部 A 股 (已有行原样保留, 新行算三个分子 + 全天成交额 + 分时段成交; .tmp + os.replace)。"""
    i, n = map(int, shard.split("/"))
    mem = T.index_members("all")
    files = sorted(PARTS.glob("*.parquet"))[i::n]
    t0, done = time.time(), 0
    for k, f in enumerate(files, 1):
        ts = pd.Timestamp(f.stem)
        r = pd.read_parquet(f)
        want = set(mem.columns[mem.loc[ts].values]) if ts in mem.index else set()
        miss = sorted(want - set(r.index))
        if miss:
            x = T.raw_day_sym(f.stem, miss).join(_extra_cols(f.stem, miss))
            r = pd.concat([r, x[r.columns]])
            tmp = f.with_suffix(".tmp")
            r.to_parquet(tmp); os.replace(tmp, f); done += 1
        if k % 50 == 0 or k == len(files):
            print(f"[extend-all {shard}] {k}/{len(files)} {f.stem} 补 {len(miss)} 只 (本次改写 {done} 个文件) 用时 {time.time() - t0:.0f}s ({(time.time() - t0) / k:.2f}s/天)", flush=True)


def denom_eval() -> None:
    P = panel()
    px = {td: T.index_close(pd.DatetimeIndex([]), T.INDEXES[td][1]) for td in DENOM_TARGETS}
    close = {td: (lambda idx, s=s: s.reindex(s.index.union(idx)).ffill()) for td, s in px.items()}
    inp = lambda sig, dn: pd.DataFrame({"num": P[f"hs300_{sig}"], "den": 1.0 if dn == "none" else P[f"hs300_{dn}"]}).dropna(subset=["den"])   # noqa: E731
    res, rob, qs = {}, [], {}
    for td in DENOM_TARGETS:
        for sig in T.ALL_SIGNALS:
            for dn in DENOMS:
                r = T.run(inp(sig, dn), close=close[td])
                if td == "hs300":
                    qs[(sig, dn)] = pd.Series(r["series"]["quantile"], index=pd.to_datetime(r["series"]["dates"]), dtype=float)
                r.pop("series")
                res[f"{td}|{sig}|{dn}"] = r
                s = r["summary"]
                print(f"→ {T.INDEXES[td][0]} · {sig} · {DENOMS[dn]}: 逐年 " + " / ".join(str(r['years'].get(y, {}).get('rho')) for y in ('2022', '2023', '2024', '2025'))
                      + f" (均 {s['yearly_rho_mean_2022_2025']}) 斜率 t {s['slope_t']} 半年 {s['half_rho_mean']} ({s['half_pos']}) · 顶档 净 {s['top_ann_net']}% 回撤 {s['top_mdd_net']}%", flush=True)
    for sig in T.ALL_SIGNALS:                                                                 # 稳健性: 只做沪深300 自身
        for dn in DENOMS:
            for win in (120, 250):
                for k in (4, 5):
                    s = T.run(inp(sig, dn), k=k, win=win, close=close["hs300"])["summary"]
                    rob.append(dict(sig=sig, dn=dn, win=win, k=k, rho=s["yearly_rho_mean_2022_2025"], pos=s["yearly_pos"], slope_t=s["slope_t"], top_net=s["top_ann_net"]))
    S = P.loc[T.START:]
    ma = lambda x: x.rolling(T.SMOOTH, min_periods=2).mean()                                  # noqa: E731
    diag = {}
    for sig in T.ALL_SIGNALS:                                                                 # 分母诊断: 与分子的对数相关 (5 日均), 分位与现行分母版的秩相关 / 同档率
        a = qs[(sig, "den")]
        for dn in DENOMS:
            b = qs[(sig, dn)]
            ix = a.dropna().index.intersection(b.dropna().index)
            same = float((np.floor(a[ix] * T.K).clip(upper=T.K - 1) == np.floor(b[ix] * T.K).clip(upper=T.K - 1)).mean())
            lc = None
            if dn != "none":
                nm, dm = ma(S[f"hs300_{sig}"]), ma(S[f"hs300_{dn}"])
                ok = (nm > 0) & (dm > 0)                                                  # 5 日均首日为空, 剔掉再算
                lc = float(np.corrcoef(np.log(nm[ok]), np.log(dm[ok]))[0, 1])
            diag[f"{sig}|{dn}"] = dict(q_rho=round(float(spearmanr(a[ix], b[ix]).correlation), 3), same_bin=round(same, 3), log_corr_num=None if lc is None else round(lc, 3))
    alone = {}                                                                            # 分母自己当信号 (同规则, 交易沪深300): 解释「不除」为何不差
    for dn in DENOMS:
        if dn == "none":
            continue
        s = T.run(pd.DataFrame({"num": P[f"hs300_{dn}"], "den": 1.0}).dropna(subset=["num"]), close=close["hs300"])["summary"]
        alone[dn] = dict(rho=s["yearly_rho_mean_2022_2025"], pos=s["yearly_pos"], slope_t=s["slope_t"], top_net=s["top_ann_net"])
        print(f"分母自己当信号 · {DENOMS[dn]}: 逐年均 {s['yearly_rho_mean_2022_2025']} ({s['yearly_pos']}) 斜率 t {s['slope_t']} 顶档净 {s['top_ann_net']}%", flush=True)
    share = {"open_amt": round(float((S.hs300_amt_open / S.hs300_den).mean()), 4), "am_amt": round(float((S.hs300_amt_am / S.hs300_den).mean()), 4),
             "open_vol": round(float((S.hs300_vol_open / S.hs300_vol_day).mean()), 4), "am_vol": round(float((S.hs300_vol_am / S.hs300_vol_day).mean()), 4)}
    series = {"dates": [d.strftime("%Y-%m-%d") for d in S.index],
              **{dn: [round(float(v), 4) for v in (ma(S[f"hs300_{dn}"]) / ma(S[f"hs300_{dn}"]).mean())] for dn in DENOMS if dn != "none"},
              **{f"num_{sig}": [round(float(v), 4) for v in (ma(S[f"hs300_{sig}"]) / ma(S[f"hs300_{sig}"]).mean())] for sig in T.ALL_SIGNALS}}
    ev = {"denoms": DENOMS, "targets": {td: list(T.INDEXES[td][:2]) for td in DENOM_TARGETS}, "signals": T.ALL_SIGNALS,
          "res": res, "robust": rob, "diag": diag, "alone": alone, "share": share, "series": series}
    clean = lambda o: ({k: clean(v) for k, v in o.items()} if isinstance(o, dict) else [clean(v) for v in o] if isinstance(o, (list, tuple))   # noqa: E731
                     else None if isinstance(o, float) and not np.isfinite(o) else o)
    json.dump(clean(ev), open(OUT / "timing_denom.json", "w"), ensure_ascii=False, allow_nan=False, default=float)
    print(f"写出 {OUT / 'timing_denom.json'} · 前半小时成交额占全天 {share['open_amt']:.1%} · 上午 {share['am_amt']:.1%}")


def denom_review() -> None:
    ev = json.loads((OUT / "timing_denom.json").read_text())
    for r in ev["res"].values():                                                          # 页面瘦身: 净值改为共享日期轴 + 每 5 个交易日取一点 (保留末日)
        dates = [d for d, _ in r["nav"]["无条件持有"]]
        keep = sorted(set(range(0, len(dates), 5)) | {len(dates) - 1})
        r["nd"] = [dates[i] for i in keep]
        r["nv"] = {k: [v[i][1] for i in keep] for k, v in r.pop("nav").items()}
        r["nv"]["top_net"] = [r["top_net"][i][1] for i in keep]
        del r["top_net"]
    data = json.dumps(ev, ensure_ascii=False, separators=(",", ":"))
    tpl = (Path(__file__).parent / "timing_denom.html").read_text()
    assert "</script>" not in data and "DATA_BLOB" in tpl
    (OUT / "timing_denom.html").write_text(tpl.replace("DATA_BLOB", data))
    print(f"写出 {OUT / 'timing_denom.html'}")


AM_DOMAINS = {"all": "全市场", "hs300": "沪深300", "ex300": "全市场除沪深300"}
AM_DENS = {"den": "全天成交额", "none": "不除"}
AM_HOLDS = (1, 3, 5)
AM_TARGETS = {"all": "中证全指", "hs300": "沪深300", "csi800": "中证800", "csi1000": "中证1000"}


def _compact(r: dict, step: int = 5) -> dict:
    """净值改为共享日期轴 + 每 step 个交易日取一点 (保留末日); 统计量不受影响。"""
    dates = [d for d, _ in r["nav"]["无条件持有"]]
    keep = sorted(set(range(0, len(dates), step)) | {len(dates) - 1})
    out = {k: r[k] for k in ("bins", "years", "summary")}
    out["nd"] = [dates[i] for i in keep]
    out["nv"] = {k: [v[i][1] for i in keep] for k, v in r["nav"].items()}
    out["nv"]["top_net"] = [r["top_net"][i][1] for i in keep]
    return out


def allmkt_eval() -> None:
    P = panel()
    px = {td: T.index_close(pd.DatetimeIndex([]), T.INDEXES[td][1]) for td in AM_TARGETS}
    close = {td: (lambda idx, s=s: s.reindex(s.index.union(idx)).ffill()) for td, s in px.items()}
    inp = lambda dom, sig, dn: pd.DataFrame({"num": P[f"{dom}_{sig}"], "den": 1.0 if dn == "none" else P[f"{dom}_den"]}).dropna(subset=["den"])   # noqa: E731
    res, rob, qs = {}, [], {}
    for dom in AM_DOMAINS:
        for dn in AM_DENS:
            for sig in T.ALL_SIGNALS:
                x = inp(dom, sig, dn)
                for nh in AM_HOLDS:
                    for td in AM_TARGETS:
                        r = T.run(x, n_hold=nh, close=close[td])
                        if nh == 5 and td == "hs300":
                            qs[(dom, dn, sig)] = pd.Series(r["series"]["quantile"], index=pd.to_datetime(r["series"]["dates"]), dtype=float)
                        res[f"{dom}|{dn}|{nh}|{td}|{sig}"] = _compact(r)
                        if dom != "ex300":
                            for win, k in ((120, 5), (250, 4), (250, 5)):
                                s = T.run(x, k=k, win=win, n_hold=nh, close=close[td])["summary"]
                                rob.append(dict(dom=dom, dn=dn, nh=nh, td=td, sig=sig, win=win, k=k, rho=s["yearly_rho_mean_2022_2025"], pos=s["yearly_pos"],
                                                slope_t=s["slope_t"], top_net=s["top_ann_net"]))
                    s = res[f"{dom}|{dn}|{nh}|all|{sig}"]["summary"]
                    print(f"{AM_DOMAINS[dom]} · {AM_DENS[dn]} · {sig} · N={nh} → 中证全指: 逐年均 {s['yearly_rho_mean_2022_2025']} ({s['yearly_pos']}) 斜率 t {s['slope_t']} 顶档净 {s['top_ann_net']}% 回撤 {s['top_mdd_net']}%", flush=True)
    sim = {}
    for dn in AM_DENS:
        for sig in T.ALL_SIGNALS:
            a = qs[("hs300", dn, sig)]
            for dom in ("all", "ex300"):
                b = qs[(dom, dn, sig)]
                ix = a.dropna().index.intersection(b.dropna().index)
                same = float((np.floor(a[ix] * T.K).clip(upper=T.K - 1) == np.floor(b[ix] * T.K).clip(upper=T.K - 1)).mean())
                sim[f"{dom}|{dn}|{sig}"] = dict(rho=round(float(spearmanr(a[ix], b[ix]).correlation), 3), same_bin=round(same, 3))
    S = P.loc[T.START:]
    lvl = {dom: {**{sig: dict(per_day=round(float(S[f"{dom}_{sig}"].mean()), 1), per_member=round(float((S[f"{dom}_{sig}"] / S[f"{dom}_n"]).mean()), 3),
                               per_yi=round(float((S[f"{dom}_{sig}"] / S[f"{dom}_den"]).mean()), 4),
                               hs300_share=round(float((S[f"hs300_{sig}"] / S[f"{dom}_{sig}"]).mean()), 3)) for sig in T.ALL_SIGNALS},
                 "den": round(float(S[f"{dom}_den"].mean()), 1), "n": round(float(S[f"{dom}_n"].mean()), 0)} for dom in AM_DOMAINS}
    ev = {"domains": AM_DOMAINS, "dens": AM_DENS, "holds": list(AM_HOLDS), "targets": AM_TARGETS, "signals": T.ALL_SIGNALS,
          "res": res, "robust": rob, "similarity": sim, "levels": lvl}
    clean = lambda o: ({k: clean(v) for k, v in o.items()} if isinstance(o, dict) else [clean(v) for v in o] if isinstance(o, (list, tuple))   # noqa: E731
                     else None if isinstance(o, float) and not np.isfinite(o) else o)
    json.dump(clean(ev), open(OUT / "timing_allmkt.json", "w"), ensure_ascii=False, allow_nan=False, default=float, separators=(",", ":"))
    print(f"写出 {OUT / 'timing_allmkt.json'} · {len(res)} 组 + 稳健性 {len(rob)} 组")


def allmkt_review() -> None:
    data = (OUT / "timing_allmkt.json").read_text()
    tpl = (Path(__file__).parent / "timing_allmkt.html").read_text()
    assert "</script>" not in data and "DATA_BLOB" in tpl
    (OUT / "timing_allmkt.html").write_text(tpl.replace("DATA_BLOB", data))
    print(f"写出 {OUT / 'timing_allmkt.html'}")


def review() -> None:
    ev = json.loads((OUT / "timing_domains.json").read_text())
    ck = json.loads((OUT / "timing_domains_check.json").read_text())
    ev["check"] = ck
    data = json.dumps(ev, ensure_ascii=False, separators=(",", ":"))
    tpl = (Path(__file__).parent / "timing_domains.html").read_text()
    assert "</script>" not in data and "DATA_BLOB" in tpl
    (OUT / "timing_domains.html").write_text(tpl.replace("DATA_BLOB", data))
    print(f"写出 {OUT / 'timing_domains.html'}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["build", "merge", "check", "eval", "robust", "review", "denom-extend", "denom-eval", "denom-review",
                                    "extend-all", "allmkt-eval", "allmkt-review"])
    ap.add_argument("--shard", default="0/1")
    a = ap.parse_args()
    {"build": lambda: build(a.shard), "merge": merge, "check": check, "eval": evaluate, "robust": robust, "review": review,
     "denom-extend": denom_extend, "denom-eval": denom_eval, "denom-review": denom_review,
     "extend-all": lambda: extend_all(a.shard), "allmkt-eval": allmkt_eval, "allmkt-review": allmkt_review}[a.cmd]()
